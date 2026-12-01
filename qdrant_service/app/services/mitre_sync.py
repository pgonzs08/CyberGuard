"""MitreSyncService: mantiene la colección de MITRE ATT&CK sincronizada por TAXII 2.1.

Es la parte de IngestionService que corresponde a ATT&CK (README 7.5). Lo
ejecuta UpdateWorker; el backend no puede invocarlo.

ESTRATEGIA
----------
1. Detección de cambios (TAXII). Con una sincronización previa, se pregunta a
   cada colección si el servidor ha añadido objetos desde entonces
   (`added_after`). Si no hay cambios, termina con una sola petición ligera por
   colección.
2. Refresco completo. Si hay cambios (o es la primera vez), se descargan todos
   los objetos necesarios y se reconstruye el modelo completo. No se procesan
   deltas porque las mitigaciones y la relación técnica/subtécnica viven en
   objetos `relationship` aparte, que pueden cambiar sin que cambie la técnica.
   El conjunto es pequeño (alrededor de mil objetos útiles) y las versiones de
   ATT&CK salen pocas veces al año, así que reconstruir es más simple y más
   robusto.
3. Escritura selectiva, comparando con lo almacenado:

       no existe                         -> embedding + escritura   (new)
       el texto vectorizado cambió       -> embedding + escritura   (modified)
       sin cambio de texto               -> solo payload            (refreshed)
       ya no está en el servidor,
       o fue revocado u obsoleto         -> se elimina              (deleted)

   Refrescar el payload de todo lo demás es barato y garantiza que cambios en
   mitigaciones, tácticas o jerarquía se reflejen aunque la técnica no cambie.

SEGURIDAD DE LOS DATOS
----------------------
No se escribe ni se borra nada hasta haber descargado COMPLETO el conjunto: un
fallo a mitad de la descarga no deja la colección a medias. Y si el servidor
devuelve un conjunto vacío no se borra nada: lo trata como un error.

MARCA DE AGUA
-------------
Como en los CVEs, es el instante de INICIO de la última sincronización
satisfactoria (con un margen de `_OVERLAP`). Es solo una pista para
`added_after`: si fuera imprecisa, el coste sería un refresco completo
innecesario, nunca datos incorrectos.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from app.domain import CollectionState, IndexedMitre, content_hash
from app.services.qdrant_handler import CollectionNotReadyError, CollectionWriter
from app.services.stix_attack import AttackBuilder
from app.services.taxii_client import TAXIIError

if TYPE_CHECKING:
    from app.config import Settings
    from app.services.embedding_service import EmbeddingService
    from app.services.qdrant_handler import QdrantHandler
    from app.services.taxii_client import TAXIIClient

logger = logging.getLogger("qdrant_service.mitre_sync")

_OVERLAP = timedelta(hours=1)


@dataclass
class MitreSyncStats:
    mode: str  # full | incremental | unchanged | rebuild
    collections: list[str] = field(default_factory=list)
    fetched_objects: int = 0
    tactics: int = 0
    techniques: int = 0
    new: int = 0
    modified: int = 0
    refreshed: int = 0
    deleted: int = 0
    embedded: int = 0
    duration_seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class MitreSyncService:
    name = "mitre"

    def __init__(
        self,
        settings: Settings,
        taxii: TAXIIClient,
        embeddings: EmbeddingService,
        handler: QdrantHandler,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._settings = settings
        self._taxii = taxii
        self._embeddings = embeddings
        self._handler = handler
        self._clock = clock

    # ------------------------------------------------------------------
    # Interfaz para UpdateWorker
    # ------------------------------------------------------------------
    async def run(self) -> MitreSyncStats:
        return await self.sync()

    async def last_success_at(self) -> datetime | None:
        try:
            writer = await self._handler.writer("mitre")
        except CollectionNotReadyError:
            return None
        return (await writer.get_sync_state()).last_successful_sync_at

    # ------------------------------------------------------------------
    async def sync(self) -> MitreSyncStats:
        if self._handler.collection_state("mitre") is CollectionState.NEEDS_REBUILD:
            return await self._rebuild()
        writer = await self._handler.writer("mitre")
        state = await writer.get_sync_state()
        return await self._run(writer, state.last_successful_sync_at)

    async def _rebuild(self) -> MitreSyncStats:
        logger.warning("Cambió el modelo de embeddings: reconstruyendo la colección de MITRE")
        dimension = await self._embeddings.get_dimension()
        staging = await self._handler.begin_rebuild(
            "mitre", dimension, self._settings.nvidia_embedding_model
        )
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
    ) -> MitreSyncStats:
        started = self._clock()
        stats = MitreSyncStats(mode=mode or ("full" if watermark is None else "incremental"))
        try:
            collections = await self._taxii.resolve_collections(self._settings.mitre_collection_names)
            stats.collections = [c.title for c in collections]

            if watermark is not None and stats.mode != "rebuild":
                after = watermark - _OVERLAP
                changed = [await self._taxii.has_changes(c.id, after) for c in collections]
                if not any(changed):
                    stats.mode = "unchanged"
                    logger.info(
                        "MITRE ATT&CK sin cambios desde %s (%s)",
                        after.isoformat(), ", ".join(stats.collections),
                    )
                    return await self._finish(writer, stats, started)

            logger.info(
                "Sincronización de MITRE ATT&CK (%s): descargando %s",
                stats.mode, ", ".join(stats.collections),
            )
            builder = AttackBuilder()
            for collection in collections:
                async for page in self._taxii.iter_objects(collection.id):
                    builder.add(page)
                    stats.fetched_objects += len(page)
                    logger.info(
                        "MITRE ATT&CK, '%s': %d objetos descargados", collection.title,
                        stats.fetched_objects,
                    )
            model = builder.build()
            if not model.items:
                raise TAXIIError(
                    "El servidor TAXII no devolvió ninguna técnica ni táctica; "
                    "no se modifica la colección"
                )
            await self._apply(writer, model, stats)
            return await self._finish(writer, stats, started)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            stats.duration_seconds = round((self._clock() - started).total_seconds(), 1)
            with contextlib.suppress(Exception):  # no enmascarar el error original
                await writer.record_sync(
                    ok=False, stats=stats.to_dict(), error=f"{type(exc).__name__}: {exc}"
                )
            logger.error("Sincronización de MITRE ATT&CK fallida: %s", exc)
            raise

    async def _finish(
        self, writer: CollectionWriter, stats: MitreSyncStats, started: datetime
    ) -> MitreSyncStats:
        stats.duration_seconds = round((self._clock() - started).total_seconds(), 1)
        await writer.record_sync(ok=True, stats=stats.to_dict(), at=started)
        logger.info("Sincronización de MITRE ATT&CK completada: %s", stats.to_dict())
        return stats

    # ------------------------------------------------------------------
    async def _apply(self, writer: CollectionWriter, model, stats: MitreSyncStats) -> None:
        indexed = await writer.get_indexed_state()  # unos cientos de entradas: cabe en memoria
        items = model.items
        stats.tactics, stats.techniques = len(model.tactics), len(model.techniques)

        to_embed: list[tuple[str, Any, str]] = []
        keep: list[IndexedMitre] = []
        for stix_id, obj in items:
            digest = content_hash(obj.embedding_text())
            stored = indexed.get(stix_id)
            if stored is None:
                stats.new += 1
                to_embed.append((stix_id, obj, digest))
            elif stored.content_hash != digest:
                stats.modified += 1
                to_embed.append((stix_id, obj, digest))
            else:
                stats.refreshed += 1
                keep.append(IndexedMitre(stix_id, obj, digest, None))  # conserva el vector

        entries = list(keep)
        if to_embed:
            logger.info("MITRE ATT&CK: generando embeddings de %d objetos", len(to_embed))
            vectors = await self._embeddings.embed_documents(
                [obj.embedding_text() for _, obj, _ in to_embed]
            )
            entries += [
                IndexedMitre(stix_id, obj, digest, vector)
                for (stix_id, obj, digest), vector in zip(to_embed, vectors, strict=True)
            ]
            stats.embedded = len(to_embed)
        await writer.upsert_mitre(entries)

        current = {stix_id for stix_id, _ in items}
        stale = [sid for sid in indexed if sid not in current]
        if stale:
            await writer.delete(stale)
            stats.deleted = len(stale)
