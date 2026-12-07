"""Pruebas de TAXIIClient. No usan red: sustituyen al servidor con `httpx.MockTransport`."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from tenacity import wait_none

from app.services import taxii_client as mod
from app.services.taxii_client import (
    TAXIIClient,
    TAXIIError,
    TAXIIRequestError,
    TAXIIUnavailableError,
    format_timestamp,
)

ROOT = "https://taxii.test/api/v21"
ENT_ID = "1f5f1533-f617-4ca8-9ab4-6a02367fa019"
COLLECTIONS = {
    "collections": [
        {"id": ENT_ID, "title": "Enterprise ATT&CK", "can_read": True},
        {"id": "aaaa-mobile", "title": "Mobile ATT&CK", "can_read": True},
        {"id": "zzzz-secreta", "title": "Privada", "can_read": False},
    ]
}
SINCE = datetime(2026, 1, 15, 8, 30, 5, 123000, tzinfo=UTC)


def make_settings(**overrides):
    base = {"mitre_taxii_url": ROOT + "/", "mitre_max_retries": 2, "mitre_timeout_seconds": 5.0}
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.fixture(autouse=True)
def fast_backoff(monkeypatch):
    monkeypatch.setattr(mod, "_BACKOFF", wait_none())


def run(coro):
    return asyncio.run(coro)


def make_client(handler, **settings):
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    sleeps: list[float] = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    return TAXIIClient(make_settings(**settings), client=http, sleep=fake_sleep, clock=lambda: 0.0), sleeps


def envelope(objects, more=False, next_token=None, headers=None):
    body = {"more": more, "objects": objects}
    if next_token:
        body["next"] = next_token
    return httpx.Response(200, json=body, headers=headers)


async def collect(client, **kwargs):
    return [page async for page in client.iter_objects(ENT_ID, **kwargs)]


# ----------------------------------------------------------------------
# Formato de fechas
# ----------------------------------------------------------------------
def test_formato_de_marca_de_tiempo_taxii():
    assert format_timestamp(SINCE) == "2026-01-15T08:30:05.123Z"
    assert format_timestamp(datetime(2026, 1, 1, tzinfo=UTC)) == "2026-01-01T00:00:00.000Z"


# ----------------------------------------------------------------------
# Colecciones
# ----------------------------------------------------------------------
def test_resuelve_colecciones_por_titulo_o_identificador():
    seen = []

    def handler(request):
        seen.append(request.headers.get("accept"))
        return httpx.Response(200, json=COLLECTIONS)

    client, _ = make_client(handler)
    found = run(client.resolve_collections(
        ["enterprise att&ck", f"x-mitre-collection--{ENT_ID}", "Mobile ATT&CK"]
    ))
    assert [c.id for c in found] == [ENT_ID, "aaaa-mobile"]  # sin duplicados
    assert seen[0] == "application/taxii+json;version=2.1"


def test_una_coleccion_inexistente_se_rechaza_listando_las_disponibles():
    client, _ = make_client(lambda r: httpx.Response(200, json=COLLECTIONS))
    with pytest.raises(TAXIIRequestError, match="Enterprise ATT&CK"):
        run(client.resolve_collections(["ICS ATT&CK"]))


def test_no_ofrece_colecciones_que_no_se_pueden_leer():
    client, _ = make_client(lambda r: httpx.Response(200, json=COLLECTIONS))
    with pytest.raises(TAXIIRequestError):
        run(client.resolve_collections(["Privada"]))


# ----------------------------------------------------------------------
# Detección de cambios
# ----------------------------------------------------------------------
def test_has_changes_envia_los_filtros_y_devuelve_si_hay_objetos():
    params = []
    responses = iter([envelope([{"id": "x"}]), envelope([])])

    def handler(request):
        params.append(dict(request.url.params))
        return next(responses)

    client, _ = make_client(handler)
    assert run(client.has_changes(ENT_ID, SINCE)) is True
    assert run(client.has_changes(ENT_ID, SINCE)) is False
    assert params[0]["added_after"] == "2026-01-15T08:30:05.123Z"
    assert params[0]["limit"] == "1"
    assert params[0]["match[type]"] == "attack-pattern,x-mitre-tactic,course-of-action,relationship"


def test_has_changes_con_envoltorio_sin_objetos():
    client, _ = make_client(lambda r: httpx.Response(200, json={"more": False}))
    assert run(client.has_changes(ENT_ID, SINCE)) is False


# ----------------------------------------------------------------------
# Objetos y paginación
# ----------------------------------------------------------------------
def test_pagina_con_next_y_repite_los_filtros():
    calls = []

    def handler(request):
        calls.append(dict(request.url.params))
        if "next" not in request.url.params:
            return envelope([{"id": "a"}, {"id": "b"}], more=True, next_token="tok-2")
        assert request.url.params["next"] == "tok-2"
        return envelope([{"id": "c"}])

    client, _ = make_client(handler)
    pages = run(collect(client, added_after=SINCE))

    assert [[o["id"] for o in p] for p in pages] == [["a", "b"], ["c"]]
    assert all(c["added_after"] == "2026-01-15T08:30:05.123Z" and c["limit"] == "1000" for c in calls)
    assert "next" not in calls[0] and calls[1]["next"] == "tok-2"


def test_sin_next_continua_con_la_cabecera_date_added_last():
    calls = []

    def handler(request):
        calls.append(request.url.params.get("added_after"))
        if len(calls) == 1:
            return envelope([{"id": "a"}], more=True,
                            headers={"X-TAXII-Date-Added-Last": "2026-02-01T00:00:00.000Z"})
        return envelope([{"id": "b"}])

    client, _ = make_client(handler)
    pages = run(collect(client))
    assert len(pages) == 2
    assert calls == [None, "2026-02-01T00:00:00.000Z"]


def test_una_paginacion_que_no_avanza_se_detecta():
    def handler(request):
        return envelope([{"id": "a"}], more=True)  # more=true pero sin next ni cabecera

    client, _ = make_client(handler)
    with pytest.raises(TAXIIError, match="no avanza"):
        run(collect(client))


def test_pausa_entre_peticiones():
    def handler(request):
        if "next" not in request.url.params:
            return envelope([{"id": "a"}], more=True, next_token="t")
        return envelope([])

    client, sleeps = make_client(handler)
    run(collect(client))
    assert sleeps == [0.25]  # dos peticiones -> una espera


# ----------------------------------------------------------------------
# Reintentos
# ----------------------------------------------------------------------
@pytest.mark.parametrize("status", [429, 503])
def test_reintenta_ante_saturacion(status):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(status) if len(calls) < 3 else envelope([{"id": "a"}])

    client, _ = make_client(handler)
    assert len(run(collect(client))) == 1
    assert len(calls) == 3


def test_reintenta_ante_errores_de_red():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("sin conexión")
        return envelope([{"id": "a"}])

    client, _ = make_client(handler)
    assert len(run(collect(client))) == 1


def test_agota_reintentos_y_lanza_unavailable():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(502)

    client, _ = make_client(handler)
    with pytest.raises(TAXIIUnavailableError):
        run(collect(client))
    assert len(calls) == 3  # 1 intento + 2 reintentos


@pytest.mark.parametrize("status", [401, 404])
def test_los_4xx_no_se_reintentan(status):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(status, text="no existe")

    client, _ = make_client(handler)
    with pytest.raises(TAXIIRequestError):
        run(collect(client))
    assert len(calls) == 1
