"""Conversión de objetos STIX 2.1 de MITRE ATT&CK a objetos de dominio.

Los datos de ATT&CK están repartidos en varios objetos STIX:

    x-mitre-tactic     táctica (TA0001). Su `x_mitre_shortname` ("initial-access")
                       es lo que usan las técnicas para referirse a ella.
    attack-pattern     técnica (T1190) o subtécnica (T1059.001,
                       `x_mitre_is_subtechnique`). Sus `kill_chain_phases` indican
                       a qué tácticas pertenece.
    course-of-action   mitigación (M1051).
    relationship       `mitigates` (mitigación -> técnica) y `subtechnique-of`
                       (subtécnica -> técnica padre).

Por eso la conversión se hace en dos fases: `add()` va acumulando páginas
(solo se conserva lo imprescindible, de modo que la memoria no crece con las
miles de relaciones que no interesan) y `build()` resuelve las referencias.

Los objetos revocados (`revoked`) o obsoletos (`x_mitre_deprecated`) no se
indexan: se devuelven en `removed` para eliminarlos si ya estaban.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from app.domain import Mitigation, Tactic, Technique, from_iso

logger = logging.getLogger("qdrant_service.stix")

# Fuente (`source_name`) del identificador ATT&CK en `external_references`.
_ATTACK_SOURCES = frozenset({"mitre-attack", "mitre-mobile-attack", "mitre-ics-attack"})
# Cadena de ataque (kill chain) de cada dominio.
_KILL_CHAIN_DOMAIN = {
    "mitre-attack": "enterprise-attack",
    "mitre-mobile-attack": "mobile-attack",
    "mitre-ics-attack": "ics-attack",
}
_CITATION_RE = re.compile(r"\s*\(Citation:[^)]*\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\((?:https?://|/)[^)]*\)")
_CODE_TAG_RE = re.compile(r"</?code>")


def clean_description(text: str | None) -> str:
    """Quita citas `(Citation: ...)`, enlaces markdown y etiquetas `<code>`.

    Son ruido para los embeddings y para quien lee la descripción.
    """
    text = _CITATION_RE.sub("", text or "")
    text = _LINK_RE.sub(r"\1", text)
    text = _CODE_TAG_RE.sub("", text)
    return text.strip()


def _is_inactive(obj: dict[str, Any]) -> bool:
    return bool(obj.get("revoked")) or bool(obj.get("x_mitre_deprecated"))


def _attack_reference(obj: dict[str, Any]) -> dict[str, Any]:
    """La referencia externa que lleva el identificador ATT&CK del objeto."""
    for ref in obj.get("external_references") or []:
        if ref.get("source_name") in _ATTACK_SOURCES and ref.get("external_id"):
            return ref
    return {}


@dataclass
class AttackModel:
    tactics: list[tuple[str, Tactic]] = field(default_factory=list)
    techniques: list[tuple[str, Technique]] = field(default_factory=list)
    removed: set[str] = field(default_factory=set)  # STIX IDs revocados u obsoletos

    @property
    def items(self) -> list[tuple[str, Tactic | Technique]]:
        return [*self.tactics, *self.techniques]


class AttackBuilder:
    def __init__(self) -> None:
        self._tactics: dict[str, dict[str, Any]] = {}
        self._techniques: dict[str, dict[str, Any]] = {}
        self._mitigations: dict[str, dict[str, Any]] = {}
        self._mitigates: list[tuple[str, str, str]] = []  # (mitigación, técnica, descripción)
        self._parent: dict[str, str] = {}  # subtécnica -> técnica padre
        self._removed: set[str] = set()

    # ------------------------------------------------------------------
    def add(self, objects: Iterable[dict[str, Any]]) -> None:
        for obj in objects:
            kind, stix_id = obj.get("type"), obj.get("id")
            if not stix_id:
                continue
            if kind == "relationship":
                self._add_relationship(obj)
            elif kind in ("x-mitre-tactic", "attack-pattern", "course-of-action"):
                if _is_inactive(obj):
                    self._removed.add(stix_id)
                    continue
                self._add_entity(kind, stix_id, obj)

    def _add_entity(self, kind: str, stix_id: str, obj: dict[str, Any]) -> None:
        ref = _attack_reference(obj)
        external_id = ref.get("external_id")
        if not external_id:
            return
        data = {
            "id": external_id,
            "name": obj.get("name", ""),
            "description": clean_description(obj.get("description")),
            "modified": from_iso(obj.get("modified")),
            "url": ref.get("url") or "",
        }
        if kind == "x-mitre-tactic":
            data["shortname"] = obj.get("x_mitre_shortname", "")
            data["domains"] = list(obj.get("x_mitre_domains") or [])
            self._tactics[stix_id] = data
        elif kind == "attack-pattern":
            data["phases"] = [
                (p.get("kill_chain_name", ""), p.get("phase_name", ""))
                for p in obj.get("kill_chain_phases") or []
            ]
            data["platforms"] = list(obj.get("x_mitre_platforms") or [])
            data["is_sub"] = bool(obj.get("x_mitre_is_subtechnique"))
            self._techniques[stix_id] = data
        else:
            self._mitigations[stix_id] = data

    def _add_relationship(self, obj: dict[str, Any]) -> None:
        if _is_inactive(obj):
            return
        kind = obj.get("relationship_type")
        source, target = obj.get("source_ref", ""), obj.get("target_ref", "")
        if kind == "mitigates" and source.startswith("course-of-action--") \
                and target.startswith("attack-pattern--"):
            self._mitigates.append((source, target, clean_description(obj.get("description"))))
        elif kind == "subtechnique-of":
            self._parent[source] = target

    # ------------------------------------------------------------------
    def build(self) -> AttackModel:
        tactic_ids = {
            (domain, t["shortname"]): t["id"]
            for t in self._tactics.values()
            for domain in t["domains"]
        }

        mitigations_by_technique: dict[str, list[Mitigation]] = {}
        for coa_id, technique_id, relation_text in self._mitigates:
            coa = self._mitigations.get(coa_id)
            if coa is None:  # mitigación revocada u obsoleta
                continue
            mitigations_by_technique.setdefault(technique_id, []).append(
                # La descripción de la relación explica cómo mitiga ESTA técnica.
                Mitigation(coa["id"], coa["name"], relation_text or coa["description"])
            )

        model = AttackModel(removed=set(self._removed))
        for stix_id, t in self._tactics.items():
            model.tactics.append(
                (stix_id, Tactic(t["id"], t["name"], t["description"], t["modified"]))
            )

        for stix_id, t in self._techniques.items():
            tactics = sorted(
                {
                    tid
                    for kill_chain, phase in t["phases"]
                    if (tid := tactic_ids.get((_KILL_CHAIN_DOMAIN.get(kill_chain, ""), phase)))
                }
            )
            parent_id = ""
            if t["is_sub"]:
                parent = self._techniques.get(self._parent.get(stix_id, ""))
                parent_id = parent["id"] if parent else t["id"].split(".")[0]
            mitigations = sorted(
                {m.mitigation_id: m for m in mitigations_by_technique.get(stix_id, [])}.values(),
                key=lambda m: m.mitigation_id,
            )
            model.techniques.append(
                (
                    stix_id,
                    Technique(
                        technique_id=t["id"],
                        name=t["name"],
                        description=t["description"],
                        tactic_ids=tuple(tactics),
                        platforms=tuple(t["platforms"]),
                        is_subtechnique=t["is_sub"],
                        parent_technique_id=parent_id,
                        mitigations=tuple(mitigations),
                        url=t["url"],
                        modified_at=t["modified"],
                    ),
                )
            )
        return model
