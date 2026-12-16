"""경량 Ontology Core 정의 파일과 검사기의 회귀 테스트 (29장). DB와 LLM 없이 돈다.

    python -m pytest tests/test_ontology_core.py
"""
import pytest
from pydantic import ValidationError

from ontology_core.diff import bump_level, diff
from ontology_core.loader import CORE, load
from ontology_core.model import Concept, Manifest, Ontology, Relationship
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


def onto(concepts, relationships=()):
    return Ontology(manifest=Manifest(name="t", version="1.0.0", description="t"),
                    concepts={x.id: x for x in concepts},
                    relationships={r.id: r for r in relationships}, owners={})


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
