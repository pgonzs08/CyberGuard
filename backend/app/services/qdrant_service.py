"""Cliente gRPC de QDrant Handler (microservicio `qdrant_service`).

Es la ÚNICA vía del backend a la base de conocimiento. El backend no habla con
Qdrant (ni conoce su dirección): consulta al microservicio, que genera los
embeddings, busca y devuelve los resultados. La interfaz es de SOLO LECTURA:
no existe ninguna operación para añadir, modificar ni eliminar documentos
(README 7.3 y 7.8).

Variables de entorno:
    QDRANT_SERVICE_HOST      Host del microservicio.          (qdrant_service)
    QDRANT_SERVICE_PORT      Puerto gRPC.                     (50051)
    QDRANT_SERVICE_TIMEOUT   Plazo por llamada, en segundos.  (15)
    QDRANT_SERVICE_TLS       Conexión cifrada (true/false).   (false)
                             Activarlo cuando el servicio está detrás de un
                             endpoint HTTPS, como Cloud Run (*.run.app:443).

Las llamadas `search*` conservan el contrato original de este módulo: nunca
lanzan excepciones, registran el error y devuelven una lista vacía, de modo que
un fallo de la base de conocimiento no rompe al agente. El resto de operaciones
(consultas por ID y listados) sí lanzan excepciones, para que la API REST pueda
responder con el código HTTP adecuado:

    QdrantServiceUnavailable     -> 503  (servicio caído, saturado o sin respuesta)
    QdrantServiceInvalidRequest  -> 400/422
    None (en get_cve/get_technique) -> 404

Los métodos son síncronos, como antes; cada uno tiene una versión asíncrona con
prefijo `a` (`asearch`, `aget_cve`...) para llamarlos desde `async def` sin
bloquear el bucle de eventos.

Requiere los stubs generados a partir de qdrant_service.proto
(ver scripts/generate_stubs.sh).
"""

import asyncio
import json
import logging
import os
from datetime import UTC
from functools import lru_cache
from typing import Any

import grpc

logger = logging.getLogger(__name__)

_SERVICE = "cyberguard.qdrant.v1.QdrantService"

# Reintentos del propio canal, solo ante UNAVAILABLE (p. ej. el microservicio se
# está reiniciando). Las demás respuestas se devuelven tal cual.
_CHANNEL_OPTIONS = [
    ("grpc.enable_retries", 1),
    (
        "grpc.service_config",
        json.dumps(
            {
                "methodConfig": [
                    {
                        "name": [{"service": _SERVICE}],
                        "retryPolicy": {
                            "maxAttempts": 3,
                            "initialBackoff": "0.2s",
                            "maxBackoff": "2s",
                            "backoffMultiplier": 2,
                            "retryableStatusCodes": ["UNAVAILABLE"],
                        },
                    }
                ]
            }
        ),
    ),
]


# ----------------------------------------------------------------------
# Errores
# ----------------------------------------------------------------------
class QdrantServiceError(Exception):
    """Error al consultar qdrant_service."""


class QdrantServiceUnavailable(QdrantServiceError):
    """El microservicio no está disponible o no respondió a tiempo."""


class QdrantServiceInvalidRequest(QdrantServiceError, ValueError):
    """El microservicio rechazó los parámetros (consulta vacía, ID mal formado...)."""


class QdrantServiceNotFound(QdrantServiceError):
    """El documento solicitado no está indexado."""


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "on", "yes"}


def _translate(exc: grpc.RpcError) -> QdrantServiceError:
    code = exc.code() if callable(getattr(exc, "code", None)) else None
    details = exc.details() if callable(getattr(exc, "details", None)) else str(exc)
    if code == grpc.StatusCode.NOT_FOUND:
        return QdrantServiceNotFound(details)
    if code == grpc.StatusCode.INVALID_ARGUMENT:
        return QdrantServiceInvalidRequest(details)
    if code in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
        return QdrantServiceUnavailable(f"{code.name}: {details}")
    name = code.name if code else "desconocido"
    return QdrantServiceError(f"{name}: {details}")


