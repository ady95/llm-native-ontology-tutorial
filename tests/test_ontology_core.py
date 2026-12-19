"""경량 Ontology Core 정의 파일과 검사기의 회귀 테스트 (29장, 30장 매핑, 31장 지표·규칙, 32장 행동, 35장 바꾸는 행동). DB와 LLM 없이 돈다.

데이터 위에서 하는 검사(보고서 대조, 규칙 경계값 예제)는 DB가 필요해 CLI로 돌린다:
    python -m ontology_core.metric --reconcile
    python -m ontology_core.rule --test
    python -m ontology_core.action CreateMaintenanceRequest --actor EMP-0027 --params '{...}'

    python -m pytest tests/test_ontology_core.py

정의를 읽는 테스트는 기본으로 작업 트리의 정의를 쓴다. ONTOLOGY_TEST_REF에 태그를 주면 그 시점의 정의를 쓴다.
릴리스 검사(40장)는 기준 태그로 돌려 코드를 시험하고, 새 정의는 validate와 데이터 위 검사로 본다.
여기 테스트 일부가 지금 정의의 값(현재 규정 버전 등)을 기대값으로 쓰기 때문이다.
"""
import os

import pytest
from pydantic import ValidationError

from ontology_core.diff import bump_level, coverage, diff
from ontology_core.loader import CORE
from ontology_core.loader import load as _load
from ontology_core.model import Concept, ConceptMapping, Manifest, Ontology, Relationship, RelationshipMapping
from ontology_core.metric import MetricError, compute
from ontology_core.rule import build
from ontology_core.semantic import compile_views, view_name
from ontology_core.validate import SCHEMAS, schema_text

REF = os.getenv("ONTOLOGY_TEST_REF") or None


def load(level: int = 2, ref: str | None = None):
    return _load(level=level, ref=ref or REF)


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


# ---------- 31장: 지표와 규칙 ----------

def test_metric_picks_version_by_period():
    o = load(level=4)
    assert compute(o, "공식 불량률", "2026-11", run=False).version.version == "2.0"
    assert compute(o, "OfficialDefectRate", "2026-08", run=False).version.version == "1.0"
    with pytest.raises(MetricError, match="개정일 2026-09-01"):
        compute(o, "OfficialDefectRate", "2026-08-15~2026-09-15", run=False)
    old = compute(o, "OfficialDefectRate", "2026-11", version="1.0", run=False)
    assert old.notes and "비교용" in old.notes[0]


def test_metric_dimension_follows_relationship_path():
    sql = compute(load(level=4), "ProductionQuantity", "2026-11", by="factory", run=False).sql
    assert "LEFT JOIN sem.factory j3 ON j3.factory_code = j2.factory_code" in sql
    assert "started_at >= DATE '2026-11-01' AND started_at < DATE '2026-12-01'" in sql


def test_overlapping_versions_are_rejected():
    from ontology_core.model import RuleFile
    v = {"effective_from": "2026-01-01", "source": "t"}
    rule = {"id": "R-99", "name": "t", "statement": "테스트용 규칙 문장입니다.", "kind": "constraint",
            "checks": [{"applies_to": "Ax", "require": "x > {n}", "message": "t"}]}
    with pytest.raises(ValidationError, match="겹칩니다"):
        RuleFile(owner="t", rules=[{**rule, "versions": [{**v, "version": "1", "params": {"n": 1}},
                                                         {**v, "version": "2", "params": {"n": 2}}]}])
    with pytest.raises(ValidationError, match="값이 없는"):
        RuleFile(owner="t", rules=[{**rule, "versions": [{**v, "version": "1"}]}])


def test_exception_replaces_main_rule_condition():
    from datetime import datetime
    o = load(level=4)
    q = build(o, "MaintenanceOrder", "SELECT * FROM sem.maintenance_order", datetime(2026, 11, 30))
    main = [sql for rid, ver, *_, sql in q if rid == "R-04" and ver == "2.0"][0]
    exc = [sql for rid, ver, *_, sql in q if rid == "R-06" and "3000000" in sql][0]
    assert "NOT (" in main and "(line_stopped)" in main      # 긴급 정비는 R-04로 판정하지 않는다
    assert "interval '24 hours'" in exc and "cost_krw >= 3000000" in exc  # R-04의 when 안에서만 예외를 본다


