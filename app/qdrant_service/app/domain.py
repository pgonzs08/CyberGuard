"""Modelo de dominio y esquema de almacenamiento de QDrant Handler.

Define, en un único sitio, lo que comparten la ingestión (escritura) y las
consultas (lectura):

  * Los objetos de dominio (CVE, Tactic, Technique...), independientes de
    Protobuf: la capa gRPC los traduce a los mensajes de qdrant_service.proto.
  * El texto que se vectoriza de cada objeto y el hash que detecta cambios.
  * La forma de cada documento en Qdrant (payload) y sus identificadores.

ESQUEMA EN QDRANT
-----------------
Identificador del punto: UUID v5 derivado del identificador de origen (CVE-ID
para vulnerabilidades, STIX-ID para MITRE ATT&CK), de modo que repetir una
ingestión sobrescribe el mismo punto en lugar de duplicarlo (README 7.5).

Payload común:
    source_id        Identificador de origen (CVE-ID o STIX-ID).
    content_hash     Hash del texto vectorizado; decide si hay que re-generar
                     el embedding.
    last_modified_at Última modificación según la fuente.
    embedding_model  Modelo con el que se generó el vector.
    indexed_at       Cuándo se escribió el punto.

Colección de CVEs: description, severity, cvss_score, cvss_version, cwe_ids,
    references, published_at.
Colección MITRE (tácticas y técnicas juntas): object_type ("tactic" |
    "technique"), external_id ("TA0001", "T1190"), name, description y, solo
    para técnicas, tactic_ids, platforms, is_subtechnique,
    parent_technique_id, mitigations, url.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

# Espacio de nombres fijo: no debe cambiar nunca, o cambiarían todos los IDs.
POINT_NAMESPACE = uuid.UUID("5f0c1c1e-6a52-4a3e-9d0b-7a4b1f3c9e21")

_CVE_RE = re.compile(r"^CVE-\d{4}-\d{4,}$")
_TECHNIQUE_RE = re.compile(r"^T\d{4}(\.\d{3})?$")


# ----------------------------------------------------------------------
# Identificadores y hashes
# ----------------------------------------------------------------------
def point_id(source_id: str) -> str:
    """Identificador estable del punto en Qdrant para un identificador de origen."""
    return str(uuid.uuid5(POINT_NAMESPACE, source_id))


def content_hash(text: str) -> str:
    """Hash del texto que se vectoriza (SHA-256 hexadecimal)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_cve_id(value: str) -> str:
    """Normaliza a mayúsculas y valida un identificador CVE. ValueError si no es válido."""
    cve_id = (value or "").strip().upper()
    if not _CVE_RE.match(cve_id):
        raise ValueError(f"Identificador CVE inválido: {value!r}")
    return cve_id


def normalize_technique_id(value: str) -> str:
    """Normaliza y valida un ID de técnica o subtécnica ATT&CK (T1190, T1059.001)."""
    technique_id = (value or "").strip().upper()
    if not _TECHNIQUE_RE.match(technique_id):
        raise ValueError(f"Identificador de técnica ATT&CK inválido: {value!r}")
    return technique_id