def _load_generated_code():
    try:
        from app.grpc_gen import qdrant_service_pb2, qdrant_service_pb2_grpc
    except ImportError as exc:  # pragma: no cover - depende del entorno
        raise ImportError(
            "Faltan los stubs gRPC de qdrant_service. Genéralos con "
            "scripts/generate_stubs.sh (ver el Dockerfile del backend)."
        ) from exc
    return qdrant_service_pb2, qdrant_service_pb2_grpc


# ----------------------------------------------------------------------
# Conversión de mensajes Protobuf a estructuras simples
# ----------------------------------------------------------------------
def _enum_name(enum_wrapper: Any, value: int, prefix: str) -> str:
    return enum_wrapper.Name(value).removeprefix(prefix)


def _timestamp(msg: Any, field: str) -> str | None:
    if not msg.HasField(field):
        return None
    return getattr(msg, field).ToDatetime().replace(tzinfo=UTC).isoformat()


class QdrantService:
    def __init__(
        self,
        *,
        target: str | None = None,
        timeout: float | None = None,
        stub: Any = None,
        pb2: Any = None,
    ) -> None:
        """Conecta (de forma perezosa) con qdrant_service.

        `stub` y `pb2` solo se pasan en pruebas, para sustituir al servidor.
        """
        host = os.getenv("QDRANT_SERVICE_HOST", "qdrant_service")
        port = os.getenv("QDRANT_SERVICE_PORT", "50051")
        self.target = target or f"{host}:{port}"
        self.timeout = (
            timeout if timeout is not None
            else float(os.getenv("QDRANT_SERVICE_TIMEOUT", "15"))
        )

        self._channel = None
        if stub is None:
            pb2, pb2_grpc = _load_generated_code()
            # Un único canal compartido y seguro entre hilos; no se debe crear uno
            # por petición. En la red interna de Docker va sin TLS; en Cloud Run
            # (QDRANT_SERVICE_TLS=true) el servicio solo se expone por HTTPS.
            if _env_flag("QDRANT_SERVICE_TLS"):
                self._channel = grpc.secure_channel(
                    self.target, grpc.ssl_channel_credentials(), options=_CHANNEL_OPTIONS
                )
            else:
                self._channel = grpc.insecure_channel(self.target, options=_CHANNEL_OPTIONS)
            stub = pb2_grpc.QdrantServiceStub(self._channel)
        elif pb2 is None:
            raise ValueError("Si se indica `stub` también hay que indicar `pb2`")
        self._pb2 = pb2
        self._stub = stub

    def close(self) -> None:
        if self._channel is not None:
            self._channel.close()
            self._channel = None

    def _call(self, method: Any, request: Any) -> Any:
        try:
            return method(request, timeout=self.timeout)
        except grpc.RpcError as exc:
            raise _translate(exc) from exc

    # ------------------------------------------------------------------
    # Estado
    # ------------------------------------------------------------------
    def check_connection(self) -> bool:
        """¿Está el microservicio listo para atender TODAS las consultas?

        False si no responde o si está degradado (p. ej. NVIDIA NIM caído: las
        consultas por ID siguen funcionando pero las búsquedas no).
        """
        try:
            return self.get_health()["status"] == "SERVING"
        except Exception as exc:  # noqa: BLE001
            logger.warning("[QDRANT_SERVICE] Sin conexión con qdrant_service: %s", exc)
            return False

    def get_health(self) -> dict[str, Any]:
        """Estado detallado: SERVING | DEGRADED | NOT_SERVING y el de cada colección."""
        response = self._call(self._stub.HealthCheck, self._pb2.HealthCheckRequest())
        return {
            "status": _enum_name(self._pb2.ServingStatus, response.status, "SERVING_STATUS_"),
            "collections": [
                {
                    "name": c.name,
                    "documents_count": c.documents_count,
                    "last_successful_sync_at": _timestamp(c, "last_successful_sync_at"),
                }
                for c in response.collections
            ],
        }

    # ------------------------------------------------------------------
    # Búsqueda semántica (RAG). Nunca lanza excepciones.
    # ------------------------------------------------------------------
    def search(self, query: str, limit: int = 3) -> list[dict[str, Any]]:
        """Búsqueda semántica de CVEs.

        Args:
            query: Consulta del agente cve_agent, en lenguaje natural.
            limit: Número máximo de resultados.

        Returns:
            Lista de CVEs ordenados de mayor a menor similitud. Cada elemento es
            un diccionario con cve_id, description, severity, cvss_score,
            cvss_version, cwe_ids, references, published_at, last_modified_at
            y score (similitud). Lista vacía si no hay resultados o si falla.
        """
        if not self._valid_search(query, limit):
            return []
        try:
            request = self._pb2.SearchCVEsRequest(query=query.strip(), limit=limit)
            response = self._call(self._stub.SearchCVEs, request)
            return [{**self._cve(r.cve), "score": r.score} for r in response.results]
        except Exception:
            logger.exception("[QDRANT_SERVICE] Error durante la búsqueda de CVEs.")
            return []

    def search_mitre(self, query: str, limit: int = 3) -> list[dict[str, Any]]:
        """Búsqueda semántica de tácticas y técnicas MITRE ATT&CK.

        Cada elemento lleva `type` ("tactic" o "technique"), `score` y los campos
        propios de cada tipo. Lista vacía si no hay resultados o si falla.
        """
        if not self._valid_search(query, limit):
            return []
        try:
            request = self._pb2.SearchMITRERequest(query=query.strip(), limit=limit)
            response = self._call(self._stub.SearchMITRE, request)
            results = []
            for r in response.results:
                kind = r.WhichOneof("item")
                if kind == "tactic":
                    results.append({"type": "tactic", **self._tactic(r.tactic), "score": r.score})
                elif kind == "technique":
                    results.append(
                        {"type": "technique", **self._technique(r.technique), "score": r.score}
                    )
            return results
        except Exception:
            logger.exception("[QDRANT_SERVICE] Error durante la búsqueda en MITRE ATT&CK.")
            return []

    @staticmethod
    def _valid_search(query: str, limit: int) -> bool:
        if not query or not query.strip():
            logger.warning("La query está vacía.")
            return False
        if limit < 1:
            logger.warning("El límite debe ser mayor que cero.")
            return False
        return True

    # ------------------------------------------------------------------
    # Consulta directa (API REST). Lanzan QdrantServiceError.
    # ------------------------------------------------------------------
    def get_cve(self, cve_id: str) -> dict[str, Any] | None:
        """Un CVE por su identificador, o None si no está indexado."""
        try:
            response = self._call(self._stub.GetCVE, self._pb2.GetCVERequest(cve_id=cve_id))
        except QdrantServiceNotFound:
            return None
        return self._cve(response.cve)

    def list_cves(self, page_size: int = 20, page_token: str = "") -> dict[str, Any]:
        """Listado paginado. Devuelve {"items": [...], "next_page_token": str}.

        `next_page_token` vacío indica que no hay más páginas.
        """
        request = self._pb2.ListCVEsRequest(page_size=page_size, page_token=page_token)
        response = self._call(self._stub.ListCVEs, request)
        return {
            "items": [
                {
                    "cve_id": c.cve_id,
                    "severity": _enum_name(self._pb2.Severity, c.severity, "SEVERITY_"),
                    "summary": c.summary,
                }
                for c in response.cves
            ],
            "next_page_token": response.next_page_token,
        }

    def get_technique(self, technique_id: str) -> dict[str, Any] | None:
        """Una técnica o subtécnica por su identificador, o None si no está indexada."""
        request = self._pb2.GetTechniqueRequest(technique_id=technique_id)
        try:
            response = self._call(self._stub.GetTechnique, request)
        except QdrantServiceNotFound:
            return None
        return self._technique(response.technique)

    def list_tactics(self) -> list[dict[str, Any]]:
        """Todas las tácticas ATT&CK indexadas."""
        response = self._call(self._stub.ListTactics, self._pb2.ListTacticsRequest())
        return [self._tactic(t) for t in response.tactics]

    # ------------------------------------------------------------------
    # Versiones asíncronas
    # ------------------------------------------------------------------
    async def acheck_connection(self) -> bool:
        return await asyncio.to_thread(self.check_connection)

    async def aget_health(self) -> dict[str, Any]:
        return await asyncio.to_thread(self.get_health)

    async def asearch(self, query: str, limit: int = 3) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self.search, query, limit)

    async def asearch_mitre(self, query: str, limit: int = 3) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self.search_mitre, query, limit)

    async def aget_cve(self, cve_id: str) -> dict[str, Any] | None:
        return await asyncio.to_thread(self.get_cve, cve_id)

    async def alist_cves(self, page_size: int = 20, page_token: str = "") -> dict[str, Any]:
        return await asyncio.to_thread(self.list_cves, page_size, page_token)

    async def aget_technique(self, technique_id: str) -> dict[str, Any] | None:
        return await asyncio.to_thread(self.get_technique, technique_id)

    async def alist_tactics(self) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self.list_tactics)

    # ------------------------------------------------------------------
    # Conversión de mensajes
    # ------------------------------------------------------------------
    def _cve(self, cve: Any) -> dict[str, Any]:
        return {
            "cve_id": cve.cve_id,
            "description": cve.description,
            "severity": _enum_name(self._pb2.Severity, cve.severity, "SEVERITY_"),
            # `optional`: ausente si la fuente no da puntuación (0.0 es un valor válido).
            "cvss_score": cve.cvss_score if cve.HasField("cvss_score") else None,
            "cvss_version": cve.cvss_version,
            "cwe_ids": list(cve.cwe_ids),
            "references": [{"url": r.url, "source": r.source} for r in cve.references],
            "published_at": _timestamp(cve, "published_at"),
            "last_modified_at": _timestamp(cve, "last_modified_at"),
        }

    @staticmethod
    def _tactic(tactic: Any) -> dict[str, Any]:
        return {
            "tactic_id": tactic.tactic_id,
            "name": tactic.name,
            "description": tactic.description,
        }

    @staticmethod
    def _technique(technique: Any) -> dict[str, Any]:
        return {
            "technique_id": technique.technique_id,
            "name": technique.name,
            "description": technique.description,
            "tactic_ids": list(technique.tactic_ids),
            "platforms": list(technique.platforms),
            "is_subtechnique": technique.is_subtechnique,
            "parent_technique_id": technique.parent_technique_id,
            "mitigations": [
                {"mitigation_id": m.mitigation_id, "name": m.name, "description": m.description}
                for m in technique.mitigations
            ],
            "url": technique.url,
        }


# --------------------------------------------------
# Dependencia para FastAPI
# --------------------------------------------------

@lru_cache(maxsize=1)
def get_qdrant_service() -> QdrantService:
    """Fábrica del servicio (una única instancia).

    Un canal gRPC es caro de crear y está pensado para reutilizarse, por eso la
    instancia se comparte entre peticiones. Ciérrala al apagar el backend con
    `close_qdrant_service()`.
    """
    return QdrantService()


def close_qdrant_service() -> None:
    """Cierra el canal gRPC. Llamar desde el `lifespan` de FastAPI al apagar."""
    if get_qdrant_service.cache_info().currsize:
        get_qdrant_service().close()
        get_qdrant_service.cache_clear()