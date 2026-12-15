"""CVESyncService: mantiene la colección de CVEs sincronizada con el NVD.

Es la parte de IngestionService que corresponde a los CVEs (README 7.5). Lo
ejecuta UpdateWorker; el backend no puede invocarlo.

MODOS
-----
  * backfill     Primera sincronización (o colección nueva): CVEs publicados en
                 los últimos `NVD_BACKFILL_YEARS` años.
  * incremental  Resto: CVEs modificados desde la última sincronización
                 satisfactoria.
  * rebuild      El modelo de embeddings cambió: se construye una colección
                 nueva con una carga inicial completa y se activa con un cambio
                 atómico de alias. Mientras tanto las consultas no están
                 disponibles, porque los vectores antiguos ya no sirven.

SINCRONIZACIÓN INCREMENTAL E IDEMPOTENTE
----------------------------------------
Cada página del NVD se procesa y se escribe por separado (memoria constante y
progreso persistente). Por cada CVE se compara con lo almacenado:

    no existe                         -> embedding + escritura   (new)
    el texto vectorizado cambió       -> embedding + escritura   (modified)
    solo cambió otra información      -> solo payload            (payload_only)
    sin cambios                       -> nada                    (unchanged)
    rechazado por el NVD              -> se elimina              (deleted)

Gracias a ello, repetir o reanudar una sincronización interrumpida no duplica
datos ni repite embeddings ya generados.

MARCA DE AGUA
-------------
Se guarda como `last_successful_sync_at` el INSTANTE DE INICIO de la
sincronización, no el de fin: lo modificado mientras se ejecutaba se recoge en la
siguiente. Un fallo no la mueve. Además se retrocede `_OVERLAP` al consultar,
por si el NVD publica con retraso.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from app.domain import CollectionState, IndexedCVE, content_hash
from app.services.qdrant_handler import CollectionNotReadyError, CollectionWriter

if TYPE_CHECKING:
    from app.config import Settings
    from app.services.embedding_service import EmbeddingService
    from app.services.nvd_client import NVDClient, NVDRecord
    from app.services.qdrant_handler import QdrantHandler

logger = logging.getLogger("qdrant_service.cve_sync")

_OVERLAP = timedelta(hours=1)
_FIRST_YEAR = datetime(1999, 1, 1, tzinfo=UTC)


@dataclass
class SyncStats:
    mode: str
    pages: int = 0
    new: int = 0
    modified: int = 0
    payload_only: int = 0
    unchanged: int = 0
    deleted: int = 0
    skipped: int = 0  # sin descripción utilizable
    embedded: int = 0
    duration_seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _is_newer(candidate: datetime | None, stored: datetime | None) -> bool:
    return candidate is not None and (stored is None or candidate > stored)


class CVESyncService:
    name = "cves"

    def __init__(
        self,
        settings: Settings,
        nvd: NVDClient,
        embeddings: EmbeddingService,
        handler: QdrantHandler,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._settings = settings
        self._nvd = nvd
        self._embeddings = embeddings
        self._handler = handler
        self._clock = clock

    # ------------------------------------------------------------------
    # Interfaz para UpdateWorker
    # ------------------------------------------------------------------
    async def run(self) -> SyncStats:
        return await self.sync()

    async def last_success_at(self) -> datetime | None:
        """Cuándo terminó bien la última sincronización (None si nunca o si hay que reconstruir)."""
        try:
            writer = await self._handler.writer("cves")
        except CollectionNotReadyError:
            return None
        return (await writer.get_sync_state()).last_successful_sync_at

    # ------------------------------------------------------------------
    async def sync(self) -> SyncStats:
        if self._handler.collection_state("cves") is CollectionState.NEEDS_REBUILD:
            return await self._rebuild()
        writer = await self._handler.writer("cves")
        state = await writer.get_sync_state()
        return await self._run(writer, state.last_successful_sync_at)

    async def _rebuild(self) -> SyncStats:
        model = self._settings.nvidia_embedding_model
        logger.warning("Cambió el modelo de embeddings: reconstruyendo la colección de CVEs")
        dimension = await self._embeddings.get_dimension()
        staging = await self._handler.begin_rebuild("cves", dimension, model)
        try:
            stats = await self._run(staging, None, mode="rebuild")
            await staging.commit()
        except BaseException:
            with contextlib.suppress(Exception):
                await staging.abort()
            raise
        return stats

    async def _run(
        self, writer: CollectionWriter, watermark: datetime | None, *, mode: str | None = None
    ) -> SyncStats:
        started = self._clock()
        if watermark is None:
            start, by = self._backfill_start(started), "published"
            mode = mode or "backfill"
        else:
            start, by = watermark - _OVERLAP, "modified"
            mode = mode or "incremental"

        stats = SyncStats(mode=mode)
        logger.info("Sincronización de CVEs (%s) desde %s", mode, start.isoformat())
        try:
            async for page in self._nvd.iter_pages(by, start, started):
                await self._process_page(writer, page, stats)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            stats.duration_seconds = round((self._clock() - started).total_seconds(), 1)
            with contextlib.suppress(Exception):  # no enmascarar el error original
                await writer.record_sync(
                    ok=False, stats=stats.to_dict(), error=f"{type(exc).__name__}: {exc}"
                )
            logger.error("Sincronización de CVEs fallida tras %d páginas: %s", stats.pages, exc)
            raise

        stats.duration_seconds = round((self._clock() - started).total_seconds(), 1)
        await writer.record_sync(ok=True, stats=stats.to_dict(), at=started)
        logger.info("Sincronización de CVEs completada: %s", stats.to_dict())
        return stats

    def _backfill_start(self, now: datetime) -> datetime:
        years = self._settings.nvd_backfill_years
        return _FIRST_YEAR if years is None else now - timedelta(days=365 * years)

    # ------------------------------------------------------------------
    async def _process_page(
        self, writer: CollectionWriter, page: list[NVDRecord], stats: SyncStats
    ) -> None:
        stats.pages += 1
        indexed = await writer.get_indexed_records([r.cve_id for r in page])

        to_embed: list[tuple[Any, str]] = []
        payload_only: list[IndexedCVE] = []
        rejected: list[str] = []

        for record in page:
            if record.rejected:
                if record.cve_id in indexed:
                    rejected.append(record.cve_id)
                continue
            if record.cve is None:
                stats.skipped += 1
                continue

            cve = record.cve
            digest = content_hash(cve.embedding_text())
            stored = indexed.get(cve.cve_id)
            if stored is None:
                stats.new += 1
                to_embed.append((cve, digest))
            elif stored.content_hash != digest:
                stats.modified += 1
                to_embed.append((cve, digest))
            elif _is_newer(cve.last_modified_at, stored.last_modified_at):
                stats.payload_only += 1
                payload_only.append(IndexedCVE(cve, digest, None))  # conserva el vector
            else:
                stats.unchanged += 1

        items = list(payload_only)
        if to_embed:
            logger.info(
                "CVEs, página %d: generando embeddings de %d documentos (puede tardar varios minutos)",
                stats.pages, len(to_embed),
            )
            vectors = await self._embeddings.embed_documents([c.embedding_text() for c, _ in to_embed])
            items += [IndexedCVE(c, d, v) for (c, d), v in zip(to_embed, vectors, strict=True)]
            stats.embedded += len(to_embed)
        if items:
            await writer.upsert_cves(items)
        if rejected:
            await writer.delete(rejected)
            stats.deleted += len(rejected)
        logger.info(
            "CVEs, página %d completada: %d nuevos, %d modificados, %d solo payload, "
            "%d sin cambios, %d eliminados (acumulado: %d embeddings)",
            stats.pages, stats.new, stats.modified, stats.payload_only,
            stats.unchanged, stats.deleted, stats.embedded,
        )