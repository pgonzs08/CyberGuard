"""QdrantHandler: único acceso a la base vectorial Qdrant (README 7.2 y 7.4).

ESTRUCTURA
----------
    QdrantHandler   Ciclo de vida (conexión, creación de colecciones) y
                    entrega de las dos capas siguientes.
    QdrantReader    Capa de LECTURA. Es lo único que recibe GRPCServer: no tiene
                    ningún método de escritura (README 7.3, política de solo
                    lectura).
    CollectionWriter Capa de ESCRITURA. Solo para IngestionService/UpdateWorker.

ALIAS Y RECONSTRUCCIÓN
----------------------
Las colecciones lógicas (`cyberguard_cves`, `cyberguard_mitre_attack`) son
alias que apuntan a una colección real con sufijo de fecha. Así, un cambio de
modelo de embeddings se resuelve sin dejar el servicio sin colección activa
(README 7.5): se construye una colección nueva con `begin_rebuild()`, se rellena
y `commit()` mueve el alias de forma atómica.

ERRORES (la capa gRPC decide el código)
---------------------------------------
    ValueError / InvalidPageTokenError   entrada inválida      -> INVALID_ARGUMENT
    CollectionNotReadyError              sin colección útil    -> UNAVAILABLE
    QdrantUnavailableError               Qdrant inaccesible    -> UNAVAILABLE
    QdrantError                          resto de fallos       -> INTERNAL
"""

from __future__ import annotations

import base64
import binascii
import logging
import uuid
from collections.abc import Awaitable, Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal, TypeVar

from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.domain import (
    CVE,
    CollectionHealth,
    CollectionState,
    CVEHit,
    CVEPage,
    CVESummary,
    Health,
    IndexedCVE,
    IndexedMitre,
    IndexedRecord,
    MitreHit,
    SyncState,
    Tactic,
    Technique,
    from_iso,
    mitre_from_payload,
    normalize_cve_id,
    normalize_technique_id,
    point_id,
    to_iso,
)

if TYPE_CHECKING:
    from app.config import Settings

logger = logging.getLogger("qdrant_service.qdrant")

Kind = Literal["cves", "mitre"]
KINDS: tuple[Kind, ...] = ("cves", "mitre")

T = TypeVar("T")

SCHEMA_VERSION = 1
_UPSERT_BATCH = 128
_SCROLL_BATCH = 1000
_DELETE_BATCH = 500
_CONNECT_ATTEMPTS = 12
_CONNECT_WAIT = wait_exponential(multiplier=0.5, max=5)

# Campos de payload con índice: los que se usan para filtrar.
_INDEXED_FIELDS: dict[Kind, tuple[str, ...]] = {
    "cves": (),  # se consulta por ID de punto, no por filtro
    "mitre": ("object_type", "external_id"),
}


# ----------------------------------------------------------------------
# Errores
# ----------------------------------------------------------------------
class QdrantError(Exception):
    """Error base."""


class QdrantUnavailableError(QdrantError):
    """No se puede contactar con Qdrant (reintentable)."""


class CollectionNotReadyError(QdrantError):
    """La colección no existe o es incompatible con el modelo actual."""


class CollectionConflictError(QdrantError):
    """Existe una colección real con el nombre reservado para un alias."""


class InvalidPageTokenError(ValueError):
    """El `page_token` recibido no es válido."""


# ----------------------------------------------------------------------
# Configuración de las colecciones
# ----------------------------------------------------------------------
def build_collection_config(dimension: int, settings: Settings) -> dict[str, Any]:
    """Argumentos de `create_collection` según el perfil de memoria.

    Con `QDRANT_LOW_MEMORY` (por defecto) la RAM solo guarda la versión binaria
    de los vectores (1 bit por dimensión, 32 veces menos que float32):

      * Vectores originales en disco y en float16: la mitad de disco que float32,
        con una pérdida de precisión irrelevante para la similitud coseno.
      * Cuantización binaria siempre en RAM: es lo que se recorre al buscar. Es
        adecuada para vectores de dimensión alta (1024 o más).
      * Payload en disco: descripciones y referencias no ocupan RAM.
      * HNSW en RAM salvo que se pida lo contrario (`QDRANT_HNSW_ON_DISK`).

    Al buscar, los candidatos se reordenan con los vectores originales
    (ver `_Core.search_params`), lo que recupera la precisión perdida al cuantizar.
    """
    if not settings.qdrant_low_memory:
        return {
            "vectors_config": models.VectorParams(size=dimension, distance=models.Distance.COSINE)
        }
    return {
        "vectors_config": models.VectorParams(
            size=dimension,
            distance=models.Distance.COSINE,
            on_disk=True,
            datatype=models.Datatype.FLOAT16,
        ),
        "quantization_config": models.BinaryQuantization(
            binary=models.BinaryQuantizationConfig(always_ram=True)
        ),
        "hnsw_config": models.HnswConfigDiff(on_disk=settings.qdrant_hnsw_on_disk),
        "on_disk_payload": True,
    }


