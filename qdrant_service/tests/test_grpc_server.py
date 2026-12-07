"""Pruebas del cliente gRPC del backend hacia qdrant_service.

Sustituyen al servidor por un stub simulado: no necesitan red ni los stubs
generados. Ajusta la ruta del import si el módulo vive en otro sitio del backend.
"""

import asyncio
import os
from datetime import datetime
from types import SimpleNamespace

import grpc
import pytest

from app.services import qdrant_service as mod
from app.services.qdrant_service import (
    QdrantService,
    QdrantServiceError,
    QdrantServiceInvalidRequest,
    QdrantServiceUnavailable,
)


# ----------------------------------------------------------------------
# Dobles de los mensajes Protobuf y del stub
# ----------------------------------------------------------------------
class Msg(SimpleNamespace):
    """Mensaje Protobuf simulado: campos libres, HasField y WhichOneof."""

    def HasField(self, name):
        return getattr(self, name, None) is not None

    def WhichOneof(self, group):
        return getattr(self, "_which", None)


class Ts:
    def __init__(self, value: datetime):
        self._value = value

    def ToDatetime(self):  # como Protobuf: datetime ingenuo, en UTC
        return self._value


class Enum:
    def __init__(self, names):
        self._names = names

    def Name(self, value):
        return self._names[value]


PB2 = SimpleNamespace(
    **{name: Msg for name in (
        "SearchCVEsRequest", "SearchMITRERequest", "GetCVERequest", "ListCVEsRequest",
        "GetTechniqueRequest", "ListTacticsRequest", "HealthCheckRequest",
    )},
    Severity=Enum({0: "SEVERITY_UNSPECIFIED", 1: "SEVERITY_NONE", 2: "SEVERITY_LOW",
                   3: "SEVERITY_MEDIUM", 4: "SEVERITY_HIGH", 5: "SEVERITY_CRITICAL"}),
    ServingStatus=Enum({0: "SERVING_STATUS_UNSPECIFIED", 1: "SERVING_STATUS_SERVING",
                        2: "SERVING_STATUS_DEGRADED", 3: "SERVING_STATUS_NOT_SERVING"}),
)


class FakeRpcError(grpc.RpcError):
    def __init__(self, code, details="detalle"):
        super().__init__(details)
        self._code, self._details = code, details

    def code(self):
        return self._code

    def details(self):
        return self._details


class FakeStub:
    """Registra las llamadas y devuelve (o lanza) lo que se haya preparado."""

    def __init__(self, **responses):
        self.responses = responses
        self.calls: list[tuple[str, Msg, float]] = []

    def __getattr__(self, rpc):
        if rpc.startswith("_") or rpc in ("responses", "calls"):
            raise AttributeError(rpc)

        def method(request, timeout=None):
            self.calls.append((rpc, request, timeout))
            result = self.responses[rpc]
            if isinstance(result, Exception):
                raise result
            return result

        return method


def make_service(**responses):
    stub = FakeStub(**responses)
    return QdrantService(stub=stub, pb2=PB2, timeout=7.0), stub


def cve_msg(n=1, score=9.8, severity=5, published=datetime(2026, 1, 10, 10, 15, 9)):
    return Msg(
        cve_id=f"CVE-2026-{n:04d}", description=f"Vulnerabilidad {n}", severity=severity,
        cvss_score=score, cvss_version="3.1", cwe_ids=["CWE-502"],
        references=[Msg(url="https://example.com/a", source="vendor")],
        published_at=Ts(published) if published else None, last_modified_at=None,
    )


def technique_msg():
    return Msg(
        technique_id="T1190", name="Exploit Public-Facing Application", description="Texto",
        tactic_ids=["TA0001"], platforms=["Linux"], is_subtechnique=False, parent_technique_id="",
        mitigations=[Msg(mitigation_id="M1051", name="Update Software", description="Parchea")],
        url="https://attack.mitre.org/techniques/T1190",
    )


def run(coro):
    return asyncio.run(coro)


