"""Sincronización única de las colecciones (Cloud Run Job).

En Docker Compose, el UpdateWorker sincroniza en segundo plano dentro del propio
servicio. En Cloud Run eso no es posible: la CPU de un servicio solo está
disponible mientras atiende peticiones. Allí el servicio se despliega con
SYNC_ENABLED=false y Cloud Scheduler lanza periódicamente este job, que:

  1. espera a Qdrant y a NVIDIA NIM e inicializa las colecciones;
  2. ejecuta UNA sincronización de cada fuente (CVEs y MITRE ATT&CK), en
     paralelo e independientes: el fallo de una no detiene a la otra;
  3. termina.

Las sincronizaciones son incrementales (parten de la última satisfactoria) y
seguras de repetir, igual que en el UpdateWorker.

Arranque: python -m app.sync_job
Código de salida: 0 si todas las fuentes se sincronizan; 1 si alguna falla
(Cloud Run marca entonces la ejecución como fallida y la reintenta según
`max_retries`).
"""

from __future__ import annotations

import asyncio
import logging
import sys
from typing import TYPE_CHECKING

from app.config import get_settings
from app.services.cve_sync import CVESyncService
from app.services.embedding_service import EmbeddingService
from app.services.mitre_sync import MitreSyncService
from app.services.nvd_client import NVDClient
from app.services.qdrant_handler import QdrantHandler
from app.services.taxii_client import TAXIIClient

if TYPE_CHECKING:
    from app.config import Settings

logger = logging.getLogger("qdrant_service.sync_job")


async def sync_once(settings: Settings) -> bool:
    """Sincroniza cada fuente una vez. Devuelve True si todas terminan bien."""
    embeddings = EmbeddingService(settings)
    handler = QdrantHandler(settings)
    nvd = NVDClient(settings)
    taxii = TAXIIClient(settings)
    try:
        dimension = await embeddings.get_dimension()
        await handler.initialize(dimension, settings.nvidia_embedding_model)

        tasks = [
            CVESyncService(settings, nvd, embeddings, handler),
            MitreSyncService(settings, taxii, embeddings, handler),
        ]
        results = await asyncio.gather(*(t.run() for t in tasks), return_exceptions=True)

        ok = True
        for task, result in zip(tasks, results, strict=True):
            if isinstance(result, BaseException):
                ok = False
                logger.error(
                    "Sincronización '%s' fallida (%s: %s)",
                    task.name, type(result).__name__, result,
                )
            else:
                logger.info("Sincronización '%s' completada: %s", task.name, result)
        return ok
    finally:
        await nvd.aclose()
        await taxii.aclose()
        await embeddings.aclose()
        await handler.aclose()


def main() -> int:
    # Si la configuración es inválida, falla aquí con un mensaje claro.
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    logger.info("Iniciando sincronización única de qdrant_service")
    try:
        ok = asyncio.run(sync_once(settings))
    except Exception:
        logger.exception("La sincronización no pudo completarse")
        return 1
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