def test_rule_change_levels():
    from datetime import date
    old = load(level=4)
    r = old.rules["R-04"]
    v2 = r.versions[0].model_copy(update={"params": {"threshold_krw": 2000000}})
    new = old.model_copy(update={"rules": {**old.rules, "R-04": r.model_copy(update={"versions": [v2, *r.versions[1:]]})}})
    assert ("MAJOR", "R-04 (규칙) 버전 2.0") in {(lv, key) for lv, key, _ in diff(old, new)}
    v3 = r.versions[0].model_copy(update={"version": "3.0", "effective_from": date(2027, 1, 1)})
    v2_closed = r.versions[0].model_copy(update={"effective_to": date(2026, 12, 31)})
    new2 = old.model_copy(update={"rules": {**old.rules, "R-04": r.model_copy(update={"versions": [v3, v2_closed, *r.versions[1:]]})}})
    got = {(lv, key) for lv, key, _ in diff(old, new2)}
    assert ("MINOR", "R-04 (규칙) 버전 3.0") in got        # 규정 개정: 새 버전을 더하고
    assert ("MINOR", "R-04 (규칙) 버전 2.0") in got        # 현재 버전을 닫는다
    assert not any(lv == "MAJOR" for lv, _, _ in diff(old, new2))


def with_action(**update):
    o = load(level=5)
    a = o.actions["CreateMaintenanceRequest"].model_copy(update=update)
    return Ontology(**{**dict(o), "actions": {a.id: a}, "workflows": {}})   # 흐름 검사는 36장 시험에서 따로 본다


def test_action_must_wire_every_rule_on_its_concept():
    assert with_action().actions                                  # 원래 정의는 통과한다
    with pytest.raises(ValidationError, match="R-07이\\(가\\) MaintenanceRequest에 적용되는데"):
        with_action(block=["R-10", "R-08"])                       # 규칙을 행동에 연결하지 않으면 멈춘다
    with pytest.raises(ValidationError, match="위반을 내지 않아"):
        with_action(block=["R-10", "R-08", "R-07", "R-04"], notify=[])  # 승인 필요는 막는 규칙이 될 수 없다


def test_action_writes_only_mapped_columns_and_fixes_actor():
    from ontology_core.action import input_schema
    with pytest.raises(ValidationError, match="쓸 수 있는 열이 아닙니다"):
        with_action(set={"requested_by": "$actor", "requested_at": "$now", "status": "OPEN", "approved_by": "$actor"})
    with pytest.raises(ValidationError, match="필수 관계 request_by"):
        with_action(set={"requested_at": "$now", "status": "OPEN"})
    o = load(level=5)
    props = input_schema(o, o.actions["CreateMaintenanceRequest"])["properties"]
    assert "requested_by" not in props and "asset_id" in props   # 요청자는 입력이 아니라 실행 환경이 채운다


def test_action_change_levels():
    old = load(level=5)
    a = old.actions["CreateMaintenanceRequest"]
    def level(**update):
        new = Ontology(**{**dict(old), "workflows": {}, "actions": {**old.actions, a.id: a.model_copy(update=update)}})
        return {lv for lv, key, _ in diff(old, new) if "(행동)" in key}
    assert level(statement="설명만 바꾼 정비 요청 등록 행동입니다.") == {"PATCH"}
    assert level(set={**a.set, "status": "APPROVED"}) == {"MAJOR"}   # 같은 입력의 결과(기록)가 달라진다


# ---------- 35장: 바꾸는 행동과 실행자 조건 ----------

def test_rule_must_be_listed_or_skipped_with_reason():
    o = load(level=5)
    a = o.actions["ApproveMaintenanceRequest"]
    skip = {k: v for k, v in a.skip.items() if k != "R-07"}   # R-07을 어디에도 두지 않는다
    with pytest.raises(ValidationError, match="block·notify·skip 어디에도 없습니다"):
        Ontology(**{**dict(o), "actions": {**o.actions, a.id: a.model_copy(update={"skip": skip})}})
    with pytest.raises(ValidationError, match="이유를 적어야"):
        Ontology(**{**dict(o), "actions": {**o.actions, a.id: a.model_copy(update={"skip": {**a.skip, "R-07": ""}})}})


