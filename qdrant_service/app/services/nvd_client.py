"""NVDClient: cliente de la API 2.0 del NVD (National Vulnerability Database).

Recorre los CVEs de un intervalo de fechas, por publicación (carga inicial) o
por última modificación (sincronización incremental), y los convierte a objetos
de dominio. Solo lee: no escribe en ningún sitio.

Particularidades de la API que este cliente resuelve:
  * Un intervalo de fechas admite como máximo 120 días consecutivos: los
    intervalos largos se dividen en ventanas de 100 días.
  * Páginas de hasta 2000 resultados (`startIndex` + `resultsPerPage`).
  * Límite de 5 peticiones por 30 s sin clave y 50 con clave (cabecera
    `apiKey`): se espera entre peticiones.
  * El NVD responde 403 tanto al superar el límite como ante una clave
    rechazada, y 429/5xx ante saturación: todos se reintentan con backoff.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

import httpx
from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

from app.domain import CVE, Reference, Severity, normalize_cve_id

if TYPE_CHECKING:
    from app.config import Settings

logger = logging.getLogger("qdrant_service.nvd")

PAGE_SIZE = 2000
MAX_WINDOW = timedelta(days=100)  # el NVD admite 120 días como máximo
_RETRYABLE_STATUS = frozenset({403, 408, 429})  # además de cualquier 5xx
_DELAY_WITH_KEY = 0.7  # 50 peticiones / 30 s -> 0,6 s; con margen
_DELAY_WITHOUT_KEY = 6.5  # 5 peticiones / 30 s -> 6 s; con margen
_BACKOFF = wait_random_exponential(multiplier=2, max=60)
# Por orden de preferencia: versión más reciente de CVSS disponible.
_CVSS_KEYS = ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30", "cvssMetricV2")
_CWE_RE = re.compile(r"^CWE-\d+$")


class NVDError(Exception):
    """Error base del cliente del NVD."""


class NVDUnavailableError(NVDError):
    """El NVD no responde o está limitando las peticiones (reintentos agotados)."""


class NVDRequestError(NVDError):
    """El NVD rechazó la petición; reintentar no ayudaría."""


class _RetryableStatus(Exception):
    def __init__(self, status: int, detail: str = "") -> None:
        super().__init__(detail or f"HTTP {status}")
        self.status = status


@dataclass(frozen=True, slots=True)
class NVDRecord:
    """Un CVE tal como lo entrega el NVD.

    `cve` es None cuando el CVE fue rechazado (`rejected=True`) o no tiene
    descripción utilizable: en ambos casos no se indexa.
    """

    cve_id: str
    cve: CVE | None
    rejected: bool = False


# ----------------------------------------------------------------------
# Fechas
# ----------------------------------------------------------------------
def iter_windows(
    start: datetime, end: datetime, max_span: timedelta = MAX_WINDOW
) -> Iterator[tuple[datetime, datetime]]:
    """Divide [start, end] en ventanas contiguas de como máximo `max_span`."""
    cursor = start
    while cursor < end:
        following = min(cursor + max_span, end)
        yield cursor, following
        cursor = following


def _format_date(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000+00:00")


def _parse_date(value: Any) -> datetime | None:
    """Las fechas del NVD no llevan zona horaria: son UTC."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


# ----------------------------------------------------------------------
# Conversión de la respuesta
# ----------------------------------------------------------------------
def _pick_description(descriptions: list[dict[str, Any]]) -> str:
    """Descripción en inglés si existe; si no, la primera disponible."""
    values = [(d.get("lang", ""), (d.get("value") or "").strip()) for d in descriptions or []]
    values = [(lang, text) for lang, text in values if text]
    for lang, text in values:
        if lang.lower() == "en":
            return text
    return values[0][1] if values else ""


def _pick_cvss(metrics: dict[str, Any]) -> tuple[float | None, str, Severity]:
    """(puntuación, versión, severidad) de la versión de CVSS más reciente.

    Dentro de una versión se prefiere la métrica `Primary` (la del NVD).
    """
    for key in _CVSS_KEYS:
        entries = (metrics or {}).get(key) or []
        if not entries:
            continue
        entry = next((e for e in entries if e.get("type") == "Primary"), entries[0])
        data = entry.get("cvssData") or {}
        score = data.get("baseScore")
        score = float(score) if score is not None else None
        # En CVSS v2 la severidad está en la métrica y no en `cvssData`.
        label = data.get("baseSeverity") or entry.get("baseSeverity")
        severity = Severity.parse(label) if label else Severity.from_cvss(score)
        if severity is Severity.UNSPECIFIED:
            severity = Severity.from_cvss(score)
        return score, str(data.get("version") or ""), severity
    return None, "", Severity.UNSPECIFIED


def _pick_cwes(weaknesses: list[dict[str, Any]]) -> tuple[str, ...]:
    found: list[str] = []
    for weakness in weaknesses or []:
        for desc in weakness.get("description") or []:
            value = (desc.get("value") or "").strip()
            if _CWE_RE.match(value) and value not in found:  # excluye NVD-CWE-Other, etc.
                found.append(value)
    return tuple(found)


