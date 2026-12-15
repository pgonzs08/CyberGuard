"""Pruebas de la conversión de objetos STIX 2.1 de ATT&CK a objetos de dominio."""

from datetime import UTC, datetime

from app.services.stix_attack import AttackBuilder, clean_description

ENT = "enterprise-attack"


# ----------------------------------------------------------------------
# Constructores de objetos STIX con la estructura real de ATT&CK
# ----------------------------------------------------------------------
def ref(external_id, source="mitre-attack", url=None):
    return {"source_name": source, "external_id": external_id,
            "url": url or f"https://attack.mitre.org/{external_id}"}


def tactic(n=1, short="initial-access", name="Initial Access", domains=(ENT,), **kw):
    obj = {
        "type": "x-mitre-tactic", "id": f"x-mitre-tactic--{n}", "name": name,
        "description": f"Descripción de {name}", "x_mitre_shortname": short,
        "x_mitre_domains": list(domains), "modified": "2024-10-01T10:00:00.000Z",
        "external_references": [ref(f"TA{n:04d}")],
    }
    obj.update(kw)
    return obj


def technique(n=1, ext=None, name="Exploit Public-Facing Application", phases=(("mitre-attack", "initial-access"),),
              sub=False, platforms=("Linux", "Windows"), **kw):
    obj = {
        "type": "attack-pattern", "id": f"attack-pattern--{n}", "name": name,
        "description": f"Descripción de {name}", "x_mitre_platforms": list(platforms),
        "x_mitre_is_subtechnique": sub, "modified": "2025-03-04T12:30:00.000Z",
        "kill_chain_phases": [{"kill_chain_name": k, "phase_name": p} for k, p in phases],
        "external_references": [ref(ext or f"T{1000 + n}")],
    }
    obj.update(kw)
    return obj


def coa(n=1, ext=None, name="Update Software", description="Mantén el software actualizado.", **kw):
    obj = {
        "type": "course-of-action", "id": f"course-of-action--{n}", "name": name,
        "description": description, "external_references": [ref(ext or f"M{1050 + n}")],
    }
    obj.update(kw)
    return obj


def rel(source, target, kind, description="", **kw):
    obj = {"type": "relationship", "id": f"relationship--{source}-{target}", "relationship_type": kind,
           "source_ref": source, "target_ref": target, "description": description}
    obj.update(kw)
    return obj


def build(*objects):
    builder = AttackBuilder()
    builder.add(objects)
    return builder.build()


def by_ext(model):
    return {t.technique_id: t for _, t in model.techniques}


# ----------------------------------------------------------------------
# Técnicas y tácticas
# ----------------------------------------------------------------------
def test_tactica_y_tecnica_con_sus_campos():
    model = build(tactic(1), technique(1))

    stix_id, tac = model.tactics[0]
    assert stix_id == "x-mitre-tactic--1" and (tac.tactic_id, tac.name) == ("TA0001", "Initial Access")
    assert tac.modified_at == datetime(2024, 10, 1, 10, 0, tzinfo=UTC)

    stix_id, tech = model.techniques[0]
    assert stix_id == "attack-pattern--1"
    assert tech.technique_id == "T1001" and tech.platforms == ("Linux", "Windows")
    assert tech.tactic_ids == ("TA0001",)  # "initial-access" resuelto al ID de la táctica
    assert tech.url == "https://attack.mitre.org/T1001" and not tech.is_subtechnique


def test_una_tecnica_en_varias_tacticas():
    model = build(
        tactic(1, "initial-access"), tactic(2, "persistence", "Persistence"),
        technique(1, phases=(("mitre-attack", "persistence"), ("mitre-attack", "initial-access"))),
    )
    assert by_ext(model)["T1001"].tactic_ids == ("TA0001", "TA0002")  # ordenadas


def test_el_mismo_nombre_de_tactica_en_dominios_distintos_no_se_mezcla():
    model = build(
        tactic(1, "persistence", domains=(ENT,)),
        tactic(9, "persistence", domains=("mobile-attack",)),
        technique(1, phases=(("mitre-attack", "persistence"),)),
        technique(2, phases=(("mitre-mobile-attack", "persistence"),)),
    )
    techs = by_ext(model)
    assert techs["T1001"].tactic_ids == ("TA0001",)
    assert techs["T1002"].tactic_ids == ("TA0009",)


def test_una_fase_sin_tactica_conocida_se_ignora():
    model = build(technique(1, phases=(("mitre-attack", "fase-inexistente"),)))
    assert by_ext(model)["T1001"].tactic_ids == ()


