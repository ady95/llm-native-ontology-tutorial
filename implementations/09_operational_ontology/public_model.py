"""ontology_core 정의를 팔란티어 공개 Ontology API 모델로 옮겨 본다 — 33장.

공개 Python SDK(foundry-platform-sdk, Apache-2.0)에 들어 있는 Ontology API v2 모델로 정의를 내보내고,
무엇이 그대로 옮겨지고 무엇이 빠지는지 센다. Foundry 계정이나 서버에 접속하지 않는다.
모델 검증은 SDK의 Pydantic 모델이 한다. SDK 모델은 모르는 필드를 허용(extra=allow)하므로, 이 스크립트가
모르는 필드를 넣지 않았는지는 따로 확인한다.

    pip install -e ".[foundry]"
    python implementations/09_operational_ontology/public_model.py                 # 요약
    python implementations/09_operational_ontology/public_model.py --out x.json    # 내보낸 메타데이터 저장
    python implementations/09_operational_ontology/public_model.py --validate      # 행동 판정 결과를 검증 응답 모양으로

열의 자료형은 DB의 의미 계층 뷰(sem)에서 읽는다. 그래서 DB가 떠 있어야 한다.
여기서 rid는 형식만 맞춘 가짜 값이다(ri.tutorial.*). 실제 Foundry 리소스가 아니다.
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

from foundry_sdk.v2.ontologies import models as M
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common.database.db import connect  # noqa: E402
from ontology_core.action import describe, execute  # noqa: E402
from ontology_core.loader import load  # noqa: E402
from ontology_core.model import Ontology  # noqa: E402
from ontology_core.semantic import SCHEMA, view_name  # noqa: E402

PG_TYPES = {"text": "string", "character varying": "string", "character": "string", "integer": "integer",
            "smallint": "short", "bigint": "long", "numeric": "double", "double precision": "double", "real": "float",
            "boolean": "boolean", "date": "date", "timestamp without time zone": "timestamp",
            "timestamp with time zone": "timestamp"}
SIDE = {"N:1": ("ONE", "MANY"), "1:N": ("MANY", "ONE"), "1:1": ("ONE", "ONE"), "N:M": ("MANY", "MANY")}


def camel(snake: str) -> str:
    head, *rest = snake.split("_")
    return head + "".join(w.title() for w in rest)


def rid(kind: str, name: str) -> str:
    return f"ri.tutorial.main.{kind}.{name}"


def columns(onto: Ontology) -> dict[str, dict[str, str]]:
    """개념 → {열: 자료형}. 의미 계층 뷰에서 읽는다."""
    out: dict[str, dict[str, str]] = {}
    with connect() as conn, conn.cursor() as cur:
        for cid in onto.concept_maps:
            cur.execute("SELECT column_name, data_type FROM information_schema.columns "
                        "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position", (SCHEMA, view_name(cid)))
            out[cid] = dict(cur.fetchall())
    return out


def export(onto: Ontology, cols: dict[str, dict[str, str]]) -> tuple[dict, Counter, list[str]]:
    """OntologyFullMetadata 모양의 dict, 옮긴 것 개수, 옮기지 못한 것 목록."""
    moved, lost = Counter(), []
    objects = {}
    for cid, c in onto.concepts.items():
        base = onto.base_table(cid)
        if cid not in onto.concept_maps or not base or not cols.get(cid):
            lost.append(f"개념 {cid}: 데이터 매핑이 없어 객체 유형이 되지 못함 (정의 문장만 있음)")
            continue
        m = onto.concept_maps[cid]
        props = {col: {"dataType": {"type": PG_TYPES.get(t, "string")}, "rid": rid("property", f"{cid}.{col}"),
                       "status": {"type": "active"}}
                 for col, t in cols[cid].items()}
        objects[cid] = {"objectType": {
            "apiName": cid, "displayName": c.name, "pluralDisplayName": c.name, "description": c.definition,
            "status": "ACTIVE" if c.status == "active" else "DEPRECATED",
            "icon": {"type": "blueprint", "name": "cube", "color": "#4C90F0"},
            "primaryKey": base.key, "titleProperty": m.label or base.key,
            "properties": props, "rid": rid("object-type", cid), "aliases": c.synonyms},
            "linkTypes": [], "implementsInterfaces": [], "implementsInterfaces2": {}, "sharedPropertyTypeMapping": {}}
        moved["객체 유형"] += 1
        moved["속성"] += len(props)
        if c.parent:
            lost.append(f"개념 {cid}: 상위 개념 {c.parent}와의 관계(하위 개념)는 객체 유형에 없음. 인터페이스로 바꿀 후보")
        if c.not_to_confuse:
            lost.append(f"개념 {cid}: 헷갈리기 쉬운 개념 {len(c.not_to_confuse)}개는 담을 필드가 없음 (설명에 합쳐야 함)")
        if m.filter:
            lost.append(f"개념 {cid}: 개체가 되는 행의 조건(filter)은 객체 유형에 없음. 원천 데이터셋을 나눠야 함")

    for rel_id, r in onto.relationships.items():
        rm = onto.relationship_maps.get(rel_id)
        if not rm or r.source not in objects or r.target not in objects:
            lost.append(f"관계 {rel_id}: 매핑이 없거나 양쪽 객체 유형이 없어 링크 유형이 되지 못함")
            continue
        fwd, back = SIDE[r.cardinality]
        fk = rm.column  # 속성 API 이름은 열 이름을 그대로 쓴다
        objects[r.source]["linkTypes"].append({
            "apiName": camel(rel_id), "displayName": r.name, "status": "ACTIVE", "objectTypeApiName": r.target,
            "cardinality": fwd, "foreignKeyPropertyApiName": fk if rm.column and fwd == "ONE" else None,
            "linkTypeRid": rid("link-type", rel_id)})
        objects[r.target]["linkTypes"].append({
            "apiName": camel(rel_id) + "Inverse", "displayName": r.inverse or r.name, "status": "ACTIVE",
            "objectTypeApiName": r.source, "cardinality": back, "linkTypeRid": rid("link-type", rel_id)})
        moved["링크 유형"] += 1
        if not rm.column:
            lost.append(f"관계 {rel_id}: SQL로 잇는 관계라 외래 키 속성이 없음. 조인 테이블 데이터셋이나 중간 객체가 필요")
        if rm.required:
            lost.append(f"관계 {rel_id}: 필수(최소 1개) 조건은 링크 유형에 없음")
        if rm.evidence:
            lost.append(f"관계 {rel_id}: 다른 출처와의 대조(evidence)는 링크 유형에 없음")

    queries = {}
    for mid, mt in onto.metrics.items():
        params = {"period": {"description": "기간 (예: 2026-11)", "dataType": {"type": "string"}, "required": True},
                  "by": {"description": "차원 (" + ", ".join(mt.dimensions) + ")", "dataType": {"type": "string"},
                         "required": False}}
        queries[camel(mid[0].lower() + mid[1:])] = {
            "apiName": camel(mid[0].lower() + mid[1:]), "description": f"{mt.name}: {mt.definition}",
            "displayName": mt.name, "parameters": params, "output": {"type": "double"},
            "rid": rid("query", mid), "version": f"{len(mt.versions)}.0.0", "typeReferences": {}}
        moved["쿼리 함수(지표)"] += 1
        lost.append(f"지표 {mid}: 산식·기간 기준·규정 버전 {len(mt.versions)}개·보고서 대조는 함수 코드 안으로 들어감 (메타데이터에는 이름과 입력만)")

    actions, full = {}, {}
    for aid, a in onto.actions.items():
        if a.updates:  # 33장은 만드는 행동만 옮긴다. 35장의 바꾸는 행동은 내보내지 않는다
            continue
        api = "-".join(w.lower() for w in _split(aid))
        params = {}
        for p in a.parameters:
            dt = ({"type": "object", "objectApiName": p.concept, "objectTypeApiName": p.concept} if p.concept
                  else {"type": "integer" if p.type == "integer" else "string"})
            params[p.name] = {"displayName": p.name, "description": p.description, "dataType": dt, "required": True}
            if p.min is not None:
                lost.append(f"행동 {aid}: 입력 {p.name}의 최솟값 {p.min}은 공개 메타데이터에 없음 (검증 응답의 범위 제약으로만 보임)")
        args = {p.name: {"type": "parameterId", "parameterId": p.name} for p in a.parameters}
        for col, val in a.set.items():
            args[col] = ({"type": "currentUser"} if val == "$actor" else {"type": "currentTime"} if val == "$now"
                         else {"type": "staticValue", "value": val})
        key = onto.base_table(a.creates).key
        args[key] = {"type": "uniqueIdentifier"}
        action = {"apiName": api, "description": a.statement, "displayName": a.name, "status": "ACTIVE",
                  "parameters": params, "rid": rid("action-type", aid),
                  "operations": [{"type": "createObject", "objectTypeApiName": a.creates}],
                  "toolDescription": describe(onto, a)}
        actions[api] = action
        full[api] = {"actionType": action, "fullLogicRules": [
            {"type": "createObject", "objectTypeApiName": a.creates, "propertyArguments": args,
             "structPropertyArguments": {}}]}
        moved["행동 유형"] += 1
        moved["행동 입력"] += len(params)
        lost.append(f"행동 {aid}: 막는 규칙 {', '.join(a.block)}는 제출 조건(submission criteria)에 해당하나 공개 메타데이터에 없음")
        if a.notify:
            lost.append(f"행동 {aid}: 알리는 규칙 {', '.join(a.notify)}는 제출 조건이 아님. 부수 효과(알림)나 함수로 옮겨야 함")

    for rule_id, rl in onto.rules.items():
        used = any(rule_id in a.block + a.notify for a in onto.actions.values())
        lost.append(f"규칙 {rule_id}: 독립된 유형이 없음 (조건 {len(rl.checks)}개, 버전 {len(rl.versions)}개, "
                    f"경계값 예제 {sum(len(c.examples) for c in rl.checks)}개)" + (" — 행동에 연결됨" if used else ""))
    lost.append(f"온톨로지 버전 {onto.manifest.version}: 버전 필드는 UUID 형식이라 의미 있는 버전 번호를 담지 못함")
    for cm in onto.code_maps:
        lost.append(f"코드 대응표 {cm}: 대응하는 유형이 없음 (값 유형이나 객체 유형으로 옮길 후보)")

    meta = {"ontology": {"apiName": "manufacturing", "displayName": "제조 온톨로지 (튜토리얼)",
                         "description": onto.manifest.description, "rid": rid("ontology", "manufacturing"),
                         "defaultBranchOntologyVersion": str(uuid.uuid5(uuid.NAMESPACE_URL, onto.manifest.version))},
            "objectTypes": objects, "actionTypes": actions, "actionTypesFullMetadata": full,
            "queryTypes": queries, "interfaceTypes": {}, "sharedPropertyTypes": {}, "valueTypes": {}}
    return meta, moved, lost


def _split(pascal: str) -> list[str]:
    out, cur = [], ""
    for ch in pascal:
        if ch.isupper() and cur:
            out.append(cur)
            cur = ""
        cur += ch
    return out + [cur]


def extras(obj, path="") -> list[str]:
    """SDK 모델이 모르는 필드(extra)로 들어간 것을 찾는다."""
    found = []
    if isinstance(obj, BaseModel):
        for k in (obj.model_extra or {}):
            found.append(f"{path}.{k}")
        for name in type(obj).model_fields:
            found += extras(getattr(obj, name), f"{path}.{name}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            found += extras(v, f"{path}[{k}]")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            found += extras(v, f"{path}[{i}]")
    return found


CASES = [  # 32-1의 실행 예와 같은 입력
    ("EMP-0014", {"asset_id": "EQ-000305", "reason": "용접 불량 증가", "estimated_cost_krw": 1200000}),
    ("EMP-0027", {"asset_id": "EQ-000412", "reason": "용접 불량 증가", "estimated_cost_krw": 1200000}),
    ("EMP-0014", {"asset_id": "EQ-000107", "reason": "예방정비", "estimated_cost_krw": 600000}),
    ("EMP-0014", {"asset_id": "EQ-000102", "reason": "스핀들 소음", "estimated_cost_krw": 3500000}),
]


def validate_response(onto: Ontology, aid: str, actor: str, params: dict, now: datetime) -> dict:
    """실행 엔진의 판정(기록하지 않음)을 공개 API의 검증 응답(ValidateActionResponseV2) 모양으로 옮긴다."""
    a = onto.actions[aid]
    res = execute(onto, aid, params, actor, now, commit=False)
    hit = {f.rule: f for f in res.findings if f.outcome == "violation"}
    criteria = [{"result": "INVALID" if r in hit else "VALID",
                 "configuredFailureMessage": f"{r} {onto.rules[r].name}: {hit[r].message}" if r in hit else None}
                for r in a.block]
    bad = " ".join(res.errors)
    pars = {p.name: {"result": "INVALID" if p.name in bad else "VALID", "evaluatedConstraints": [], "required": True}
            for p in a.parameters}
    ok = res.status in ("allowed", "done")
    body = {"result": "VALID" if ok else "INVALID", "submissionCriteria": criteria, "parameters": pars}
    M.ValidateActionResponseV2.model_validate(body)
    notes = [f"{f.rule} {f.outcome}: {f.message}" for f in res.findings if f.rule in a.notify]
    return {"actor": actor, "params": params, "status": res.status, "response": body, "notify": notes}


def main() -> int:
    ap = argparse.ArgumentParser(description="ontology_core 정의를 공개 Ontology API 모델로 옮겨 본다")
    ap.add_argument("--out", help="내보낸 메타데이터(JSON)를 저장할 경로")
    ap.add_argument("--validate", action="store_true", help="행동 판정 결과를 검증 응답 모양으로 출력")
    ap.add_argument("--now", default="2026-11-30 23:00:00")
    args = ap.parse_args()
    onto = load(level=5)
    meta, moved, lost = export(onto, columns(onto))
    model = M.OntologyFullMetadata.model_validate(meta)
    extra = extras(model)
    print(f"OntologyFullMetadata 검증: 통과 (모르는 필드 {len(extra)}개)")
    for e in extra:
        print("  모르는 필드:", e)
    print("옮긴 것: " + ", ".join(f"{k} {v}" for k, v in moved.items()))
    kinds = Counter(x.split(" ")[0] for x in lost)
    print(f"옮기지 못한 것 {len(lost)}건: " + ", ".join(f"{k} {v}" for k, v in kinds.items()))
    for x in lost:
        print("  -", x)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print("저장:", args.out)
    if args.validate:
        now = datetime.fromisoformat(args.now)
        for actor, params in CASES:
            r = validate_response(onto, "CreateMaintenanceRequest", actor, params, now)
            print(json.dumps(r, ensure_ascii=False))
    return 1 if extra else 0


if __name__ == "__main__":
    sys.exit(main())