# ----------------------------------------------------------------------
# Búsqueda de CVEs
# ----------------------------------------------------------------------
def test_search_convierte_los_resultados_y_envia_la_peticion_correcta():
    service, stub = make_service(
        SearchCVEs=Msg(results=[Msg(cve=cve_msg(1), score=0.91), Msg(cve=cve_msg(2, score=None), score=0.5)])
    )
    results = service.search("  log4j rce  ", limit=2)

    rpc, request, timeout = stub.calls[0]
    assert (rpc, request.query, request.limit, timeout) == ("SearchCVEs", "log4j rce", 2, 7.0)

    first = results[0]
    assert first["cve_id"] == "CVE-2026-0001" and first["score"] == 0.91
    assert first["severity"] == "CRITICAL"  # sin el prefijo del enum
    assert first["cvss_score"] == 9.8 and first["cvss_version"] == "3.1"
    assert first["cwe_ids"] == ["CWE-502"]
    assert first["references"] == [{"url": "https://example.com/a", "source": "vendor"}]
    assert first["published_at"] == "2026-01-10T10:15:09+00:00"  # ISO 8601 en UTC
    assert first["last_modified_at"] is None  # fecha ausente
    assert results[1]["cvss_score"] is None  # puntuación ausente


def test_una_puntuacion_cero_no_se_confunde_con_ausente():
    service, _ = make_service(SearchCVEs=Msg(results=[Msg(cve=cve_msg(1, score=0.0), score=1.0)]))
    assert service.search("x")[0]["cvss_score"] == 0.0


@pytest.mark.parametrize("query, limit", [("", 3), ("   ", 3), (None, 3), ("algo", 0), ("algo", -1)])
def test_search_con_parametros_invalidos_no_llama_al_servicio(query, limit):
    service, stub = make_service()
    assert service.search(query, limit) == []
    assert stub.calls == []


@pytest.mark.parametrize("code", [grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED,
                                  grpc.StatusCode.INTERNAL])
def test_search_nunca_lanza_excepciones_y_devuelve_lista_vacia(code):
    service, _ = make_service(SearchCVEs=FakeRpcError(code))
    assert service.search("algo") == []


def test_search_tampoco_propaga_errores_inesperados():
    service, _ = make_service(SearchCVEs=RuntimeError("fallo imprevisto"))
    assert service.search("algo") == []


# ----------------------------------------------------------------------
# Búsqueda MITRE
# ----------------------------------------------------------------------
def test_search_mitre_distingue_tacticas_y_tecnicas():
    tactic = Msg(tactic_id="TA0001", name="Initial Access", description="Acceso inicial")
    service, stub = make_service(
        SearchMITRE=Msg(results=[
            Msg(score=0.9, tactic=tactic, _which="tactic"),
            Msg(score=0.8, technique=technique_msg(), _which="technique"),
            Msg(score=0.1, _which=None),  # mensaje sin contenido: se ignora
        ])
    )
    results = service.search_mitre("acceso inicial", limit=5)

    assert stub.calls[0][0] == "SearchMITRE" and stub.calls[0][1].limit == 5
    assert [r["type"] for r in results] == ["tactic", "technique"]
    assert results[0]["tactic_id"] == "TA0001" and results[0]["score"] == 0.9
    technique = results[1]
    assert technique["technique_id"] == "T1190" and technique["tactic_ids"] == ["TA0001"]
    assert technique["mitigations"] == [{"mitigation_id": "M1051", "name": "Update Software", "description": "Parchea"}]


def test_search_mitre_no_lanza_excepciones():
    service, _ = make_service(SearchMITRE=FakeRpcError(grpc.StatusCode.UNAVAILABLE))
    assert service.search_mitre("algo") == []
    assert service.search_mitre("") == []


# ----------------------------------------------------------------------
# Consulta directa y listados
# ----------------------------------------------------------------------
def test_get_cve_devuelve_el_cve():
    service, stub = make_service(GetCVE=Msg(cve=cve_msg(7)))
    cve = service.get_cve("CVE-2026-0007")
    assert cve["cve_id"] == "CVE-2026-0007" and stub.calls[0][1].cve_id == "CVE-2026-0007"


def test_get_cve_inexistente_devuelve_none():
    service, _ = make_service(GetCVE=FakeRpcError(grpc.StatusCode.NOT_FOUND))
    assert service.get_cve("CVE-2026-9999") is None


def test_get_cve_con_id_invalido_lanza_invalid_request():
    service, _ = make_service(GetCVE=FakeRpcError(grpc.StatusCode.INVALID_ARGUMENT, "ID inválido"))
    with pytest.raises(QdrantServiceInvalidRequest) as info:
        service.get_cve("no-es-un-cve")
    assert isinstance(info.value, ValueError) and "ID inválido" in str(info.value)