# ----------------------------------------------------------------------
# Estado y acceso compartidos
# ----------------------------------------------------------------------
class _Core:
    """Cliente, nombres de colección y estado, compartidos por lector y escritor."""

    def __init__(self, settings: Settings, client: AsyncQdrantClient) -> None:
        self.client = client
        self.names: dict[Kind, str] = {
            "cves": settings.qdrant_cve_collection,
            "mitre": settings.qdrant_mitre_collection,
        }
        self.states: dict[Kind, CollectionState | None] = {"cves": None, "mitre": None}
        self.model: str | None = None
        # Con cuantización binaria, se reordenan los candidatos con los vectores
        # originales para recuperar la precisión.
        self.search_params: Any = (
            models.SearchParams(
                quantization=models.QuantizationSearchParams(
                    rescore=True, oversampling=settings.qdrant_search_oversampling
                )
            )
            if settings.qdrant_low_memory
            else None
        )

    async def call(self, awaitable: Awaitable[T]) -> T:
        """Ejecuta una llamada al cliente traduciendo sus errores."""
        try:
            return await awaitable
        except UnexpectedResponse as exc:
            status = getattr(exc, "status_code", None)
            if status == 404:
                raise CollectionNotReadyError("Colección o recurso inexistente en Qdrant") from exc
            if status is not None and status >= 500:
                raise QdrantUnavailableError(f"Qdrant respondió HTTP {status}") from exc
            raise QdrantError(f"Qdrant rechazó la petición (HTTP {status})") from exc
        except ResponseHandlingException as exc:
            raise QdrantUnavailableError(f"No se pudo contactar con Qdrant: {exc}") from exc

    def require_ready(self, kind: Kind) -> str:
        state = self.states[kind]
        if state is None:
            raise CollectionNotReadyError("QdrantHandler no está inicializado")
        if state is not CollectionState.READY:
            raise CollectionNotReadyError(
                f"La colección '{self.names[kind]}' requiere reconstrucción "
                "(cambió el modelo de embeddings)"
            )
        return self.names[kind]

    async def read_metadata(self, collection: str) -> dict[str, Any]:
        info = await self.call(self.client.get_collection(collection_name=collection))
        return dict(getattr(info.config, "metadata", None) or {})

    async def write_metadata(self, collection: str, metadata: dict[str, Any]) -> None:
        # Punto único de dependencia de la API de metadatos de colección de Qdrant.
        await self.call(
            self.client.update_collection(collection_name=collection, metadata=metadata)
        )


def _encode_token(offset: str) -> str:
    return base64.urlsafe_b64encode(offset.encode()).decode().rstrip("=")


def _decode_token(token: str) -> str:
    try:
        raw = base64.urlsafe_b64decode((token + "=" * (-len(token) % 4)).encode()).decode()
        uuid.UUID(raw)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise InvalidPageTokenError("page_token inválido") from exc
    return raw


def _vector_size(info: Any) -> int | None:
    vectors = info.config.params.vectors
    return getattr(vectors, "size", None)


