"""Pruebas de UpdateWorker y Runtime. Usan intervalos de milisegundos y esperan
eventos en lugar de dormir, para no depender del tiempo real."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from app.runtime import Runtime
from app.services.update_worker import UpdateWorker

from app import runtime as runtime_mod
from app.services import update_worker as mod

TIMEOUT = 3.0


@pytest.fixture(autouse=True)
def no_startup_delay(monkeypatch):
    monkeypatch.setattr(mod, "_STARTUP_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(runtime_mod, "_BOOTSTRAP_DELAY_START", 0.0)
    monkeypatch.setattr(runtime_mod, "_BOOTSTRAP_DELAY_MAX", 0.0)


def make_settings(interval=0.05, retry=0.01, enabled=True):
    return SimpleNamespace(
        sync_enabled=enabled,
        sync_interval_seconds=interval,
        sync_retry_minutes=retry / 60,  # `retry` en segundos
        nvidia_embedding_model="nvidia/test-model",
    )


class Task:
    """Fuente de sincronización simulada."""

    def __init__(self, name="cves", last_success=None, failures=0, runs_wanted=1):
        self.name = name
        self._last = last_success
        self.failures = failures
        self.runs = 0
        self.reached = asyncio.Event()
        self.runs_wanted = runs_wanted

    async def run(self):
        self.runs += 1
        if self.runs <= self.failures:
            raise RuntimeError("fallo simulado")
        if self.runs >= self.failures + self.runs_wanted:
            self.reached.set()

    async def last_success_at(self):
        return self._last


async def wait_for(event):
    await asyncio.wait_for(event.wait(), TIMEOUT)


def run(coro):
    return asyncio.run(coro)


# ----------------------------------------------------------------------
# UpdateWorker
# ----------------------------------------------------------------------
def test_sincroniza_enseguida_si_nunca_se_sincronizo_y_luego_periodicamente():
    async def scenario():
        task = Task(runs_wanted=3)
        worker = UpdateWorker(make_settings(), [task])
        worker.start()
        await wait_for(task.reached)
        await worker.stop()
        assert task.runs >= 3

    run(scenario())


def test_con_una_sincronizacion_reciente_espera_lo_que_falte_hasta_el_intervalo():
    async def scenario():
        recent = Task(last_success=datetime.now(UTC) - timedelta(seconds=1))
        stale = Task(name="vieja", last_success=datetime.now(UTC) - timedelta(hours=2))
        worker = UpdateWorker(make_settings(interval=3600), [recent, stale])
        worker.start()
        await wait_for(stale.reached)  # toca ya: pasaron 2 h de 1 h
        await asyncio.sleep(0.05)
        await worker.stop()
        assert recent.runs == 0  # faltan ~59 min: no sincroniza
        assert stale.runs == 1

    run(scenario())


def test_tras_un_fallo_reintenta_y_se_recupera():
    async def scenario():
        task = Task(failures=2)
        worker = UpdateWorker(make_settings(interval=10, retry=0.01), [task])
        worker.start()
        await wait_for(task.reached)  # tercer intento = primer éxito
        await worker.stop()
        assert task.runs == 3

    run(scenario())


def test_el_fallo_de_una_fuente_no_afecta_a_las_demas():
    async def scenario():
        broken = Task(name="rota", failures=10_000)
        healthy = Task(name="sana", runs_wanted=2)
        worker = UpdateWorker(make_settings(interval=0.02, retry=0.01), [broken, healthy])
        worker.start()
        await wait_for(healthy.reached)
        await worker.stop()
        assert healthy.runs >= 2 and broken.runs >= 1

    run(scenario())


def test_stop_cancela_una_sincronizacion_en_curso():
    async def scenario():
        started, cancelled = asyncio.Event(), asyncio.Event()

        class Slow(Task):
            async def run(self):
                started.set()
                try:
                    await asyncio.sleep(60)
                except asyncio.CancelledError:
                    cancelled.set()
                    raise

        worker = UpdateWorker(make_settings(), [Slow()])
        worker.start()
        await wait_for(started)
        await asyncio.wait_for(worker.stop(), TIMEOUT)
        assert cancelled.is_set()

    run(scenario())


def test_desactivado_no_crea_tareas():
    async def scenario():
        task = Task()
        worker = UpdateWorker(make_settings(enabled=False), [task])
        worker.start()
        await asyncio.sleep(0.05)
        await worker.stop()
        assert task.runs == 0

    run(scenario())


# ----------------------------------------------------------------------
# Runtime
# ----------------------------------------------------------------------
class FakeEmbeddings:
    def __init__(self, fail_times=0):
        self.fail_times, self.calls, self.closed = fail_times, 0, False

    async def get_dimension(self):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError("NIM aún no responde")
        return 3

    async def aclose(self):
        self.closed = True


class FakeHandler:
    def __init__(self):
        self.initialized_with, self.closed = None, False

    async def initialize(self, dimension, model):
        self.initialized_with = (dimension, model)

    async def aclose(self):
        self.closed = True


class FakeGrpc:
    def __init__(self):
        self.events = []

    async def start(self):
        self.events.append("start")

    async def stop(self):
        self.events.append("stop")


class FakeNVD:
    closed = False

    async def aclose(self):
        self.closed = True


def make_runtime(embeddings):
    handler, nvd, taxii = FakeHandler(), FakeNVD(), FakeNVD()
    runtime = Runtime(
        make_settings(enabled=False), embeddings=embeddings, handler=handler, nvd=nvd,
        taxii=taxii, grpc_server=FakeGrpc(),
    )
    return runtime, handler, nvd, taxii


def test_el_arranque_reintenta_hasta_que_las_dependencias_responden():
    async def scenario():
        embeddings = FakeEmbeddings(fail_times=2)
        runtime, handler, _, _ = make_runtime(embeddings)

        await runtime.start()  # no bloquea
        assert not runtime.ready
        await asyncio.wait_for(runtime._bootstrap_task, TIMEOUT)

        assert runtime.ready and embeddings.calls == 3
        assert handler.initialized_with == (3, "nvidia/test-model")
        await runtime.stop()

    run(scenario())


def test_el_worker_ejecuta_las_dos_fuentes_en_tareas_independientes():
    async def scenario():
        runtime, _, _, _ = make_runtime(FakeEmbeddings())
        assert [t.name for t in runtime.worker._tasks] == ["cves", "mitre"]

    run(scenario())


def test_el_servidor_grpc_arranca_antes_que_la_inicializacion_y_se_detiene_primero():
    async def scenario():
        runtime, handler, _, _ = make_runtime(FakeEmbeddings(fail_times=1))

        await runtime.start()
        # Ya escucha aunque las dependencias aún no estén listas.
        assert runtime.grpc.events == ["start"] and not runtime.ready

        await asyncio.wait_for(runtime._bootstrap_task, TIMEOUT)
        await runtime.stop()
        assert runtime.grpc.events == ["start", "stop"] and handler.closed

    run(scenario())


def test_stop_cierra_los_clientes_incluso_si_el_arranque_no_termino():
    async def scenario():
        embeddings = FakeEmbeddings(fail_times=10_000)
        runtime, handler, nvd, taxii = make_runtime(embeddings)
        await runtime.start()
        await asyncio.sleep(0.02)
        await runtime.stop()

        assert not runtime.ready
        assert embeddings.closed and handler.closed and nvd.closed and taxii.closed

    run(scenario())