@pytest.mark.parametrize("code", [grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED])
def test_get_cve_con_servicio_caido_lanza_unavailable(code):
    service, _ = make_service(GetCVE=FakeRpcError(code))
    with pytest.raises(QdrantServiceUnavailable):
        service.get_cve("CVE-2026-0001")


def test_otros_errores_lanzan_el_error_generico():
    service, _ = make_service(GetCVE=FakeRpcError(grpc.StatusCode.INTERNAL, "boom"))
    with pytest.raises(QdrantServiceError) as info:
        service.get_cve("CVE-2026-0001")
    assert not isinstance(info.value, QdrantServiceUnavailable) and "INTERNAL" in str(info.value)


def test_list_cves_devuelve_la_pagina_y_el_token():
    page = Msg(
        cves=[Msg(cve_id="CVE-2026-0001", severity=4, summary="Resumen 1"),
              Msg(cve_id="CVE-2026-0002", severity=0, summary="Resumen 2")],
        next_page_token="abc",
    )
    service, stub = make_service(ListCVEs=page)
    result = service.list_cves(page_size=2, page_token="tok")

    request = stub.calls[0][1]
    assert (request.page_size, request.page_token) == (2, "tok")
    assert result == {
        "items": [
            {"cve_id": "CVE-2026-0001", "severity": "HIGH", "summary": "Resumen 1"},
            {"cve_id": "CVE-2026-0002", "severity": "UNSPECIFIED", "summary": "Resumen 2"},
        ],
        "next_page_token": "abc",
    }


def test_get_technique_y_su_ausencia():
    service, stub = make_service(GetTechnique=Msg(technique=technique_msg()))
    assert service.get_technique("T1190")["name"] == "Exploit Public-Facing Application"
    assert stub.calls[0][1].technique_id == "T1190"

    service, _ = make_service(GetTechnique=FakeRpcError(grpc.StatusCode.NOT_FOUND))
    assert service.get_technique("T9999") is None


def test_list_tactics():
    service, _ = make_service(
        ListTactics=Msg(tactics=[Msg(tactic_id="TA0001", name="Initial Access", description="d")])
    )
    assert service.list_tactics() == [{"tactic_id": "TA0001", "name": "Initial Access", "description": "d"}]


# ----------------------------------------------------------------------
# Estado
# ----------------------------------------------------------------------
def health(status, collections=()):
    return Msg(status=status, collections=list(collections))


def test_check_connection_solo_es_true_si_el_servicio_esta_completo():
    assert make_service(HealthCheck=health(1))[0].check_connection() is True  # SERVING
    assert make_service(HealthCheck=health(2))[0].check_connection() is False  # DEGRADED
    assert make_service(HealthCheck=health(3))[0].check_connection() is False  # NOT_SERVING


def test_check_connection_es_false_si_no_hay_respuesta():
    assert make_service(HealthCheck=FakeRpcError(grpc.StatusCode.UNAVAILABLE))[0].check_connection() is False
    assert make_service(HealthCheck=RuntimeError("x"))[0].check_connection() is False


def test_get_health_detalla_las_colecciones():
    synced = Msg(name="cyberguard_cves", documents_count=1234,
                 last_successful_sync_at=Ts(datetime(2026, 2, 1, 8, 0)))
    never = Msg(name="cyberguard_mitre_attack", documents_count=0, last_successful_sync_at=None)
    service, _ = make_service(HealthCheck=health(2, [synced, never]))

    assert service.get_health() == {
        "status": "DEGRADED",
        "collections": [
            {"name": "cyberguard_cves", "documents_count": 1234,
             "last_successful_sync_at": "2026-02-01T08:00:00+00:00"},
            {"name": "cyberguard_mitre_attack", "documents_count": 0, "last_successful_sync_at": None},
        ],
    }


