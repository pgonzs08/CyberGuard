"""TAXIIClient: cliente de solo lectura del protocolo TAXII 2.1.

Pensado para el servidor público de MITRE ATT&CK
(https://attack-taxii.mitre.org/api/v21/), que es una implementación abierta
del estándar (attack-workbench-taxii-server). No necesita autenticación.

Lo que usa del protocolo:
  * GET {root}/collections/                       descubrir colecciones.
  * GET {root}/collections/{id}/objects/          objetos STIX, con los filtros
        `match[type]` (tipos), `added_after` (cambios desde un instante) y la
        paginación `limit` + `next` (envoltorio con `more` y `next`).

`added_after` se refiere al momento en que el SERVIDOR añadió el objeto, no a
ninguna fecha del propio objeto STIX.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import httpx
from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

if TYPE_CHECKING:
    from app.config import Settings

logger = logging.getLogger("qdrant_service.taxii")

ACCEPT = "application/taxii+json;version=2.1"
PAGE_SIZE = 1000
# Tipos STIX necesarios para construir técnicas, tácticas y mitigaciones.
ATTACK_TYPES = ("attack-pattern", "x-mitre-tactic", "course-of-action", "relationship")
_RETRYABLE_STATUS = frozenset({408, 425, 429})  # además de cualquier 5xx
_MIN_INTERVAL = 0.25  # cortesía con un servicio público gratuito
_BACKOFF = wait_random_exponential(multiplier=1, max=30)
_MAX_PAGES = 10_000  # salvaguarda frente a paginaciones que no terminan


class TAXIIError(Exception):
    """Error base del cliente TAXII."""


class TAXIIUnavailableError(TAXIIError):
    """El servidor TAXII no responde (reintentos agotados)."""


class TAXIIRequestError(TAXIIError):
    """El servidor rechazó la petición, o no tiene lo que se pidió."""


class _RetryableStatus(Exception):
    def __init__(self, status: int, detail: str = "") -> None:
        super().__init__(detail or f"HTTP {status}")
        self.status = status


@dataclass(frozen=True, slots=True)
class TAXIICollection:
    id: str
    title: str


def format_timestamp(value: datetime) -> str:
    """Marca de tiempo TAXII: UTC, milisegundos y sufijo Z."""
    utc = value.astimezone(UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def _describe(exc: BaseException | None) -> str:
    if exc is None:
        return "error desconocido"
    if isinstance(exc, _RetryableStatus):
        return str(exc)
    return f"{type(exc).__name__}: {exc}"


def _log_before_sleep(state: RetryCallState) -> None:
    exc = state.outcome.exception() if state.outcome else None
    sleep = state.next_action.sleep if state.next_action else 0.0
    logger.warning(
        "Fallo transitorio con el servidor TAXII (intento %d): %s. Reintentando en %.1f s",
        state.attempt_number, _describe(exc), sleep,
    )


class TAXIIClient:
    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient | None = None,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._root = settings.mitre_taxii_url.rstrip("/")
        self._max_retries = settings.mitre_max_retries
        self._sleep, self._clock = sleep, clock
        self._last_request: float | None = None

        self._owns_client = client is None
        timeout = settings.mitre_timeout_seconds
        self._client = client if client is not None else httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=min(10.0, timeout)),
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    # ------------------------------------------------------------------
    # Colecciones
    # ------------------------------------------------------------------
    async def resolve_collections(self, names: Sequence[str]) -> list[TAXIICollection]:
        """Localiza colecciones por título (sin distinguir mayúsculas) o por identificador."""
        body, _ = await self._get(f"{self._root}/collections/")
        available = [
            TAXIICollection(id=str(c["id"]), title=str(c.get("title", "")))
            for c in body.get("collections") or []
            if c.get("can_read", True)
        ]
        resolved: list[TAXIICollection] = []
        for name in names:
            wanted = name.strip().casefold().removeprefix("x-mitre-collection--")
            match = next(
                (c for c in available if c.id.casefold() == wanted or c.title.casefold() == wanted),
                None,
            )
            if match is None:
                titles = ", ".join(f"'{c.title}'" for c in available) or "ninguna"
                raise TAXIIRequestError(
                    f"Colección TAXII '{name}' no encontrada. Disponibles: {titles}"
                )
            if match not in resolved:
                resolved.append(match)
        return resolved

    # ------------------------------------------------------------------
    # Objetos
    # ------------------------------------------------------------------
    async def has_changes(
        self, collection_id: str, added_after: datetime, types: Sequence[str] = ATTACK_TYPES
    ) -> bool:
        """¿Ha añadido el servidor objetos desde `added_after`? Una sola petición ligera."""
        params = {
            "limit": 1,
            "added_after": format_timestamp(added_after),
            "match[type]": ",".join(types),
        }
        body, _ = await self._get(self._objects_url(collection_id), params)
        return bool(body.get("objects"))

    async def iter_objects(
        self,
        collection_id: str,
        types: Sequence[str] = ATTACK_TYPES,
        added_after: datetime | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Páginas de objetos STIX de una colección (solo la última versión de cada objeto)."""
        params: dict[str, Any] = {"limit": PAGE_SIZE, "match[type]": ",".join(types)}
        if added_after is not None:
            params["added_after"] = format_timestamp(added_after)

        next_token: str | None = None
        for _ in range(_MAX_PAGES):
            page_params = dict(params)
            if next_token:
                page_params["next"] = next_token
            body, headers = await self._get(self._objects_url(collection_id), page_params)

            objects = body.get("objects") or []
            if objects:
                yield objects
            if not body.get("more"):
                return

            next_token = body.get("next")
            if not next_token:
                # Sin `next`, el estándar indica continuar con added_after igual al
                # X-TAXII-Date-Added-Last de la respuesta.
                last = headers.get("x-taxii-date-added-last")
                if not last or last == params.get("added_after"):
                    raise TAXIIError("La paginación del servidor TAXII no avanza")
                params["added_after"] = last
        raise TAXIIError(f"Se superó el máximo de {_MAX_PAGES} páginas")

    def _objects_url(self, collection_id: str) -> str:
        return f"{self._root}/collections/{collection_id}/objects/"

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------
    async def _throttle(self) -> None:
        if self._last_request is not None:
            wait = _MIN_INTERVAL - (self._clock() - self._last_request)
            if wait > 0:
                await self._sleep(wait)
        self._last_request = self._clock()

    async def _get_once(
        self, url: str, params: dict[str, Any] | None
    ) -> tuple[dict[str, Any], Any]:
        await self._throttle()
        response = await self._client.get(url, params=params, headers={"Accept": ACCEPT})
        if response.is_success:
            try:
                return response.json(), response.headers
            except ValueError as exc:
                raise _RetryableStatus(response.status_code, "respuesta que no es JSON") from exc
        status = response.status_code
        if status in _RETRYABLE_STATUS or status >= 500:
            raise _RetryableStatus(status)
        raise TAXIIRequestError(
            f"El servidor TAXII rechazó la petición (HTTP {status}): {response.text[:300]}"
        )

    async def _get(
        self, url: str, params: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any], Any]:
        attempts = self._max_retries + 1
        retrying = AsyncRetrying(
            stop=stop_after_attempt(attempts),
            wait=_BACKOFF,
            retry=retry_if_exception_type((httpx.TransportError, _RetryableStatus)),
            before_sleep=_log_before_sleep,
            reraise=True,
        )
        result: tuple[dict[str, Any], Any] = ({}, {})
        try:
            async for attempt in retrying:
                with attempt:
                    result = await self._get_once(url, params)
        except (httpx.TransportError, _RetryableStatus) as exc:
            raise TAXIIUnavailableError(
                f"El servidor TAXII no responde tras {attempts} intentos ({_describe(exc)})"
            ) from exc
        return result
