"""Configuración centralizada de qdrant_service.

Todos los valores proceden de variables de entorno (las inyecta Docker Compose)
y se validan al arrancar: si falta algo imprescindible o hay un valor inválido,
el servicio falla de inmediato con un mensaje claro en lugar de hacerlo más
tarde, en mitad de una ingestión o de una consulta.

Uso:

    from app.config import get_settings

    settings = get_settings()
    settings.qdrant_url

Variables de entorno (el nombre es el del campo en mayúsculas):

    Obligatorias
        NVIDIA_API_KEY              Clave de NVIDIA NIM.
        NVIDIA_EMBEDDING_MODEL      Modelo de embeddings. Debe ser el mismo en la
                                    ingestión y en las consultas (README 7.2).

    Opcionales: ver los valores por defecto en la clase `Settings`.
"""

from functools import lru_cache
from typing import Literal

from pydantic import (
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigError(RuntimeError):
    """La configuración del servicio es inválida o está incompleta."""


class Settings(BaseSettings):
    """Ajustes de qdrant_service, leídos del entorno y validados."""

    model_config = SettingsConfigDict(
        case_sensitive=False,  # QDRANT_HOST -> qdrant_host
        extra="ignore",  # el entorno contiene muchas variables ajenas
        frozen=True,  # los ajustes no cambian una vez cargados
    )

    # ------------------------------------------------------------------
    # Servicio HTTP (healthcheck y documentación)
    # ------------------------------------------------------------------
    service_host: str = "0.0.0.0"
    service_port: int = Field(8080, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    uvicorn_reload: bool = False

    # ------------------------------------------------------------------
    # Servidor gRPC (interfaz de solo lectura para el backend)
    # ------------------------------------------------------------------
    grpc_host: str = "0.0.0.0"
    grpc_port: int = Field(50051, ge=1, le=65535)

    # ------------------------------------------------------------------
    # Qdrant (base de datos vectorial)
    # ------------------------------------------------------------------
    qdrant_host: str = "localhost"
    qdrant_port: int = Field(6333, ge=1, le=65535)
    # Qdrant gestionado (p. ej. Qdrant Cloud): URL completa del clúster y su clave.
    # Si QDRANT_CLOUD_URL está definida, sustituye a QDRANT_HOST y QDRANT_PORT.
    qdrant_cloud_url: str | None = None
    qdrant_api_key: SecretStr | None = None
    qdrant_cve_collection: str = Field("cyberguard_cves", min_length=1)
    qdrant_mitre_collection: str = Field("cyberguard_mitre_attack", min_length=1)
    # Perfil de bajo consumo de memoria (servidores con poca RAM): vectores
    # originales en disco (float16), cuantización binaria en RAM y payload en
    # disco. Solo afecta a las colecciones que se CREAN; para aplicarlo a las
    # existentes hay que reconstruirlas. Desactívalo en desarrollo local.
    qdrant_low_memory: bool = True
    # El grafo HNSW ocupa poco (decenas de MB por cada 300.000 vectores) y
    # llevarlo a disco penaliza la latencia: actívalo solo si la RAM es mínima.
    qdrant_hnsw_on_disk: bool = False
    # Con cuantización binaria se buscan `limit * oversampling` candidatos y se
    # reordenan con los vectores originales (en disco). Más = más precisión.
    qdrant_search_oversampling: float = Field(3.0, ge=1.0)

    # ------------------------------------------------------------------
    # NVIDIA NIM (embeddings)
    # ------------------------------------------------------------------
    nvidia_api_key: SecretStr
    nvidia_embedding_model: str
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    nvidia_timeout_seconds: float = Field(30.0, gt=0)
    nvidia_max_retries: int = Field(5, ge=0)
    # Textos por petición de embeddings durante la ingestión.
    embedding_batch_size: int = Field(32, ge=1)
    # Peticiones simultáneas a NIM (protege el límite de peticiones del proveedor).
    nvidia_max_concurrency: int = Field(4, ge=1)
    # Los modelos E5, NV-Embed-QA y Nemotron exigen `input_type` (query/passage);
    # los GTE/GTR no lo aceptan. Ponlo a false para estos últimos.
    nvidia_use_input_type: bool = True
    # Qué hacer con textos más largos que el límite del modelo: END/START los
    # recorta y NONE devuelve un error. Una cadena vacía omite el parámetro.
    nvidia_truncate: Literal["NONE", "START", "END"] | None = "END"

    # ------------------------------------------------------------------
    # Sincronización autónoma (UpdateWorker, README 7.5)
    # ------------------------------------------------------------------
    sync_enabled: bool = True
    sync_interval_hours: float = Field(24.0, gt=0)
    nvd_api_url: str = "https://services.nvd.nist.gov/rest/json/cves/2.0"
    # Opcional, pero el NVD limita mucho las peticiones sin clave.
    nvd_api_key: SecretStr | None = None
    nvd_timeout_seconds: float = Field(60.0, gt=0)
    nvd_max_retries: int = Field(5, ge=0)
    # En la primera sincronización se cargan los CVEs publicados en los últimos N
    # años. "all" (o vacío) carga todo el histórico desde 1999: son cientos de
    # miles de CVEs y muchas horas de peticiones de embeddings.
    nvd_backfill_years: int | None = Field(2, ge=1)
    # Espera antes de reintentar una sincronización fallida (se duplica en cada
    # fallo consecutivo, hasta `sync_interval_hours`).
    sync_retry_minutes: float = Field(15.0, gt=0)
    # Servidor TAXII 2.1 público de MITRE ATT&CK (el 2.0 se retiró en diciembre de 2024).
    mitre_taxii_url: str = "https://attack-taxii.mitre.org/api/v21"
    # Colecciones a sincronizar: títulos o identificadores separados por comas.
    # Títulos habituales: "Enterprise ATT&CK", "Mobile ATT&CK", "ICS ATT&CK".
    mitre_collections: str = "Enterprise ATT&CK"
    mitre_timeout_seconds: float = Field(60.0, gt=0)
    mitre_max_retries: int = Field(5, ge=0)

    # ------------------------------------------------------------------
    # Límites de las consultas gRPC (ver comentarios de qdrant_service.proto)
    # ------------------------------------------------------------------
    search_default_limit: int = Field(5, ge=1)
    search_max_limit: int = Field(20, ge=1)
    list_default_page_size: int = Field(20, ge=1)
    list_max_page_size: int = Field(100, ge=1)

    # ------------------------------------------------------------------
    # Validadores
    # ------------------------------------------------------------------
    @field_validator("log_level", mode="before")
    @classmethod
    def _normalizar_log_level(cls, v):
        return v.strip().upper() if isinstance(v, str) else v

    @field_validator("nvidia_api_key", mode="before")
    @classmethod
    def _clave_nvidia_no_vacia(cls, v):
        # Compose entrega una cadena vacía si la variable no está definida en .env
        raw = v.get_secret_value() if isinstance(v, SecretStr) else v
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("no puede estar vacía; defínela en el archivo .env")
        return raw.strip()

    @field_validator("nvidia_embedding_model", mode="before")
    @classmethod
    def _modelo_no_vacio(cls, v):
        if isinstance(v, str):
            v = v.strip()
        if not v:
            raise ValueError("no puede estar vacío; defínelo en el archivo .env")
        return v

    @field_validator("nvidia_truncate", mode="before")
    @classmethod
    def _normalizar_truncate(cls, v):
        if isinstance(v, str):
            v = v.strip().upper()
            return v or None  # cadena vacía -> no enviar el parámetro
        return v

    @field_validator("nvd_backfill_years", mode="before")
    @classmethod
    def _backfill_todo_el_historico(cls, v):
        if isinstance(v, str) and v.strip().lower() in {"", "all", "todo", "none"}:
            return None
        return v

    @field_validator("nvd_api_key", mode="before")
    @classmethod
    def _clave_nvd_opcional(cls, v):
        # Una cadena vacía equivale a "sin clave".
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @field_validator("qdrant_cloud_url", "qdrant_api_key", mode="before")
    @classmethod
    def _qdrant_cloud_opcional(cls, v):
        # Una cadena vacía equivale a "sin Qdrant gestionado".
        if isinstance(v, str) and not v.strip():
            return None
        return v.strip() if isinstance(v, str) else v

    @field_validator("qdrant_cloud_url")
    @classmethod
    def _validar_url_qdrant(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.rstrip("/")
        if not v.startswith(("http://", "https://")):
            raise ValueError("debe empezar por http:// o https://")
        return v

    @field_validator("nvidia_base_url", "nvd_api_url", "mitre_taxii_url")
    @classmethod
    def _validar_url(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if not v.startswith(("http://", "https://")):
            raise ValueError("debe empezar por http:// o https://")
        return v

    @model_validator(mode="after")
    def _validar_coherencia(self) -> "Settings":
        if self.qdrant_cve_collection == self.qdrant_mitre_collection:
            raise ValueError(
                "QDRANT_CVE_COLLECTION y QDRANT_MITRE_COLLECTION deben ser "
                "colecciones distintas"
            )
        if self.search_default_limit > self.search_max_limit:
            raise ValueError(
                "SEARCH_DEFAULT_LIMIT no puede superar SEARCH_MAX_LIMIT"
            )
        if self.list_default_page_size > self.list_max_page_size:
            raise ValueError(
                "LIST_DEFAULT_PAGE_SIZE no puede superar LIST_MAX_PAGE_SIZE"
            )
        return self

    # ------------------------------------------------------------------
    # Valores derivados
    # ------------------------------------------------------------------
    @property
    def qdrant_url(self) -> str:
        if self.qdrant_cloud_url:
            return self.qdrant_cloud_url
        return f"http://{self.qdrant_host}:{self.qdrant_port}"

    @property
    def nvidia_embeddings_url(self) -> str:
        return f"{self.nvidia_base_url}/embeddings"

    @property
    def mitre_collection_names(self) -> list[str]:
        return [c.strip() for c in self.mitre_collections.split(",") if c.strip()]

    @property
    def sync_interval_seconds(self) -> float:
        return self.sync_interval_hours * 3600

    # ------------------------------------------------------------------
    # Semántica de `limit` y `page_size` definida en qdrant_service.proto:
    # 0 -> valor por defecto; por encima del máximo -> se limita al máximo.
    # ------------------------------------------------------------------
    def resolve_limit(self, requested: int) -> int:
        if requested <= 0:
            return self.search_default_limit
        return min(requested, self.search_max_limit)

    def resolve_page_size(self, requested: int) -> int:
        if requested <= 0:
            return self.list_default_page_size
        return min(requested, self.list_max_page_size)


def _formatear_errores(exc: ValidationError) -> str:
    """Resume los errores usando el nombre de la variable de entorno.

    No incluye los valores recibidos, para no volcar claves en los logs.
    """
    partes = []
    for err in exc.errors(include_url=False, include_input=False):
        variable = ".".join(str(p) for p in err["loc"]).upper() or "CONFIGURACIÓN"
        partes.append(f"{variable}: {err['msg']}")
    return "; ".join(partes)


@lru_cache
def get_settings() -> Settings:
    """Devuelve los ajustes (se cargan y validan una sola vez).

    En pruebas, `get_settings.cache_clear()` fuerza una nueva lectura del entorno.
    """
    try:
        return Settings()
    except ValidationError as exc:
        raise ConfigError(
            f"Configuración inválida de qdrant_service -> {_formatear_errores(exc)}"
        ) from None