def test_action_creates_or_updates_not_both():
    from ontology_core.model import Action
    a = load(level=5).actions["ApproveMaintenanceRequest"].model_dump()
    with pytest.raises(ValidationError, match="creates와 updates 중 하나만"):
        Action(**{**a, "creates": "MaintenanceRequest"})
    with pytest.raises(ValidationError, match="키 입력"):
        Action(**{**a, "key": None})


def test_actor_rules_only_in_action_context():
    from datetime import datetime
    o = load(level=5)
    rows = "SELECT * FROM sem.maintenance_request"
    without = {q[0] for q in build(o, "MaintenanceRequest", rows, datetime(2026, 11, 30))}
    with_actor = {q[0] for q in build(o, "MaintenanceRequest", rows, datetime(2026, 11, 30), actor="EMP-0018")}
    assert {"R-11", "R-12"} & without == set() and {"R-11", "R-12"} <= with_actor
    with pytest.raises(ValueError, match="실행자 ID 형식"):
        build(o, "MaintenanceRequest", rows, datetime(2026, 11, 30), actor="x' OR '1'='1")


# ---------- 36장: 흐름(상태 전이) ----------

def test_workflow_matches_action_state_conditions():
    o = load(level=5)
    assert o.workflows["MaintenanceRequestFlow"].transitions
    a = o.actions["ApproveMaintenanceRequest"]
    req = [r.model_copy(update={"condition": "t.status IN ('OPEN', 'APPROVED')"}) for r in a.requires]
    with pytest.raises(ValidationError, match="전이 전 상태"):     # 승인된 요청을 다시 승인할 수 있게 바꾸면 멈춘다
        Ontology(**{**dict(o), "actions": {**o.actions, a.id: a.model_copy(update={"requires": req})}})
    with pytest.raises(ValidationError, match="전이 뒤 상태"):      # 승인이 다른 상태로 바꾸면 멈춘다
        Ontology(**{**dict(o), "actions": {**o.actions, a.id: a.model_copy(update={"set": {"status": "DONE"}})}})


def test_workflow_requires_permission_rule_and_all_actions():
    o = load(level=5)
    a = o.actions["ApproveMaintenanceRequest"]
    skip = {**a.skip, "R-11": "권한 규칙을 빼 본다"}
    with pytest.raises(ValidationError, match="권한 규칙"):
        Ontology(**{**dict(o), "actions": {**o.actions, a.id: a.model_copy(update={"block": [], "skip": skip})}})
    w = o.workflows["MaintenanceRequestFlow"]
    fewer = w.model_copy(update={"transitions": [t for t in w.transitions if t.action != "RejectMaintenanceRequest"]})
    with pytest.raises(ValidationError, match="전이에 없습니다"):    # 흐름에 없는 행동은 둘 수 없다
        Ontology(**{**dict(o), "workflows": {w.id: fewer}})


def test_workflow_change_is_major():
    old = load(level=5)
    w = old.workflows["MaintenanceRequestFlow"]
    t = [x if x.action != "AddToMaintenanceRequest" else x.model_copy(update={"from_": ["OPEN"]}) for x in w.transitions]
    a = old.actions["AddToMaintenanceRequest"]
    req = [r.model_copy(update={"condition": "t.status = 'OPEN'"}) for r in a.requires]
    new = Ontology(**{**dict(old), "workflows": {w.id: w.model_copy(update={"transitions": t})},
                      "actions": {**old.actions, a.id: a.model_copy(update={"requires": req})}})
    levels = {lv for lv, key, _ in diff(old, new)}
    assert levels == {"MAJOR"}


def test_every_field_is_classified():
    # 분류표에 없는 필드는 diff가 보지 않는다. 39장에 더한 rename이 빠져 버전을 올리지 않은 변경이 통과했다 (40장)
    assert coverage() == []


def test_source_rename_is_minor():
    o = load(level=5)
    m = o.concept_maps["MaintenanceOrder"].model_copy(update={"rename": {}})
    old = Ontology(**{**dict(o), "concept_maps": {**o.concept_maps, m.concept: m}})
    new = Ontology(**{**dict(o), "concept_maps": {**o.concept_maps,
                                                    m.concept: m.model_copy(update={"rename": {"cost_krw": "cost_amount"}})}})
    assert [lv for lv, _, _ in diff(old, new)] == ["MINOR"]
