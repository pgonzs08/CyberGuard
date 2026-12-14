"""Pruebas de MitreSyncService: TAXII y embeddings simulados sobre un QdrantHandler real
(con el cliente Qdrant simulado, o un Qdrant real si se define QDRANT_TEST_URL)."""

import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from tenacity import wait_none

from app.domain import CollectionState
from app.services import qdrant_handler as handler_mod
from app.services.embedding_service import EmbeddingUnavailableError
from app.services.mitre_sync import _OVERLAP, MitreSyncService
from app.services.qdrant_handler import QdrantHandler
from app.services.taxii_client import TAXIICollection, TAXIIError
from app.tests.test_stix_attack import coa, rel, tactic, technique

REAL_URL = os.getenv("QDRANT_TEST_URL")
DIM, MODEL = 3, "nvidia/test-model"
NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
ENT = TAXIICollection("ent-id", "Enterprise ATT&CK")
MOB = TAXIICollection("mob-id", "Mobile ATT&CK")


@pytest.fixture(autouse=True)
def fast_connect(monkeypatch):
    monkeypatch.setattr(handler_mod, "_CONNECT_WAIT", wait_none())


def run(coro):
    return asyncio.run(coro)


# ----------------------------------------------------------------------
# Dobles
# ----------------------------------------------------------------------
class FakeTAXII:
    """Servidor TAXII simulado: devuelve objetos por colección, en páginas de 2."""

    def __init__(self, objects=None, collections=(ENT,)):
        self.objects = {c.id: list(objects or []) for c in collections}
        self.collections = list(collections)
        self.changed = True
        self.fail_after_pages: int | None = None
        self.resolved: list = []
        self.change_checks: list = []
        self.downloads = 0

    async def resolve_collections(self, names):
        self.resolved.append(list(names))
        return self.collections

    async def has_changes(self, collection_id, added_after, types=()):
        self.change_checks.append((collection_id, added_after))
        return self.changed

    async def iter_objects(self, collection_id, types=(), added_after=None):
        self.downloads += 1
        objs = self.objects[collection_id]
        for i in range(0, len(objs), 2):
            if self.fail_after_pages is not None and i // 2 >= self.fail_after_pages:
                raise RuntimeError("TAXII caído")
            yield objs[i : i + 2]


class FakeEmbeddings:
    def __init__(self):
        self.texts: list[str] = []
        self.fail = False

    async def embed_documents(self, texts):
        if self.fail:
            raise EmbeddingUnavailableError("NIM caído")
        self.texts += list(texts)
        return [[float(len(t) % 5 + 1), 1.0, 0.5] for t in texts]

    async def get_dimension(self):
        return DIM


def stix_set():
    """Una táctica, una técnica con subtécnica y una mitigación."""
    return [
        tactic(1, "initial-access"),
        technique(1, ext="T1059", name="Command Interpreter"),
        technique(2, ext="T1059.001", name="PowerShell", sub=True),
        coa(1),
        rel("attack-pattern--2", "attack-pattern--1", "subtechnique-of"),
        rel("course-of-action--1", "attack-pattern--1", "mitigates", "Mantén el software al día."),
    ]


async def setup(objects=None, collections=(ENT,), taxii=None, embeddings=None):
    prefix = f"t{uuid.uuid4().hex[:8]}"
    settings = SimpleNamespace(
        qdrant_url=REAL_URL or "http://unused",
        qdrant_cve_collection=f"{prefix}_cves",
        qdrant_mitre_collection=f"{prefix}_mitre",
        qdrant_low_memory=True, qdrant_hnsw_on_disk=False, qdrant_search_oversampling=3.0,
        mitre_collection_names=[c.title for c in collections],
        nvidia_embedding_model=MODEL,
    )
    from qdrant_client import AsyncQdrantClient

    # Sin QDRANT_TEST_URL se usa el modo local en memoria de qdrant-client: no hace
    # falta un servidor Qdrant (con url=None el cliente intentaría localhost:6333).
    client = AsyncQdrantClient(url=REAL_URL) if REAL_URL else AsyncQdrantClient(location=":memory:")

    handler = QdrantHandler(settings, client=client)
    await handler.initialize(DIM, MODEL)
    taxii = taxii or FakeTAXII(objects or stix_set(), collections)
    embeddings = embeddings or FakeEmbeddings()
    clock = {"now": NOW}
    service = MitreSyncService(settings, taxii, embeddings, handler, clock=lambda: clock["now"])
    return SimpleNamespace(service=service, handler=handler, taxii=taxii, embeddings=embeddings,
                           clock=clock, settings=settings, client=client, prefix=prefix)