# ----------------------------------------------------------------------
# Capa de lectura
# ----------------------------------------------------------------------
class QdrantReader:
    """Consultas de solo lectura. Es lo único que recibe GRPCServer."""

    def __init__(self, core: _Core) -> None:
        self._core = core

    # -- búsqueda semántica ---------------------------------------------
    async def search_cves(self, vector: Sequence[float], limit: int) -> list[CVEHit]:
        points = await self._query("cves", vector, limit)
        return [CVEHit(CVE.from_payload(p.payload), float(p.score)) for p in points]

    async def search_mitre(self, vector: Sequence[float], limit: int) -> list[MitreHit]:
        points = await self._query("mitre", vector, limit)
        return [MitreHit(mitre_from_payload(p.payload), float(p.score)) for p in points]

    async def _query(self, kind: Kind, vector: Sequence[float], limit: int) -> list[Any]:
        if limit < 1:
            raise ValueError("limit debe ser al menos 1")
        name = self._core.require_ready(kind)
        response = await self._core.call(
            self._core.client.query_points(
                collection_name=name,
                query=list(vector),
                limit=limit,
                search_params=self._core.search_params,
                with_payload=True,
                with_vectors=False,
            )
        )
        return list(response.points)

    # -- consulta directa -----------------------------------------------
    async def get_cve(self, cve_id: str) -> CVE | None:
        normalized = normalize_cve_id(cve_id)
        name = self._core.require_ready("cves")
        records = await self._core.call(
            self._core.client.retrieve(
                collection_name=name,
                ids=[point_id(normalized)],
                with_payload=True,
                with_vectors=False,
            )
        )
        return CVE.from_payload(records[0].payload) if records else None

    async def list_cves(self, page_size: int, page_token: str = "") -> CVEPage:
        if page_size < 1:
            raise ValueError("page_size debe ser al menos 1")
        name = self._core.require_ready("cves")
        offset = _decode_token(page_token) if page_token else None
        records, next_offset = await self._core.call(
            self._core.client.scroll(
                collection_name=name,
                limit=page_size,
                offset=offset,
                with_payload=["source_id", "severity", "description"],
                with_vectors=False,
            )
        )
        items = [CVESummary.from_payload(r.payload) for r in records]
        return CVEPage(items, _encode_token(str(next_offset)) if next_offset is not None else "")

    async def get_technique(self, technique_id: str) -> Technique | None:
        normalized = normalize_technique_id(technique_id)
        records = await self._scroll_mitre("technique", external_id=normalized, limit=1)
        return Technique.from_payload(records[0].payload) if records else None

    async def list_tactics(self) -> list[Tactic]:
        records = await self._scroll_mitre("tactic", limit=_SCROLL_BATCH)
        tactics = [Tactic.from_payload(r.payload) for r in records]
        return sorted(tactics, key=lambda t: t.tactic_id)

    async def _scroll_mitre(
        self, object_type: str, *, external_id: str | None = None, limit: int
    ) -> list[Any]:
        name = self._core.require_ready("mitre")
        conditions = [
            models.FieldCondition(key="object_type", match=models.MatchValue(value=object_type))
        ]
        if external_id is not None:
            conditions.append(
                models.FieldCondition(key="external_id", match=models.MatchValue(value=external_id))
            )
        records, _ = await self._core.call(
            self._core.client.scroll(
                collection_name=name,
                scroll_filter=models.Filter(must=conditions),
                limit=limit,
                with_payload=True,
                with_vectors=False,
            )
        )
        return list(records)

    # -- estado ---------------------------------------------------------
    async def get_health(self) -> Health:
        """Estado para HealthCheck: Qdrant, y por colección, tamaño y última sincronización."""
        try:
            await self._core.call(self._core.client.get_collections())
        except QdrantError as exc:
            logger.warning("Qdrant no responde: %s", exc)
            return Health(qdrant_ok=False)

        collections: list[CollectionHealth] = []
        for kind in KINDS:
            name = self._core.names[kind]
            state = self._core.states[kind] or CollectionState.NEEDS_REBUILD
            try:
                info = await self._core.call(self._core.client.get_collection(collection_name=name))
                meta = dict(getattr(info.config, "metadata", None) or {})
                count = int(info.points_count or 0)
                last_ok = from_iso(meta.get("last_successful_sync_at"))
            except QdrantError:
                count, last_ok = 0, None
            collections.append(CollectionHealth(name, count, state, last_ok))
        return Health(qdrant_ok=True, collections=collections)