def parse_record(item: dict[str, Any]) -> NVDRecord | None:
    """Convierte un elemento de `vulnerabilities`. None si está mal formado."""
    raw = item.get("cve") if isinstance(item, dict) else None
    if not isinstance(raw, dict):
        return None
    try:
        cve_id = normalize_cve_id(raw.get("id", ""))
    except ValueError:
        logger.warning("CVE con identificador inválido, se omite: %r", raw.get("id"))
        return None

    if str(raw.get("vulnStatus", "")).strip().lower() == "rejected":
        return NVDRecord(cve_id, None, rejected=True)

    description = _pick_description(raw.get("descriptions"))
    if not description:
        return NVDRecord(cve_id, None)

    score, version, severity = _pick_cvss(raw.get("metrics"))
    cve = CVE(
        cve_id=cve_id,
        description=description,
        severity=severity,
        cvss_score=score,
        cvss_version=version,
        cwe_ids=_pick_cwes(raw.get("weaknesses")),
        references=tuple(
            Reference(url=r["url"], source=r.get("source", ""))
            for r in raw.get("references") or []
            if r.get("url")
        ),
        published_at=_parse_date(raw.get("published")),
        last_modified_at=_parse_date(raw.get("lastModified")),
    )
    return NVDRecord(cve_id, cve)


def _describe(exc: BaseException | None) -> str:
    if exc is None:
        return "error desconocido"
    if isinstance(exc, _RetryableStatus):
        hint = " (límite de peticiones superado o NVD_API_KEY rechazada)" if exc.status == 403 else ""
        return str(exc) + hint
    return f"{type(exc).__name__}: {exc}"


def _log_before_sleep(state: RetryCallState) -> None:
    exc = state.outcome.exception() if state.outcome else None
    sleep = state.next_action.sleep if state.next_action else 0.0
    logger.warning(
        "Fallo transitorio con el NVD (intento %d): %s. Reintentando en %.1f s",
        state.attempt_number, _describe(exc), sleep,
    )


# ----------------------------------------------------------------------
# Cliente
# ----------------------------------------------------------------------
class NVDClient:
    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient | None = None,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._url = settings.nvd_api_url
        key = settings.nvd_api_key.get_secret_value() if settings.nvd_api_key else None
        self._headers = {"apiKey": key} if key else {}
        self._delay = _DELAY_WITH_KEY if key else _DELAY_WITHOUT_KEY
        self._max_retries = settings.nvd_max_retries
        self._sleep, self._clock = sleep, clock
        self._last_request: float | None = None

        self._owns_client = client is None
        timeout = settings.nvd_timeout_seconds
        self._client = client if client is not None else httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=min(10.0, timeout)),
            headers={"Accept": "application/json"},
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def iter_pages(
        self, by: Literal["published", "modified"], start: datetime, end: datetime
    ) -> AsyncIterator[list[NVDRecord]]:
        """Páginas de CVEs publicados o modificados entre `start` y `end`."""
        prefix = "pub" if by == "published" else "lastMod"
        for window_start, window_end in iter_windows(start, end):
            index = 0
            while True:
                body = await self._get(
                    {
                        f"{prefix}StartDate": _format_date(window_start),
                        f"{prefix}EndDate": _format_date(window_end),
                        "resultsPerPage": PAGE_SIZE,
                        "startIndex": index,
                    }
                )
                items = body.get("vulnerabilities") or []
                total = int(body.get("totalResults", 0))
                if index == 0:
                    logger.info(
                        "NVD: %d CVEs entre %s y %s",
                        total, _format_date(window_start), _format_date(window_end),
                    )
                records = [r for r in (parse_record(i) for i in items) if r is not None]
                if records:
                    yield records
                index += len(items)
                if not items or index >= total:
                    break

    # ------------------------------------------------------------------
    async def _throttle(self) -> None:
        """Respeta el límite de peticiones del NVD (cada petición cuenta, también los reintentos)."""
        if self._last_request is not None:
            wait = self._delay - (self._clock() - self._last_request)
            if wait > 0:
                await self._sleep(wait)
        self._last_request = self._clock()

    async def _get_once(self, params: dict[str, Any]) -> dict[str, Any]:
        await self._throttle()
        response = await self._client.get(self._url, params=params, headers=self._headers)
        if response.is_success:
            try:
                return response.json()
            except ValueError as exc:  # p. ej. página de mantenimiento con estado 200
                raise _RetryableStatus(response.status_code, "respuesta que no es JSON") from exc
        status = response.status_code
        if status in _RETRYABLE_STATUS or status >= 500:
            raise _RetryableStatus(status)
        raise NVDRequestError(f"El NVD rechazó la petición (HTTP {status}): {response.text[:300]}")

    async def _get(self, params: dict[str, Any]) -> dict[str, Any]:
        attempts = self._max_retries + 1
        retrying = AsyncRetrying(
            stop=stop_after_attempt(attempts),
            wait=_BACKOFF,
            retry=retry_if_exception_type((httpx.TransportError, _RetryableStatus)),
            before_sleep=_log_before_sleep,
            reraise=True,
        )
        body: dict[str, Any] = {}
        try:
            async for attempt in retrying:
                with attempt:
                    body = await self._get_once(params)
        except (httpx.TransportError, _RetryableStatus) as exc:
            raise NVDUnavailableError(
                f"El NVD no responde tras {attempts} intentos ({_describe(exc)})"
            ) from exc
        return body
