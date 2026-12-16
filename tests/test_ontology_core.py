"""경량 Ontology Core 정의 파일과 검사기의 회귀 테스트 (29장, 30장 매핑). DB와 LLM 없이 돈다.

    python -m pytest tests/test_ontology_core.py
"""
import pytest
from pydantic import ValidationError

from ontology_core.diff import bump_level, diff
from ontology_core.loader import CORE, load
from ontology_core.model import Concept, ConceptMapping, Manifest, Ontology, Relationship, RelationshipMapping
from ontology_core.semantic import compile_views, view_name
from ontology_core.validate import SCHEMAS, schema_text


def test_definitions_are_valid():
    onto = load(level=2)
    assert len(onto.concepts) >= 20
    assert all(r.source in onto.concepts and r.target in onto.concepts for r in onto.relationships.values())


def test_json_schema_is_up_to_date():
    for name, model in SCHEMAS.items():
        assert (CORE / "schema" / name).read_text(encoding="utf-8") == schema_text(model), name


def c(cid, **kw):
    return Concept(id=cid, name=kw.pop("name", cid), definition="테스트용 개념 정의입니다.", source="test", **kw)


def onto(concepts, relationships=(), concept_maps=(), relationship_maps=()):
    return Ontology(manifest=Manifest(name="t", version="1.0.0", description="t"),
                    concepts={x.id: x for x in concepts},
                    relationships={r.id: r for r in relationships}, owners={},
                    concept_maps={m.concept: m for m in concept_maps},
                    relationship_maps={m.relationship: m for m in relationship_maps})


def test_unknown_key_is_rejected():
    with pytest.raises(ValidationError):
        Concept(id="Ax", name="a", definition="테스트용 개념 정의입니다.", source="t", synonym=["x"])


def test_dangling_reference_is_rejected():
    rel = Relationship(id="a_to_b", name="a는 b", source="Ax", target="Bx", cardinality="N:1",
                       definition="없는 개념을 가리키는 관계")
    with pytest.raises(ValidationError, match="개념 Bx"):
        onto([c("Ax")], [rel])


def test_same_synonym_on_two_concepts_is_rejected():
    with pytest.raises(ValidationError, match="함께 쓰였습니다"):
        onto([c("Ax", synonyms=["자산"]), c("Bx", synonyms=["자산 "])])


def test_parent_cycle_is_rejected():
    with pytest.raises(ValidationError, match="순환"):
        onto([c("Ax", parent="Bx"), c("Bx", parent="Ax")])


def test_diff_classifies_changes():
    old = onto([c("Ax", synonyms=["x"]), c("Bx")])
    new = onto([c("Ax", synonyms=["y"]), c("Cx")])
    levels = {(lv, key) for lv, key, _ in diff(old, new)}
    assert ("MAJOR", "Bx") in levels and ("MINOR", "Cx") in levels
    assert ("MINOR", "Ax") in levels and ("PATCH", "Ax") in levels  # 동의어 x 삭제, y 추가
    assert bump_level("0.1.0", "0.2.0") == "MINOR" and bump_level("0.2.0", "0.2.0") is None


# ---------- 30장: 매핑 ----------

def test_every_relationship_is_mapped_and_compiles():
    o = load(level=3)
    assert set(o.relationship_maps) == set(o.relationships)
    names = [n for n, _ in compile_views(o)]
    assert len(names) == len(set(names))
    assert {view_name(c) for c in o.concept_maps} <= set(names)
    assert "equipment_past_asset" in names  # 1:N 관계는 짝 목록 뷰가 된다


def rel(rid, s, t, card):
    return Relationship(id=rid, name=rid, source=s, target=t, cardinality=card, definition="테스트용 관계 정의입니다.")


def cm(cid, **kw):
    return ConceptMapping(concept=cid, source="t", **kw)


def rm(rid, **kw):
    return RelationshipMapping(relationship=rid, rule="테스트용 매핑 규칙입니다.", source="t", **kw)


def test_mapping_shape_follows_cardinality():
    cs, maps = [c("Ax"), c("Bx")], [cm("Ax", table="s.a", key="a_id"), cm("Bx", table="s.b", key="b_id")]
    with pytest.raises(ValidationError, match="column이 필요"):
        onto(cs, [rel("a_b", "Ax", "Bx", "N:1")], maps, [rm("a_b", fk="b_id")])
    with pytest.raises(ValidationError, match="별도 뷰"):
        onto(cs, [rel("a_b", "Ax", "Bx", "N:M")], maps, [rm("a_b", column="b_id", sql="SELECT 1")])
    with pytest.raises(ValidationError, match="하나만"):
        rm("a_b", fk="b_id", sql="SELECT 1")


def test_mapping_change_levels():
    cs, r = [c("Ax"), c("Bx")], [rel("a_b", "Ax", "Bx", "N:1")]
    maps = [cm("Ax", table="s.a", key="a_id", columns=["x", "y"]), cm("Bx", table="s.b", key="b_id")]
    old = onto(cs, r, maps, [rm("a_b", column="b_id", fk="b_id")])
    maps2 = [cm("Ax", table="s.a", key="a_id", columns=["x"]), cm("Bx", table="s.b", key="b_id")]
    new = onto(cs, r, maps2, [rm("a_b", column="b_ref", fk="b_id")])
    got = {(lv, what.split()[0]) for lv, _, what in diff(old, new)}
    assert ("MAJOR", "열") in got        # 내보내던 열 y 삭제
    assert ("MAJOR", "column:") in got   # 관계 열 이름 변경 → 뷰를 조회하던 SQL이 깨진다