# ----------------------------------------------------------------------
# Capa de escritura
# ----------------------------------------------------------------------
class CollectionWriter:
    """Escritura sobre una colección. Solo para IngestionService y UpdateWorker.

    Se obtiene con `QdrantHandler.writer()` (colección activa) o con
    `QdrantHandler.begin_rebuild()` (colección nueva, aún sin alias).
    """

    def __init__(
        self,
        core: _Core,
        kind: Kind,
        collection: str,
        model: str,
        *,
        replaces: str | None = None,
        is_rebuild: bool = False,
    ) -> None:
        self._core = core
        self.kind = kind
        self.collection = collection
        self._model = model
        self._replaces = replaces
        self._is_rebuild = is_rebuild

    # -- estado de lo almacenado ----------------------------------------
    async def get_indexed_state(self) -> dict[str, IndexedRecord]:
        """Hash y fecha de modificación de cada documento almacenado, por ID de origen.

        Base de la sincronización incremental: la ingestión solo genera
        embeddings de lo nuevo o modificado.
        """
        state: dict[str, IndexedRecord] = {}
        offset: Any = None
        while True:
            records, offset = await self._core.call(
                self._core.client.scroll(
                    collection_name=self.collection,
                    limit=_SCROLL_BATCH,
                    offset=offset,
                    with_payload=["source_id", "content_hash", "last_modified_at"],
                    with_vectors=False,
                )
            )
            for r in records:
                p = r.payload or {}
                state[p["source_id"]] = IndexedRecord(
                    p.get("content_hash", ""), from_iso(p.get("last_modified_at"))
                )
            if offset is None:
                return state

    async def get_indexed_records(self, source_ids: Sequence[str]) -> dict[str, IndexedRecord]:
        """Hash y fecha de modificación de los documentos indicados (los que existan).

        Consulta solo esos documentos, sin recorrer toda la colección: es lo que
        usa la sincronización página a página con un uso de memoria constante.
        """
        wanted = {point_id(s): s for s in source_ids}
        ids = list(wanted)
        found: dict[str, IndexedRecord] = {}
        for start in range(0, len(ids), _SCROLL_BATCH):
            records = await self._core.call(
                self._core.client.retrieve(
                    collection_name=self.collection,
                    ids=ids[start : start + _SCROLL_BATCH],
                    with_payload=["source_id", "content_hash", "last_modified_at"],
                    with_vectors=False,
                )
            )
            for r in records:
                p = r.payload or {}
                found[wanted[str(r.id)]] = IndexedRecord(
                    p.get("content_hash", ""), from_iso(p.get("last_modified_at"))
                )
        return found

    # -- escritura ------------------------------------------------------
    async def upsert_cves(self, items: Sequence[IndexedCVE]) -> int:
        self._expect("cves")
        return await self._upsert(
            [(i.cve.cve_id, i.cve.to_payload(), i.content_hash, i.vector) for i in items]
        )

    async def upsert_mitre(self, items: Sequence[IndexedMitre]) -> int:
        self._expect("mitre")
        return await self._upsert(
            [(i.stix_id, i.item.to_payload(), i.content_hash, i.vector) for i in items]
        )

    async def delete(self, source_ids: Sequence[str]) -> int:
        """Elimina documentos por ID de origen (obsoletos, revocados, rechazados)."""
        ids = [point_id(s) for s in source_ids]
        for start in range(0, len(ids), _DELETE_BATCH):
            await self._core.call(
                self._core.client.delete(
                    collection_name=self.collection,
                    points_selector=models.PointIdsList(points=ids[start : start + _DELETE_BATCH]),
                    wait=True,
                )
            )
        return len(ids)

    async def _upsert(
        self, entries: list[tuple[str, dict[str, Any], str, Sequence[float] | None]]
    ) -> int:
        """Escribe por lotes: nunca hay más de un lote de vectores en memoria."""
        now = to_iso(datetime.now(UTC))
        for start in range(0, len(entries), _UPSERT_BATCH):
            batch = entries[start : start + _UPSERT_BATCH]

            # Actualización solo de payload (vector=None): se conserva el vector almacenado.
            keep_ids = [point_id(sid) for sid, _, _, vector in batch if vector is None]
            stored: dict[str, Any] = {}
            if keep_ids:
                existing = await self._core.call(
                    self._core.client.retrieve(
                        collection_name=self.collection,
                        ids=keep_ids,
                        with_payload=False,
                        with_vectors=True,
                    )
                )
                stored = {str(r.id): r.vector for r in existing}
                missing = [pid for pid in keep_ids if pid not in stored]
                if missing:
                    raise QdrantError(
                        f"No se puede conservar el vector de {len(missing)} documento(s) "
                        "que no existen en la colección"
                    )

            points: list[models.PointStruct] = []
            for source_id, payload, chash, vector in batch:
                pid = point_id(source_id)
                points.append(
                    models.PointStruct(
                        id=pid,
                        vector=list(vector) if vector is not None else stored[pid],
                        payload={
                            **payload,
                            "source_id": source_id,
                            "content_hash": chash,
                            "embedding_model": self._model,
                            "indexed_at": now,
                        },
                    )
                )
            await self._core.call(
                self._core.client.upsert(collection_name=self.collection, points=points, wait=True)
            )
        return len(entries)

    def _expect(self, kind: Kind) -> None:
        if self.kind != kind:
            raise ValueError(f"Este escritor es de la colección '{self.kind}', no de '{kind}'")

    # -- estado de sincronización (README 7.5 y 7.6) --------------------
    async def record_sync(
        self,
        *,
        ok: bool,
        stats: dict[str, Any] | None = None,
        error: str = "",
        at: datetime | None = None,
    ) -> None:
        """Registra fecha y resultado de una sincronización, en la propia colección."""
        when = to_iso(at or datetime.now(UTC))
        meta: dict[str, Any] = {
            "last_sync_at": when,
            "last_sync_ok": ok,
            "last_sync_stats": stats or {},
            "last_sync_error": error[:500],
        }
        if ok:
            meta["last_successful_sync_at"] = when
        await self._core.write_metadata(self.collection, meta)

    async def get_sync_state(self) -> SyncState:
        meta = await self._core.read_metadata(self.collection)
        return SyncState(
            last_sync_at=from_iso(meta.get("last_sync_at")),
            last_sync_ok=meta.get("last_sync_ok"),
            last_successful_sync_at=from_iso(meta.get("last_successful_sync_at")),
            stats=dict(meta.get("last_sync_stats") or {}),
            error=meta.get("last_sync_error") or "",
        )

    # -- reconstrucción -------------------------------------------------
    async def commit(self) -> None:
        """Activa esta colección: mueve el alias de forma atómica y elimina la anterior."""
        if not self._is_rebuild:
            raise QdrantError("commit() solo aplica a un escritor de reconstrucción")
        alias = self._core.names[self.kind]
        operations: list[Any] = []
        if self._replaces:
            operations.append(
                models.DeleteAliasOperation(delete_alias=models.DeleteAlias(alias_name=alias))
            )
        operations.append(
            models.CreateAliasOperation(
                create_alias=models.CreateAlias(collection_name=self.collection, alias_name=alias)
            )
        )
        await self._core.call(
            self._core.client.update_collection_aliases(change_aliases_operations=operations)
        )
        self._core.states[self.kind] = CollectionState.READY
        self._core.model = self._model
        if self._replaces:
            await self._core.call(self._core.client.delete_collection(collection_name=self._replaces))
        logger.info("Reconstrucción de '%s' completada: %s", alias, self.collection)
        self._is_rebuild = False

    async def abort(self) -> None:
        """Descarta una reconstrucción en curso."""
        if not self._is_rebuild:
            raise QdrantError("abort() solo aplica a un escritor de reconstrucción")
        await self._core.call(self._core.client.delete_collection(collection_name=self.collection))
        self._is_rebuild = False


