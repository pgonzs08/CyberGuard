"""Runtime: crea los componentes de qdrant_service y gestiona su ciclo de vida.

El arranque NO bloquea el servicio: `start()` lanza una tarea en segundo plano
que espera a Qdrant y a NVIDIA NIM, inicializa las colecciones y pone en marcha
el UpdateWorker. Así `/health` responde enseguida aunque las dependencias
tarden en estar listas (README 7.5: la ingestión no es bloqueante al arrancar).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import TYPE_CHECKING

from app.services.cve_sync import CVESyncService
from app.services.embedding_service import EmbeddingService
from app.services.grpc_server import GRPCServer
from app.services.mitre_sync import MitreSyncService
from app.services.nvd_client import NVDClient
from app.services.qdrant_handler import QdrantHandler
from app.services.taxii_client import TAXIIClient
from app.services.update_worker import UpdateWorker

if TYPE_CHECKING:
    from app.config import Settings

logger = logging.getLogger("qdrant_service.runtime")

_BOOTSTRAP_DELAY_START = 5.0
_BOOTSTRAP_DELAY_MAX = 60.0


class Runtime:
    def __init__(
        self,
        settings: Settings,
        *,
        embeddings: EmbeddingService | None = None,
        handler: QdrantHandler | None = None,
        nvd: NVDClient | None = None,
        taxii: TAXIIClient | None = None,
        grpc_server: GRPCServer | None = None,
    ) -> None:
        self._settings = settings
        self.embeddings = embeddings or EmbeddingService(settings)
        self.handler = handler or QdrantHandler(settings)
        self.nvd = nvd or NVDClient(settings)
        self.taxii = taxii or TAXIIClient(settings)
        self.cve_sync = CVESyncService(settings, self.nvd, self.embeddings, self.handler)
        self.mitre_sync = MitreSyncService(settings, self.taxii, self.embeddings, self.handler)
        # Una tarea independiente por fuente: el fallo de una no afecta a la otra.
        self.worker = UpdateWorker(settings, [self.cve_sync, self.mitre_sync])
        # El servidor recibe solo la capa de LECTURA: el backend no puede escribir.
        self.grpc = grpc_server or GRPCServer(settings, self.handler.reader, self.embeddings)
        self.ready = False
        self._bootstrap_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        # Primero el servidor gRPC, que no depende de nada: así, mientras Qdrant y NIM
        # se inicializan, el backend recibe UNAVAILABLE/DEGRADED y no "conexión rechazada".
        await self.grpc.start()
        self._bootstrap_task = asyncio.create_task(self._bootstrap(), name="bootstrap")

    async def _bootstrap(self) -> None:
        logger.info("Esperando a Qdrant y a NVIDIA NIM para inicializar las colecciones...")
        delay = _BOOTSTRAP_DELAY_START
        while True:
            try:
                dimension = await self.embeddings.get_dimension()
                await self.handler.initialize(dimension, self._settings.nvidia_embedding_model)
                self.worker.start()
                self.ready = True
                logger.info("qdrant_service inicializado (dimensión de embeddings: %d)", dimension)
                return
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - se reintenta con cualquier fallo
                logger.error(
                    "Inicialización fallida (%s: %s). Reintento en %.0f s",
                    type(exc).__name__, exc, delay,
                )
                await asyncio.sleep(delay)
                delay = min(delay * 2, _BOOTSTRAP_DELAY_MAX)

    async def stop(self) -> None:
        await self.grpc.stop()
        if self._bootstrap_task:
            self._bootstrap_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._bootstrap_task
        await self.worker.stop()
        await self.nvd.aclose()
        await self.taxii.aclose()
        await self.embeddings.aclose()
        await self.handler.aclose()