async def cleanup(env):
    if REAL_URL:
        for c in (await env.client.get_collections()).collections:
            if c.name.startswith(env.prefix):
                await env.client.delete_collection(collection_name=c.name)
        await env.client.close()


# ----------------------------------------------------------------------
# Primera sincronización
# ----------------------------------------------------------------------
def test_la_primera_sincronizacion_descarga_todo_y_lo_indexa():
    async def scenario():
        env = await setup()
        try:
            stats = await env.service.sync()

            assert stats.mode == "full" and stats.tactics == 1 and stats.techniques == 2
            assert stats.new == 3 and stats.embedded == 3 and stats.collections == ["Enterprise ATT&CK"]
            assert stats.fetched_objects == 6
            assert env.taxii.resolved == [["Enterprise ATT&CK"]]
            assert env.taxii.change_checks == []  # sin sincronización previa no se pregunta

            sub = await env.handler.reader.get_technique("T1059.001")
            assert sub.parent_technique_id == "T1059" and sub.is_subtechnique
            parent = await env.handler.reader.get_technique("T1059")
            assert [m.mitigation_id for m in parent.mitigations] == ["M1051"]
            assert parent.tactic_ids == ("TA0001",)
            assert [t.tactic_id for t in await env.handler.reader.list_tactics()] == ["TA0001"]
        finally:
            await cleanup(env)

    run(scenario())


def test_registra_el_resultado_y_la_marca_de_agua():
    async def scenario():
        env = await setup()
        try:
            await env.service.sync()
            state = await (await env.handler.writer("mitre")).get_sync_state()
            assert state.last_sync_ok is True and state.last_successful_sync_at == NOW
            assert state.stats["mode"] == "full" and state.stats["new"] == 3
            assert await env.service.last_success_at() == NOW
        finally:
            await cleanup(env)

    run(scenario())


def test_une_varias_colecciones():
    async def scenario():
        taxii = FakeTAXII(collections=(ENT, MOB))
        taxii.objects[ENT.id] = [tactic(1), technique(1, ext="T1190")]
        taxii.objects[MOB.id] = [tactic(5, "persistence", domains=("mobile-attack",)),
                                 technique(5, ext="T1401", phases=(("mitre-mobile-attack", "persistence"),))]
        env = await setup(taxii=taxii, collections=(ENT, MOB))
        try:
            stats = await env.service.sync()
            assert stats.techniques == 2 and stats.tactics == 2
            assert (await env.handler.reader.get_technique("T1401")).tactic_ids == ("TA0005",)
            assert (await env.handler.reader.get_technique("T1190")) is not None
        finally:
            await cleanup(env)

    run(scenario())


# ----------------------------------------------------------------------
# Detección de cambios
# ----------------------------------------------------------------------
def test_sin_cambios_en_el_servidor_no_se_descarga_nada():
    async def scenario():
        env = await setup()
        try:
            await env.service.sync()
            downloads, embedded = env.taxii.downloads, len(env.embeddings.texts)

            env.taxii.changed = False
            env.clock["now"] = NOW + timedelta(days=1)
            stats = await env.service.sync()

            assert stats.mode == "unchanged"
            assert env.taxii.downloads == downloads and len(env.embeddings.texts) == embedded
            assert env.taxii.change_checks == [("ent-id", NOW - _OVERLAP)]  # added_after con margen
            assert await env.service.last_success_at() == NOW + timedelta(days=1)  # la marca avanza
        finally:
            await cleanup(env)

    run(scenario())


def test_con_cambios_se_refresca_sin_regenerar_embeddings_de_lo_que_no_cambio_de_texto():
    async def scenario():
        env = await setup()
        try:
            await env.service.sync()
            embedded = len(env.embeddings.texts)

            # El servidor añade una mitigación nueva: ninguna técnica cambia de texto.
            env.taxii.objects[ENT.id] += [
                coa(2, name="Network Segmentation"),
                rel("course-of-action--2", "attack-pattern--1", "mitigates", "Segmenta la red."),
            ]
            env.clock["now"] = NOW + timedelta(days=1)
            stats = await env.service.sync()

            assert stats.mode == "incremental" and stats.new == 0 and stats.modified == 0
            assert stats.refreshed == 3 and stats.embedded == 0
            assert len(env.embeddings.texts) == embedded  # no se llamó a NIM
            parent = await env.handler.reader.get_technique("T1059")
            assert [m.mitigation_id for m in parent.mitigations] == ["M1051", "M1052"]
        finally:
            await cleanup(env)

    run(scenario())