# ----------------------------------------------------------------------
# Configuración y ciclo de vida
# ----------------------------------------------------------------------
def test_la_direccion_y_el_plazo_salen_del_entorno():
    saved = {k: os.environ.pop(k, None) for k in
             ("QDRANT_SERVICE_HOST", "QDRANT_SERVICE_PORT", "QDRANT_SERVICE_TIMEOUT")}
    try:
        default = QdrantService(stub=FakeStub(), pb2=PB2)
        assert default.target == "qdrant_service:50051" and default.timeout == 15.0

        os.environ.update(QDRANT_SERVICE_HOST="otro-host", QDRANT_SERVICE_PORT="6000",
                          QDRANT_SERVICE_TIMEOUT="3.5")
        custom = QdrantService(stub=FakeStub(), pb2=PB2)
        assert custom.target == "otro-host:6000" and custom.timeout == 3.5
    finally:
        for key in saved:
            os.environ.pop(key, None)
        os.environ.update({k: v for k, v in saved.items() if v is not None})


def test_indicar_stub_sin_pb2_es_un_error():
    with pytest.raises(ValueError):
        QdrantService(stub=FakeStub())


def test_el_canal_usa_reintentos_solo_ante_unavailable():
    import json

    config = json.loads(dict(mod._CHANNEL_OPTIONS)["grpc.service_config"])
    policy = config["methodConfig"][0]["retryPolicy"]
    assert config["methodConfig"][0]["name"] == [{"service": "cyberguard.qdrant.v1.QdrantService"}]
    assert policy["retryableStatusCodes"] == ["UNAVAILABLE"] and policy["maxAttempts"] == 3


def test_las_versiones_asincronas_devuelven_lo_mismo():
    service, _ = make_service(
        SearchCVEs=Msg(results=[Msg(cve=cve_msg(1), score=0.9)]),
        GetCVE=Msg(cve=cve_msg(1)),
        HealthCheck=health(1),
    )

    async def scenario():
        assert (await service.asearch("algo"))[0]["cve_id"] == "CVE-2026-0001"
        assert (await service.aget_cve("CVE-2026-0001"))["cve_id"] == "CVE-2026-0001"
        assert await service.acheck_connection() is True

    run(scenario())


def test_get_qdrant_service_es_un_singleton_y_se_puede_cerrar(monkeypatch):
    created = []

    class FakeService:
        def __init__(self):
            self.closed = False
            created.append(self)

        def close(self):
            self.closed = True

    monkeypatch.setattr(mod, "QdrantService", FakeService)
    mod.get_qdrant_service.cache_clear()

    first = mod.get_qdrant_service()
    assert mod.get_qdrant_service() is first and len(created) == 1  # no se crea un canal por petición

    mod.close_qdrant_service()
    assert first.closed
    assert mod.get_qdrant_service() is not first  # tras cerrar, se crea uno nuevo
    mod.get_qdrant_service.cache_clear()
    mod.close_qdrant_service()  # sin instancia: no falla


# ----------------------------------------------------------------------
# Carga de los stubs generados
# ----------------------------------------------------------------------
def test_el_aviso_de_stubs_ausentes_explica_como_solucionarlo():
    hint = mod._stubs_hint(ModuleNotFoundError("No module named 'app.grpc_gen'", name="app.grpc_gen"))
    assert "docker compose up --build" in hint and "generate_stubs.sh" in hint
    assert "no reconstruye" in hint  # el caso típico: `watch` sincroniza código, pero no regenera la imagen


def test_una_importacion_absoluta_de_los_stubs_tiene_su_propio_aviso():
    hint = mod._stubs_hint(ModuleNotFoundError("No module named 'qdrant_service_pb2'", name="qdrant_service_pb2"))
    assert "importación absoluta" in hint


def test_otros_modulos_ausentes_no_se_confunden_con_los_stubs():
    assert mod._stubs_hint(ModuleNotFoundError("x", name="google.protobuf.algo")) is None
    assert mod._stubs_hint(ModuleNotFoundError("x", name=None)) is None


def test_cargar_unos_stubs_inexistentes_lanza_un_error_accionable():
    import sys

    saved = sys.modules.get("app.grpc_gen", "AUSENTE")
    sys.modules["app.grpc_gen"] = None  # fuerza que no se pueda importar, existan o no
    try:
        with pytest.raises(ImportError) as info:
            mod._load_generated_code()
        assert "docker compose up --build" in str(info.value)
        assert isinstance(info.value.__cause__, ModuleNotFoundError)  # se conserva la causa original
    finally:
        if saved == "AUSENTE":
            del sys.modules["app.grpc_gen"]
        else:
            sys.modules["app.grpc_gen"] = saved