# ----------------------------------------------------------------------
# Utilidades de fechas
# ----------------------------------------------------------------------
def to_iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def from_iso(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


# ----------------------------------------------------------------------
# Severidad
# ----------------------------------------------------------------------
class Severity(str, Enum):
    UNSPECIFIED = "UNSPECIFIED"
    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"

    @classmethod
    def parse(cls, value: Any) -> Severity:
        """Tolerante: cualquier valor desconocido es UNSPECIFIED."""
        try:
            return cls(str(value).strip().upper())
        except ValueError:
            return cls.UNSPECIFIED

    @classmethod
    def from_cvss(cls, score: float | None) -> Severity:
        """Severidad cualitativa de una puntuación CVSS v3.x/v4.0."""
        if score is None:
            return cls.UNSPECIFIED
        if score == 0:
            return cls.NONE
        if score < 4.0:
            return cls.LOW
        if score < 7.0:
            return cls.MEDIUM
        if score < 9.0:
            return cls.HIGH
        return cls.CRITICAL


# ----------------------------------------------------------------------
# Vulnerabilidades
# ----------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Reference:
    url: str
    source: str = ""


@dataclass(frozen=True, slots=True)
class CVE:
    cve_id: str
    description: str
    severity: Severity = Severity.UNSPECIFIED
    cvss_score: float | None = None
    cvss_version: str = ""
    cwe_ids: tuple[str, ...] = ()
    references: tuple[Reference, ...] = ()
    published_at: datetime | None = None
    last_modified_at: datetime | None = None

    def summary(self, max_chars: int = 200) -> str:
        """Extracto breve de la descripción para listados."""
        text = " ".join(self.description.split())
        if len(text) <= max_chars:
            return text
        return text[: max_chars - 1].rstrip() + "…"

    def embedding_text(self) -> str:
        """Texto que se vectoriza."""
        parts = [self.cve_id, self.description]
        if self.cwe_ids:
            parts.append("Weaknesses: " + ", ".join(self.cwe_ids))
        return "\n".join(parts)

    def to_payload(self) -> dict[str, Any]:
        return {
            "source_id": self.cve_id,
            "description": self.description,
            "severity": self.severity.value,
            "cvss_score": self.cvss_score,
            "cvss_version": self.cvss_version,
            "cwe_ids": list(self.cwe_ids),
            "references": [{"url": r.url, "source": r.source} for r in self.references],
            "published_at": to_iso(self.published_at),
            "last_modified_at": to_iso(self.last_modified_at),
        }

    @classmethod
    def from_payload(cls, p: dict[str, Any]) -> CVE:
        score = p.get("cvss_score")
        return cls(
            cve_id=p["source_id"],
            description=p.get("description", ""),
            severity=Severity.parse(p.get("severity")),
            cvss_score=float(score) if score is not None else None,
            cvss_version=p.get("cvss_version") or "",
            cwe_ids=tuple(p.get("cwe_ids") or ()),
            references=tuple(
                Reference(url=r["url"], source=r.get("source", ""))
                for r in (p.get("references") or ())
            ),
            published_at=from_iso(p.get("published_at")),
            last_modified_at=from_iso(p.get("last_modified_at")),
        )


@dataclass(frozen=True, slots=True)
class CVESummary:
    cve_id: str
    severity: Severity
    summary: str

    @classmethod
    def from_payload(cls, p: dict[str, Any], max_chars: int = 200) -> CVESummary:
        cve = CVE.from_payload(p)
        return cls(cve.cve_id, cve.severity, cve.summary(max_chars))


# ----------------------------------------------------------------------
# MITRE ATT&CK
# ----------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Mitigation:
    mitigation_id: str
    name: str
    description: str = ""


@dataclass(frozen=True, slots=True)
class Tactic:
    tactic_id: str
    name: str
    description: str = ""
    modified_at: datetime | None = None  # solo dominio: no forma parte del .proto

    object_type = "tactic"

    def embedding_text(self) -> str:
        return f"{self.tactic_id} {self.name}\n{self.description}"

    def to_payload(self) -> dict[str, Any]:
        return {
            "object_type": self.object_type,
            "external_id": self.tactic_id,
            "name": self.name,
            "description": self.description,
            "last_modified_at": to_iso(self.modified_at),
        }

    @classmethod
    def from_payload(cls, p: dict[str, Any]) -> Tactic:
        return cls(
            tactic_id=p["external_id"],
            name=p.get("name", ""),
            description=p.get("description", ""),
            modified_at=from_iso(p.get("last_modified_at")),
        )


@dataclass(frozen=True, slots=True)
class Technique:
    technique_id: str
    name: str
    description: str = ""
    tactic_ids: tuple[str, ...] = ()
    platforms: tuple[str, ...] = ()
    is_subtechnique: bool = False
    parent_technique_id: str = ""
    mitigations: tuple[Mitigation, ...] = ()
    url: str = ""
    modified_at: datetime | None = None  # solo dominio: no forma parte del .proto

    object_type = "technique"

    def embedding_text(self) -> str:
        parts = [f"{self.technique_id} {self.name}", self.description]
        if self.platforms:
            parts.append("Platforms: " + ", ".join(self.platforms))
        return "\n".join(parts)

    def to_payload(self) -> dict[str, Any]:
        return {
            "object_type": self.object_type,
            "external_id": self.technique_id,
            "name": self.name,
            "description": self.description,
            "tactic_ids": list(self.tactic_ids),
            "platforms": list(self.platforms),
            "is_subtechnique": self.is_subtechnique,
            "parent_technique_id": self.parent_technique_id,
            "mitigations": [
                {"mitigation_id": m.mitigation_id, "name": m.name, "description": m.description}
                for m in self.mitigations
            ],
            "url": self.url,
            "last_modified_at": to_iso(self.modified_at),
        }

    @classmethod
    def from_payload(cls, p: dict[str, Any]) -> Technique:
        return cls(
            technique_id=p["external_id"],
            name=p.get("name", ""),
            description=p.get("description", ""),
            tactic_ids=tuple(p.get("tactic_ids") or ()),
            platforms=tuple(p.get("platforms") or ()),
            is_subtechnique=bool(p.get("is_subtechnique", False)),
            parent_technique_id=p.get("parent_technique_id") or "",
            mitigations=tuple(
                Mitigation(m["mitigation_id"], m.get("name", ""), m.get("description", ""))
                for m in (p.get("mitigations") or ())
            ),
            url=p.get("url") or "",
            modified_at=from_iso(p.get("last_modified_at")),
        )


MitreItem = Tactic | Technique


def mitre_from_payload(p: dict[str, Any]) -> MitreItem:
    """Reconstruye una táctica o técnica según `object_type`."""
    kind = p.get("object_type")
    if kind == Tactic.object_type:
        return Tactic.from_payload(p)
    if kind == Technique.object_type:
        return Technique.from_payload(p)
    raise ValueError(f"object_type desconocido en el payload: {kind!r}")


# ----------------------------------------------------------------------
# Escritura: lo que entrega la ingestión
# ----------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class IndexedCVE:
    """Un CVE listo para escribir.

    `vector=None` conserva el vector ya almacenado y solo actualiza el payload
    (p. ej. cambió la puntuación CVSS pero no el texto vectorizado).
    """

    cve: CVE
    content_hash: str
    vector: Sequence[float] | None = None


@dataclass(frozen=True, slots=True)
class IndexedMitre:
    """Una táctica o técnica lista para escribir (ver `IndexedCVE.vector`)."""

    stix_id: str
    item: MitreItem
    content_hash: str
    vector: Sequence[float] | None = None


@dataclass(frozen=True, slots=True)
class IndexedRecord:
    """Lo que hay almacenado de un documento: base de la sincronización incremental."""

    content_hash: str
    last_modified_at: datetime | None


# ----------------------------------------------------------------------
# Lectura: resultados
# ----------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class CVEHit:
    cve: CVE
    score: float


@dataclass(frozen=True, slots=True)
class MitreHit:
    item: MitreItem
    score: float


@dataclass(frozen=True, slots=True)
class CVEPage:
    items: list[CVESummary]
    next_page_token: str = ""


# ----------------------------------------------------------------------
# Estado
# ----------------------------------------------------------------------
class CollectionState(str, Enum):
    READY = "READY"
    # El modelo o la dimensión de embeddings cambió: hay que reconstruir.
    NEEDS_REBUILD = "NEEDS_REBUILD"


@dataclass(frozen=True, slots=True)
class SyncState:
    """Resultado de la última sincronización de una colección (README 7.5 y 7.6)."""

    last_sync_at: datetime | None = None
    last_sync_ok: bool | None = None
    last_successful_sync_at: datetime | None = None
    stats: dict[str, Any] = field(default_factory=dict)
    error: str = ""


@dataclass(frozen=True, slots=True)
class CollectionHealth:
    name: str
    documents_count: int
    state: CollectionState
    last_successful_sync_at: datetime | None


@dataclass(frozen=True, slots=True)
class Health:
    qdrant_ok: bool
    collections: list[CollectionHealth] = field(default_factory=list)