def test_si_cambia_el_texto_de_una_tecnica_se_regenera_su_embedding():
    async def scenario():
        env = await setup()
        try:
            await env.service.sync()
            objs = env.taxii.objects[ENT.id]
            objs[2] = technique(2, ext="T1059.001", name="PowerShell", sub=True,
                                description="Descripción corregida por MITRE")
            stats = await env.service.sync()

            assert stats.modified == 1 and stats.embedded == 1 and stats.refreshed == 2
            sub = await env.handler.reader.get_technique("T1059.001")
            assert sub.description == "Descripción corregida por MITRE"
        finally:
            await cleanup(env)

    run(scenario())


# ----------------------------------------------------------------------
# Eliminaciones
# ----------------------------------------------------------------------
def test_se_eliminan_los_revocados_y_los_que_ya_no_estan_en_el_servidor():
    async def scenario():
        env = await setup()
        try:
            await env.service.sync()
            objs = env.taxii.objects[ENT.id]
            objs[1] = technique(1, ext="T1059", name="Command Interpreter", revoked=True)  # revocada
            objs[:] = [o for o in objs if o["id"] != "attack-pattern--2"]  # la subtécnica desaparece
            stats = await env.service.sync()

            assert stats.deleted == 2
            assert await env.handler.reader.get_technique("T1059") is None
            assert await env.handler.reader.get_technique("T1059.001") is None
            assert [t.tactic_id for t in await env.handler.reader.list_tactics()] == ["TA0001"]
        finally:
            await cleanup(env)

    run(scenario())


def test_un_servidor_que_devuelve_un_conjunto_vacio_no_borra_la_coleccion():
    async def scenario():
        env = await setup()
        try:
            await env.service.sync()
            env.taxii.objects[ENT.id] = []  # p. ej. un fallo del servidor que responde 200 vacío

            with pytest.raises(TAXIIError, match="no se modifica"):
                await env.service.sync()
            assert await env.handler.reader.get_technique("T1059") is not None  # intacta
            state = await (await env.handler.writer("mitre")).get_sync_state()
            assert state.last_sync_ok is False and state.last_successful_sync_at == NOW
        finally:
            await cleanup(env)

    run(scenario())


# ----------------------------------------------------------------------
# Fallos
# ----------------------------------------------------------------------
def test_un_fallo_a_mitad_de_la_descarga_no_escribe_nada():
    async def scenario():
        env = await setup()
        try:
            env.taxii.fail_after_pages = 1
            with pytest.raises(RuntimeError):
                await env.service.sync()

            assert await env.handler.reader.get_technique("T1059") is None  # nada a medias
            assert await env.service.last_success_at() is None
            state = await (await env.handler.writer("mitre")).get_sync_state()
            assert state.last_sync_ok is False and "TAXII caído" in state.error

            env.taxii.fail_after_pages = None  # el servidor se recupera
            stats = await env.service.sync()
            assert stats.mode == "full" and stats.new == 3
        finally:
            await cleanup(env)

    run(scenario())


def test_un_fallo_de_nim_se_registra_y_no_mueve_la_marca_de_agua():
    async def scenario():
        env = await setup()
        try:
            await env.service.sync()
            env.taxii.objects[ENT.id][1] = technique(1, ext="T1059", description="Texto nuevo")
            env.embeddings.fail = True
            env.clock["now"] = NOW + timedelta(days=1)

            with pytest.raises(EmbeddingUnavailableError):
                await env.service.sync()
            assert await env.service.last_success_at() == NOW  # intacta
        finally:
            await cleanup(env)

    run(scenario())


# ----------------------------------------------------------------------
# Reconstrucción por cambio de modelo
# ----------------------------------------------------------------------
def test_si_cambia_el_modelo_reconstruye_la_coleccion_y_la_activa():
    async def scenario():
        env = await setup()
        try:
            await env.service.sync()
            old_real = (await env.handler.writer("mitre")).collection

            env.settings.nvidia_embedding_model = "otro/modelo"
            states = await env.handler.initialize(DIM, "otro/modelo")
            assert states["mitre"] is CollectionState.NEEDS_REBUILD
            assert await env.service.last_success_at() is None

            env.taxii.changed = False  # aunque el servidor no cambie, hay que reconstruir
            stats = await env.service.sync()

            assert stats.mode == "rebuild" and stats.new == 3
            assert env.handler.collection_state("mitre") is CollectionState.READY
            assert (await env.handler.reader.get_technique("T1059")) is not None
            assert (await env.handler.writer("mitre")).collection != old_real
        finally:
            await cleanup(env)

    run(scenario())