# ----------------------------------------------------------------------
# Ciclo de vida
# ----------------------------------------------------------------------
class QdrantHandler:
    """Punto de entrada: conexión, colecciones y acceso a las capas de lectura y escritura."""

    def __init__(
        self,
        settings: Settings,
        client: AsyncQdrantClient | None = None,
        collection_config: dict[str, Any] | None = None,
    ) -> None:
        """`collection_config` sustituye al perfil por defecto (argumentos de
        `create_collection`, incluido `vectors_config`). Si es None, se usa
        `build_collection_config`."""
        self._settings = settings
        self._collection_config = collection_config
        self._owns_client = client is None
        if client is None:
            # La clave solo existe con Qdrant gestionado (QDRANT_API_KEY).
            api_key = getattr(settings, "qdrant_api_key", None)
            client = AsyncQdrantClient(
                url=settings.qdrant_url,
                api_key=api_key.get_secret_value() if api_key else None,
            )
        self._client = client
        self._core = _Core(settings, self._client)
        self.reader = QdrantReader(self._core)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.close()

    # -- arranque -------------------------------------------------------
    async def initialize(
        self, dimension: int, embedding_model: str
    ) -> dict[Kind, CollectionState]:
        """Espera a Qdrant, crea lo que falte y comprueba la compatibilidad.

        Devuelve el estado de cada colección. Con NEEDS_REBUILD las consultas
        fallan con CollectionNotReadyError hasta completar `begin_rebuild()`.
        """
        await self._wait_until_ready()
        aliases = await self._alias_map()
        self._core.model = embedding_model

        for kind in KINDS:
            alias = self._core.names[kind]
            real = aliases.get(alias)
            if real is None:
                if await self._core.call(self._client.collection_exists(collection_name=alias)):
                    raise CollectionConflictError(
                        f"Existe una colección real llamada '{alias}'; este servicio necesita "
                        "ese nombre para un alias. Elimínala o renómbrala."
                    )
                real = await self._create_collection(kind, dimension, embedding_model)
                await self._core.call(
                    self._client.update_collection_aliases(
                        change_aliases_operations=[
                            models.CreateAliasOperation(
                                create_alias=models.CreateAlias(
                                    collection_name=real, alias_name=alias
                                )
                            )
                        ]
                    )
                )
                self._core.states[kind] = CollectionState.READY
                logger.info("Colección '%s' creada (%s, dimensión %d)", alias, real, dimension)
            else:
                self._core.states[kind] = await self._check_compatible(
                    kind, real, dimension, embedding_model
                )
        return {k: s for k, s in self._core.states.items() if s is not None}

    async def _wait_until_ready(self) -> None:
        retrying = AsyncRetrying(
            stop=stop_after_attempt(_CONNECT_ATTEMPTS),
            wait=_CONNECT_WAIT,
            retry=retry_if_exception_type(QdrantError),
            reraise=True,
        )
        try:
            async for attempt in retrying:
                with attempt:
                    await self._core.call(self._client.get_collections())
        except QdrantError as exc:
            raise QdrantUnavailableError(
                f"Qdrant no está disponible tras {_CONNECT_ATTEMPTS} intentos: {exc}"
            ) from exc

    async def _alias_map(self) -> dict[str, str]:
        response = await self._core.call(self._client.get_aliases())
        return {a.alias_name: a.collection_name for a in response.aliases}

    async def _create_collection(self, kind: Kind, dimension: int, model: str) -> str:
        # Fecha para legibilidad; sufijo aleatorio para que dos creaciones en el
        # mismo segundo nunca colisionen.
        suffix = f"{datetime.now(UTC):%Y%m%d%H%M%S}_{uuid.uuid4().hex[:6]}"
        real = f"{self._core.names[kind]}__{suffix}"
        config = self._collection_config or build_collection_config(dimension, self._settings)
        if config["vectors_config"].size != dimension:
            raise ValueError(
                f"La configuración de colección define vectores de tamaño "
                f"{config['vectors_config'].size}, pero el modelo '{model}' genera {dimension}"
            )
        await self._core.call(self._client.create_collection(collection_name=real, **config))
        for field_name in _INDEXED_FIELDS[kind]:
            await self._core.call(
                self._client.create_payload_index(
                    collection_name=real,
                    field_name=field_name,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )
            )
        await self._core.write_metadata(
            real,
            {
                "schema_version": SCHEMA_VERSION,
                "kind": kind,
                "embedding_model": model,
                "dimension": dimension,
            },
        )
        return real

    async def _check_compatible(
        self, kind: Kind, real: str, dimension: int, model: str
    ) -> CollectionState:
        info = await self._core.call(self._client.get_collection(collection_name=real))
        size = _vector_size(info)
        stored_model = (await self._core.read_metadata(real)).get("embedding_model")
        if size == dimension and stored_model == model:
            return CollectionState.READY
        logger.warning(
            "La colección '%s' no es compatible (dimensión %s/%s, modelo %r/%r): "
            "requiere reconstrucción",
            self._core.names[kind], size, dimension, stored_model, model,
        )
        return CollectionState.NEEDS_REBUILD

    def collection_state(self, kind: Kind) -> CollectionState | None:
        """Estado de la colección tras `initialize()` (None si aún no se inicializó)."""
        return self._core.states[kind]

    # -- capa de escritura ----------------------------------------------
    async def writer(self, kind: Kind) -> CollectionWriter:
        """Escritor de la colección activa. Solo para IngestionService/UpdateWorker."""
        alias = self._core.require_ready(kind)
        real = (await self._alias_map()).get(alias)
        if real is None:
            raise CollectionNotReadyError(f"El alias '{alias}' no existe")
        assert self._core.model is not None
        return CollectionWriter(self._core, kind, real, self._core.model)

    async def begin_rebuild(self, kind: Kind, dimension: int, embedding_model: str) -> CollectionWriter:
        """Crea una colección nueva para sustituir a la activa.

        La activa sigue siendo la que sirve el alias hasta llamar a `commit()`.
        """
        real_new = await self._create_collection(kind, dimension, embedding_model)
        current = (await self._alias_map()).get(self._core.names[kind])
        return CollectionWriter(
            self._core, kind, real_new, embedding_model, replaces=current, is_rebuild=True
        )