def test_se_ignoran_objetos_sin_identificador_attack():
    sin_id = technique(1)
    sin_id["external_references"] = [{"source_name": "otra-fuente", "external_id": "X1"}]
    assert build(sin_id).techniques == []


# ----------------------------------------------------------------------
# Subtécnicas
# ----------------------------------------------------------------------
def test_subtecnica_con_padre_por_relacion():
    model = build(
        technique(1, ext="T1059"),
        technique(2, ext="T1059.001", name="PowerShell", sub=True),
        rel("attack-pattern--2", "attack-pattern--1", "subtechnique-of"),
    )
    sub = by_ext(model)["T1059.001"]
    assert sub.is_subtechnique and sub.parent_technique_id == "T1059"


def test_subtecnica_sin_relacion_deduce_el_padre_del_identificador():
    model = build(technique(2, ext="T1059.001", sub=True))
    assert by_ext(model)["T1059.001"].parent_technique_id == "T1059"


# ----------------------------------------------------------------------
# Mitigaciones
# ----------------------------------------------------------------------
def test_mitigaciones_prefieren_la_descripcion_de_la_relacion():
    model = build(
        technique(1), coa(1), coa(2, name="Network Segmentation", description="Segmenta la red."),
        rel("course-of-action--1", "attack-pattern--1", "mitigates", "Parchea esta aplicación."),
        rel("course-of-action--2", "attack-pattern--1", "mitigates"),  # sin texto propio
    )
    m1, m2 = by_ext(model)["T1001"].mitigations
    assert (m1.mitigation_id, m1.description) == ("M1051", "Parchea esta aplicación.")
    assert (m2.mitigation_id, m2.description) == ("M1052", "Segmenta la red.")  # la de la mitigación


def test_mitigacion_revocada_u_obsoleta_no_aparece():
    model = build(
        technique(1), coa(1, revoked=True), coa(2, x_mitre_deprecated=True), coa(3, ext="M1099"),
        rel("course-of-action--1", "attack-pattern--1", "mitigates"),
        rel("course-of-action--2", "attack-pattern--1", "mitigates"),
        rel("course-of-action--3", "attack-pattern--1", "mitigates"),
    )
    assert [m.mitigation_id for m in by_ext(model)["T1001"].mitigations] == ["M1099"]
    assert {"course-of-action--1", "course-of-action--2"} <= model.removed


def test_una_relacion_revocada_se_ignora_y_otros_tipos_de_relacion_tambien():
    model = build(
        technique(1), coa(1), coa(2),
        rel("course-of-action--1", "attack-pattern--1", "mitigates", revoked=True),
        rel("course-of-action--2", "attack-pattern--1", "uses"),
    )
    assert by_ext(model)["T1001"].mitigations == ()


# ----------------------------------------------------------------------
# Revocados y obsoletos
# ----------------------------------------------------------------------
def test_revocados_y_obsoletos_no_se_indexan_y_se_marcan_para_eliminar():
    model = build(
        tactic(1), technique(1, revoked=True), technique(2, x_mitre_deprecated=True), technique(3),
    )
    assert [t.technique_id for _, t in model.techniques] == ["T1003"]
    assert model.removed == {"attack-pattern--1", "attack-pattern--2"}


# ----------------------------------------------------------------------
# Acumulación por páginas y limpieza de texto
# ----------------------------------------------------------------------
def test_acumular_por_paginas_equivale_a_hacerlo_de_una_vez():
    objects = [
        tactic(1), technique(1, ext="T1059"), technique(2, ext="T1059.001", sub=True), coa(1),
        rel("attack-pattern--2", "attack-pattern--1", "subtechnique-of"),
        rel("course-of-action--1", "attack-pattern--1", "mitigates", "x"),
    ]
    builder = AttackBuilder()
    for obj in objects[::-1]:  # una por página y en orden inverso: las referencias se resuelven al final
        builder.add([obj])
    assert by_ext(builder.build()) == by_ext(build(*objects))
    assert by_ext(builder.build())["T1059.001"].parent_technique_id == "T1059"
    assert [m.mitigation_id for m in by_ext(builder.build())["T1059"].mitigations] == ["M1051"]


def test_clean_description_quita_citas_enlaces_y_etiquetas():
    text = (
        "Los atacantes usan [PowerShell](https://attack.mitre.org/techniques/T1059/001) "
        "(Citation: Microsoft PS) para ejecutar <code>comandos</code>. "
        "Ver [otra técnica](/techniques/T1190) (Citation: Otro Autor 2020)."
    )
    assert clean_description(text) == (
        "Los atacantes usan PowerShell para ejecutar comandos. Ver otra técnica."
    )
    assert clean_description(None) == ""
