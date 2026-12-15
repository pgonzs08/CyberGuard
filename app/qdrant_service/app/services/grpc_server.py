"""GRPCServer: interfaz gRPC de solo lectura de qdrant_service (README 7.3 y 7.8).

Sirve las operaciones de qdrant_service.proto sobre `QdrantReader` (consultas) y
`EmbeddingService` (vectoriza el texto de las búsquedas). No recibe la capa de
escritura: el backend no tiene forma de modificar la base de conocimiento, ni
siquiera con un cliente manipulado.

El servidor es asíncrono (`grpc.aio`) y comparte el bucle de eventos con FastAPI.
Se inicia al arrancar el servicio, sin esperar a Qdrant ni a NVIDIA NIM: mientras
se inicializan, las consultas responden UNAVAILABLE y HealthCheck responde
DEGRADED, en lugar de rechazar la conexión.

CÓDIGOS DE ESTADO (ver qdrant_service.proto)
--------------------------------------------
    INVALID_ARGUMENT  consulta vacía, ID mal formado, page_token inválido.
    NOT_FOUND         GetCVE/GetTechnique con un ID no indexado.
    UNAVAILABLE       Qdrant o NVIDIA NIM no disponibles, o colección no lista.
    INTERNAL          cualquier otro fallo. Se registra con detalle, pero al
                      cliente solo se le envía un mensaje genérico.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

import grpc
from google.protobuf.timestamp_pb2 import Timestamp

from app.domain import CVE, CollectionState, Tactic, Technique
from app.services.embedding_service import EmbeddingError, EmbeddingUnavailableError
from app.services.qdrant_handler import (
    CollectionNotReadyError,
    QdrantError,
    QdrantUnavailableError,
)

if TYPE_CHECKING:
    from app.config import Settings
    from app.services.embedding_service import EmbeddingService
    from app.services.qdrant_handler import QdrantReader

logger = logging.getLogger("qdrant_service.grpc")


class _NotFound(Exception):
    """El documento pedido no está indexado."""


def _stubs_hint(exc: ModuleNotFoundError) -> str | None:
    """Explica por qué faltan los stubs, o None si el fallo no tiene que ver con ellos."""
    name = exc.name or ""
    if name == "qdrant_service_pb2":
        return (
            "Los stubs gRPC tienen una importación absoluta (`import qdrant_service_pb2`). "
            "scripts/generate_stubs.sh la convierte en relativa: vuelve a ejecutarlo."
        )
    if name.startswith("app.grpc_gen"):
        return (
            "Faltan los stubs gRPC (app/grpc_gen). Se generan al CONSTRUIR la imagen: con Docker, "
            "reconstruye con `docker compose up --build` (`watch` sincroniza el código, pero no "
            "reconstruye la imagen por sí solo); sin Docker, ejecuta `sh scripts/generate_stubs.sh`."
        )
    return None


def _load_generated_code():
    try:
        from app.grpc_gen import qdrant_service_pb2, qdrant_service_pb2_grpc
    except ModuleNotFoundError as exc:
        hint = _stubs_hint(exc)
        if hint is None:
            raise
        raise ImportError(hint) from exc
    # Cualquier otro ImportError (p. ej. un protobuf más antiguo que el generador) se
    # propaga tal cual, para no ocultar su causa real.
    return qdrant_service_pb2, qdrant_service_pb2_grpc


def _timestamp(value: datetime) -> Timestamp:
    ts = Timestamp()
    ts.FromDatetime(value)
    return ts


class QdrantServicer:
    """Implementación de qdrant.v1.QdrantService. Solo operaciones de lectura."""

    def __init__(
        self, settings: Settings, reader: QdrantReader, embeddings: EmbeddingService, pb2: Any
    ) -> None:
        self._settings = settings
        self._reader = reader
        self._embeddings = embeddings
        self._pb2 = pb2

    # ------------------------------------------------------------------
    # RPC
    # ------------------------------------------------------------------
    async def SearchCVEs(self, request, context):
        return await self._run(context, lambda: self._search_cves(request))

    async def SearchMITRE(self, request, context):
        return await self._run(context, lambda: self._search_mitre(request))

    async def GetCVE(self, request, context):
        return await self._run(context, lambda: self._get_cve(request))

    async def ListCVEs(self, request, context):
        return await self._run(context, lambda: self._list_cves(request))

    async def GetTechnique(self, request, context):
        return await self._run(context, lambda: self._get_technique(request))

    async def ListTactics(self, request, context):
        return await self._run(context, lambda: self._list_tactics())

    async def HealthCheck(self, request, context):
        return await self._run(context, lambda: self._health())

    # ------------------------------------------------------------------
    # Gestión de errores
    # ------------------------------------------------------------------
    async def _run(self, context, operation: Callable[[], Awaitable[Any]]):
        """Ejecuta una operación y traduce sus errores a códigos gRPC.

        `context.abort` lanza una excepción para cortar la llamada, por lo que se
        invoca fuera de los bloques `except`.
        """
        try:
            return await operation()
        except asyncio.CancelledError:
            raise
        except _NotFound as exc:
            code, message = grpc.StatusCode.NOT_FOUND, str(exc)
        except ValueError as exc:  # entrada inválida (incluye InvalidPageTokenError)
            code, message = grpc.StatusCode.INVALID_ARGUMENT, str(exc)
        except CollectionNotReadyError as exc:
            code, message = grpc.StatusCode.UNAVAILABLE, str(exc)
        except QdrantUnavailableError:
            logger.warning("Qdrant no disponible al atender una consulta")
            code, message = grpc.StatusCode.UNAVAILABLE, "La base vectorial no está disponible"
        except EmbeddingUnavailableError:
            logger.warning("NVIDIA NIM no disponible al atender una consulta")
            code, message = grpc.StatusCode.UNAVAILABLE, "El servicio de embeddings no está disponible"
        except (EmbeddingError, QdrantError):
            logger.exception("Error al atender una consulta")
            code, message = grpc.StatusCode.INTERNAL, "Error interno del servicio"
        except Exception:
            logger.exception("Error inesperado al atender una consulta")
            code, message = grpc.StatusCode.INTERNAL, "Error interno del servicio"
        await context.abort(code, message)

    # ------------------------------------------------------------------
    # Operaciones
    # ------------------------------------------------------------------
    async def _search_cves(self, request):
        vector = await self._embeddings.embed_query(request.query)  # ValueError si está vacía
        hits = await self._reader.search_cves(vector, self._settings.resolve_limit(request.limit))
        return self._pb2.SearchCVEsResponse(
            results=[self._pb2.CVESearchResult(cve=self._cve(h.cve), score=h.score) for h in hits]
        )

    async def _search_mitre(self, request):
        vector = await self._embeddings.embed_query(request.query)
        hits = await self._reader.search_mitre(vector, self._settings.resolve_limit(request.limit))
        results = []
        for hit in hits:
            if isinstance(hit.item, Tactic):
                results.append(
                    self._pb2.MitreSearchResult(score=hit.score, tactic=self._tactic(hit.item))
                )
            else:
                results.append(
                    self._pb2.MitreSearchResult(score=hit.score, technique=self._technique(hit.item))
                )
        return self._pb2.SearchMITREResponse(results=results)

    async def _get_cve(self, request):
        cve = await self._reader.get_cve(request.cve_id)
        if cve is None:
            raise _NotFound(f"El CVE {request.cve_id.strip().upper()} no está indexado")
        return self._pb2.GetCVEResponse(cve=self._cve(cve))

    async def _list_cves(self, request):
        page = await self._reader.list_cves(
            self._settings.resolve_page_size(request.page_size), request.page_token
        )
        return self._pb2.ListCVEsResponse(
            cves=[
                self._pb2.CVESummary(
                    cve_id=item.cve_id,
                    severity=self._severity(item.severity),
                    summary=item.summary,
                )
                for item in page.items
            ],
            next_page_token=page.next_page_token,
        )

    async def _get_technique(self, request):
        technique = await self._reader.get_technique(request.technique_id)
        if technique is None:
            raise _NotFound(f"La técnica {request.technique_id.strip().upper()} no está indexada")
        return self._pb2.GetTechniqueResponse(technique=self._technique(technique))

    async def _list_tactics(self):
        tactics = await self._reader.list_tactics()
        return self._pb2.ListTacticsResponse(tactics=[self._tactic(t) for t in tactics])

    async def _health(self):
        """SERVING: todo disponible. DEGRADED: Qdrant responde, pero NVIDIA NIM no o
        alguna colección no está lista (las búsquedas no funcionan). NOT_SERVING:
        Qdrant no responde."""
        health = await self._reader.get_health()
        if not health.qdrant_ok:
            status = "NOT_SERVING"
        else:
            embeddings_ok = await self._embeddings.check_health()
            collections_ready = bool(health.collections) and all(
                c.state is CollectionState.READY for c in health.collections
            )
            status = "SERVING" if embeddings_ok and collections_ready else "DEGRADED"

        collections = []
        for c in health.collections:
            fields: dict[str, Any] = {"name": c.name, "documents_count": c.documents_count}
            if c.last_successful_sync_at is not None:
                fields["last_successful_sync_at"] = _timestamp(c.last_successful_sync_at)
            collections.append(self._pb2.CollectionStatus(**fields))
        return self._pb2.HealthCheckResponse(
            status=self._pb2.ServingStatus.Value(f"SERVING_STATUS_{status}"),
            collections=collections,
        )

    # ------------------------------------------------------------------
    # Dominio -> Protobuf
    # ------------------------------------------------------------------
    def _severity(self, severity) -> int:
        return self._pb2.Severity.Value(f"SEVERITY_{severity.value}")

    def _cve(self, cve: CVE):
        fields: dict[str, Any] = {
            "cve_id": cve.cve_id,
            "description": cve.description,
            "severity": self._severity(cve.severity),
            "cvss_version": cve.cvss_version,
            "cwe_ids": list(cve.cwe_ids),
            "references": [
                self._pb2.Reference(url=r.url, source=r.source) for r in cve.references
            ],
        }
        # Los campos opcionales solo se envían si existen: 0.0 es una puntuación válida.
        if cve.cvss_score is not None:
            fields["cvss_score"] = cve.cvss_score
        if cve.published_at is not None:
            fields["published_at"] = _timestamp(cve.published_at)
        if cve.last_modified_at is not None:
            fields["last_modified_at"] = _timestamp(cve.last_modified_at)
        return self._pb2.CVE(**fields)

    def _tactic(self, tactic: Tactic):
        return self._pb2.Tactic(
            tactic_id=tactic.tactic_id, name=tactic.name, description=tactic.description
        )

    def _technique(self, technique: Technique):
        return self._pb2.Technique(
            technique_id=technique.technique_id,
            name=technique.name,
            description=technique.description,
            tactic_ids=list(technique.tactic_ids),
            platforms=list(technique.platforms),
            is_subtechnique=technique.is_subtechnique,
            parent_technique_id=technique.parent_technique_id,
            mitigations=[
                self._pb2.Mitigation(
                    mitigation_id=m.mitigation_id, name=m.name, description=m.description
                )
                for m in technique.mitigations
            ],
            url=technique.url,
        )


class GRPCServer:
    """Ciclo de vida del servidor gRPC."""

    def __init__(
        self,
        settings: Settings,
        reader: QdrantReader,
        embeddings: EmbeddingService,
        *,
        pb2: Any = None,
        pb2_grpc: Any = None,
        server: Any = None,
    ) -> None:
        """`pb2`, `pb2_grpc` y `server` solo se pasan en pruebas."""
        if pb2 is None or pb2_grpc is None:
            pb2, pb2_grpc = _load_generated_code()
        self._settings = settings
        self._pb2_grpc = pb2_grpc
        self.servicer = QdrantServicer(settings, reader, embeddings, pb2)
        self._server = server

    @property
    def address(self) -> str:
        return f"{self._settings.grpc_host}:{self._settings.grpc_port}"

    async def start(self) -> None:
        if self._server is None:
            # SO_REUSEPORT desactivado: si el puerto está ocupado, que falle en
            # lugar de que dos procesos compartan el puerto sin avisar.
            self._server = grpc.aio.server(options=[("grpc.so_reuseport", 0)])
        self._pb2_grpc.add_QdrantServiceServicer_to_server(self.servicer, self._server)
        bound = self._server.add_insecure_port(self.address)
        if not bound:
            raise RuntimeError(f"No se pudo abrir el puerto gRPC {self.address}")
        await self._server.start()
        logger.info("Servidor gRPC (solo lectura) escuchando en %s", self.address)

    async def stop(self, grace: float = 5.0) -> None:
        """Deja terminar las llamadas en curso durante `grace` segundos."""
        if self._server is not None:
            await self._server.stop(grace)
            logger.info("Servidor gRPC detenido")