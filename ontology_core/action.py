"""행동: 행동 정의(actions/*.yaml)대로 입력을 확인하고 규칙을 판정한 뒤 기록한다 (32장, 35장).

    python -m ontology_core.action --list
    python -m ontology_core.action CreateMaintenanceRequest --actor EMP-0027 \
        --params '{"asset_id": "EQ-000412", "reason": "소음", "estimated_cost_krw": 1200000}'           # 판정만
    python -m ontology_core.action CreateMaintenanceRequest --actor EMP-0014 --params '{...}' --commit  # 기록까지
    python -m ontology_core.action ApproveMaintenanceRequest --actor EMP-0018 \
        --params '{"request_id": "RQ-0006"}' --validate                                                # 검증 응답

실행 순서
    1 입력     정의에 없는 입력은 거절한다. concept 입력은 그 개념에 있는 키인지 DB에서 확인한다
    2 채우기   set의 값($actor 실행자, $now 실행 시각)을 넣는다. 에이전트가 인자로 바꿀 수 없다
    3 전제     바꾸는 행동(updates)은 바꾸기 전 기록이 requires를 만족해야 한다 (상태 전이)
    4 판정     만들 기록, 또는 바꾼 뒤의 기록 하나를 규칙 엔진으로 판정한다. 실행자 조건이 있는 규칙도 판정한다
    5 결과     전제나 block 규칙을 어기면 기록하지 않는다. notify 규칙의 결과는 기록하고 알린다
검증만 하는 호출(commit=False)은 1~4까지 하고 조건별·입력별 결과를 돌려준다 (33-2의 검증 응답 모양).
conn을 주지 않으면 단계마다 따로 연결해 판정과 기록이 다른 트랜잭션이 된다(32·35장).
36장의 거버넌스 실행기(ontology_core.governance)는 conn 하나로 잠금, 판정, 기록, 감사 기록을 한 트랜잭션에 묶는다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime

from ontology_core.loader import load
from ontology_core.model import Action, Ontology
from ontology_core.rule import Finding, evaluate
from ontology_core.semantic import SCHEMA, view_name

KEY_PREFIX = "AG-"   # 에이전트·도구가 만든 기록. 원래 데이터(RQ-xxxx)와 구분하고 실습 뒤 지울 수 있게 한다


@dataclass
class Result:
    action: str
    status: str                      # done 기록함, allowed 검증 통과(기록 안 함), blocked 막음, invalid 입력 오류
    record: dict                     # 만드는 행동은 만들 기록, 바꾸는 행동은 바꿀 열과 값
    key: str | None = None
    findings: list[Finding] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)
    param_errors: dict[str, str] = field(default_factory=dict)
    unmet: list[str] = field(default_factory=list)       # 만족하지 않은 전제 조건 (바꾸는 행동)
    before: dict | None = None                            # 바꾸기 전 기록 (바꾸는 행동)


@contextmanager
def use(conn=None):
    """주어진 연결을 쓰거나, 없으면 새로 연결한다(끝날 때 커밋)."""
    if conn is not None:
        yield conn
        return
    from common.database.db import connect
    with connect() as c:
        yield c


def tool_name(a: Action) -> str:
    """CreateMaintenanceRequest → create_maintenance_request"""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", a.id).lower()


def find_action(onto: Ontology, term: str) -> Action:
    from ontology_core.model import normalize
    for a in onto.actions.values():
        if normalize(term) in [normalize(x) for x in (a.id, tool_name(a), a.name, *a.synonyms)]:
            return a
    raise ValueError(f"'{term}' 행동이 없습니다. 정의된 행동: {', '.join(onto.actions)}")


def prepare(onto: Ontology, a: Action, params: dict, actor: str, now: datetime) -> tuple[dict, list[str]]:
    """입력을 확인하고 set 값을 채운 기록 하나를 만든다. 오류는 (목록)으로 돌려준다."""
    record, errors = _prepare(onto, a, params, actor, now)
    return record, list(errors.values())


def _prepare(onto: Ontology, a: Action, params: dict, actor: str, now: datetime,
             conn=None) -> tuple[dict, dict[str, str]]:
    errors, record = {}, {}
    known = {p.name: p for p in a.parameters}
    for k in params:
        if k not in known:
            errors[k] = f"{k}은(는) 이 행동의 입력이 아닙니다 (입력: {', '.join(known)})"
    with use(conn) as c, c.cursor() as cur:
        for p in a.parameters:
            v = params.get(p.name)
            if v is None or v == "":
                if p.required:
                    errors[p.name] = f"{p.name}이(가) 없습니다 ({p.description})"
                continue
            if p.type == "integer":
                if isinstance(v, bool) or not isinstance(v, int):
                    errors[p.name] = f"{p.name}은(는) 정수여야 합니다: {v!r}"
                    continue
                if p.min is not None and v < p.min:
                    errors[p.name] = f"{p.name}은(는) {p.min} 이상이어야 합니다: {v}"
                    continue
            if p.concept:
                key = onto.base_table(p.concept).key
                cur.execute(f"SELECT 1 FROM {SCHEMA}.{view_name(p.concept)} WHERE {key} = %s", (str(v),))
                if cur.fetchone() is None:
                    c = onto.concepts[p.concept]
                    errors[p.name] = f"{p.name} {v}은(는) {c.name}({p.concept})에 없습니다 ({p.description})"
                    continue
            record[p.name] = v
    fills = {"$actor": actor, "$now": f"{now:%Y-%m-%d %H:%M:%S}"}
    for k, v in a.set.items():
        record[k] = fills.get(v, v)
    return record, errors


def _current(onto: Ontology, a: Action, key: str, conn=None) -> tuple[dict | None, list[str]]:
    """바꾸기 전 기록과 만족하지 않은 전제 조건."""
    kcol = onto.base_table(a.updates).key
    conds = [f"COALESCE(({r.condition}), FALSE)" for r in a.requires] or ["TRUE"]
    with use(conn) as c, c.cursor() as cur:
        cur.execute(f"SELECT t.*, {', '.join(conds)} FROM {SCHEMA}.{view_name(a.updates)} t WHERE t.{kcol} = %s", (key,))
        row = cur.fetchone()
        if row is None:
            return None, []
        names = [d.name for d in cur.description][:len(row) - len(conds)]
    before = dict(zip(names, row[:len(names)]))
    unmet = [r.message for r, ok in zip(a.requires, row[len(names):]) if not ok]
    return before, unmet


def _merge(a: Action, before: dict, record: dict, actor: str, now: datetime) -> dict:
    """바꾼 뒤의 기록. append 입력은 기존 값 뒤에 누가·언제 덧붙였는지와 함께 붙인다."""
    after = dict(before)
    appends = {p.name for p in a.parameters if p.apply == "append"}
    for k, v in record.items():
        if k in appends:
            stamp = f"[{a.name} {now:%Y-%m-%d %H:%M} {actor}]"
            after[k] = f"{before.get(k) or ''}\n{stamp} {v}".strip()
        else:
            after[k] = v
    return after


def execute(onto: Ontology, action: str, params: dict, actor: str, now: datetime, commit: bool = True,
            conn=None) -> Result:
    a = find_action(onto, action)
    record, perrs = _prepare(onto, a, params, actor, now, conn)
    if perrs:
        return Result(a.id, "invalid", record, errors=list(perrs.values()), param_errors=perrs)
    before = None
    row = record
    if a.updates:
        before, unmet = _current(onto, a, str(params[a.key]), conn)
        if before is None:  # _prepare가 키를 확인했으므로 동시에 지워진 경우만 여기 온다
            return Result(a.id, "invalid", record, errors=[f"{a.key} {params[a.key]}이(가) 없습니다"])
        record = {k: v for k, v in record.items() if k != a.key}
        row = _merge(a, before, record, actor, now)
        if unmet:
            return Result(a.id, "blocked", record, key=str(params[a.key]), unmet=unmet, before=before)
    found, checked = evaluate(onto, a.target, now, new=row, actor=actor, conn=conn)
    found = [f for f in found if f.rule in a.block + a.notify]
    checked = [c for c in checked if c.split(" ")[0] in a.block + a.notify]
    blocking = [f for f in found if f.rule in a.block and f.outcome == "violation"]
    key = str(params[a.key]) if a.updates else None
    if blocking:
        return Result(a.id, "blocked", record, key, found, checked=checked, before=before)
    if commit:
        key = insert(onto, a, record, conn) if a.creates else update(onto, a, key, {k: row[k] for k in record}, conn)
    return Result(a.id, "done" if commit else "allowed", record, key, found, checked=checked, before=before)


def insert(onto: Ontology, a: Action, record: dict, conn=None) -> str:
    m = onto.base_table(a.creates)
    cols = onto.writable(a.creates)
    key = f"{KEY_PREFIX}{uuid.uuid4().hex[:6].upper()}"
    names = [m.key, *(cols[k] for k in record)]
    sql = f"INSERT INTO {m.table} ({', '.join(names)}) VALUES ({', '.join(['%s'] * len(names))})"
    with use(conn) as c, c.cursor() as cur:
        cur.execute(sql, (key, *record.values()))
    return key


def update(onto: Ontology, a: Action, key: str, changes: dict, conn=None) -> str:
    m = onto.base_table(a.updates)
    cols = onto.writable(a.updates)
    sets = ", ".join(f"{cols[k]} = %s" for k in changes)
    with use(conn) as c, c.cursor() as cur:
        cur.execute(f"UPDATE {m.table} SET {sets} WHERE {m.key} = %s", (*changes.values(), key))
    return key


# ---------- 검증 응답 (33-2의 ValidateActionResponseV2 모양) ----------

def validation(onto: Ontology, res: Result) -> dict:
    """전체 결과, 조건별 결과와 실패 메시지, 입력별 결과. 알리는 규칙은 notices에 따로 둔다
    (공개 응답 모델에는 자리가 없던 것, 33-3)."""
    a = onto.actions[res.action]
    criteria = []
    if a.updates:
        for r in a.requires:
            ok = r.message not in res.unmet
            criteria.append({"id": "전제", "result": "VALID" if ok else "INVALID", "message": None if ok else r.message})
    judged = res.status not in ("invalid",) and not res.unmet
    for rid in a.block:
        hits = [f for f in res.findings if f.rule == rid and f.outcome == "violation"]
        if not judged:
            criteria.append({"id": rid, "result": "NOT_EVALUATED", "message": None})
            continue
        criteria.append({"id": rid, "result": "INVALID" if hits else "VALID",
                         "message": (hits[0].message + (f" ({hits[0].detail})" if hits[0].detail else "")) if hits else None})
    params = {p.name: {"result": "INVALID" if p.name in res.param_errors else "VALID",
                       "message": res.param_errors.get(p.name), "required": p.required} for p in a.parameters}
    notices = [f"{f.rule} {onto.rules[f.rule].name}: {f.message}" for f in res.findings if f.rule in a.notify]
    ok = res.status in ("allowed", "done")
    return {"action": a.id, "result": "VALID" if ok else "INVALID", "submission_criteria": criteria,
            "parameters": params, "notices": notices}


def render_validation(onto: Ontology, res: Result) -> str:
    v = validation(onto, res)
    a = onto.actions[res.action]
    lines = [f"{a.name} 검증: {'실행할 수 있음' if v['result'] == 'VALID' else '실행할 수 없음'} (기록하지 않음)"]
    for c in v["submission_criteria"]:
        mark = {"VALID": "통과", "INVALID": "실패", "NOT_EVALUATED": "판정 안 함"}[c["result"]]
        lines.append(f"- 조건 {c['id']}: {mark}" + (f" — {c['message']}" if c["message"] else ""))
    for name, p in v["parameters"].items():
        if p["result"] == "INVALID":
            lines.append(f"- 입력 {name}: 실패 — {p['message']}")
    for n in v["notices"]:
        lines.append(f"- 알림 {n}")
    return "\n".join(lines)


# ---------- 에이전트·사람이 읽는 글 ----------

def render(onto: Ontology, res: Result) -> str:
    a = onto.actions[res.action]
    if res.status == "invalid":
        return f"{a.name}: 하지 않았습니다. 입력 오류\n" + "\n".join(f"- {e}" for e in res.errors)
    lines = []
    if res.unmet:
        lines.append(f"{a.name}: 하지 않았습니다. 전제 조건을 만족하지 않습니다 (현재 상태 {res.before.get('status')})")
        lines += [f"- {m}" for m in res.unmet]
        return "\n".join(lines)
    if res.status == "blocked":
        lines.append(f"{a.name}: 하지 않았습니다. 규칙 위반으로 막혔습니다 (판정한 규칙: {', '.join(res.checked)})")
    elif res.status == "allowed":
        lines.append(f"{a.name}: 규칙을 모두 통과해 실행할 수 있습니다 (기록하지 않음, 판정한 규칙: {', '.join(res.checked)})")
    else:
        lines.append(f"{a.name}: {res.key} 기록 완료 (판정한 규칙: {', '.join(res.checked)})")
    if a.creates:
        shown = {k: v for k, v in res.record.items() if k in ("asset_id", "requested_by", "estimated_cost_krw")}
        lines.append("기록 내용: " + ", ".join(f"{k}={v}" for k, v in shown.items()))
    else:
        label = "바꾸려던 내용" if res.status == "blocked" else "대상"
        lines.append(f"{label} {res.key}: " + ", ".join(f"{k} {res.before.get(k)} → {v}" if k != "reason" else f"{k}에 덧붙임 '{v}'"
                                                   for k, v in res.record.items()))
    for f in res.findings:
        tag = "막음" if f.rule in a.block and f.outcome == "violation" else "알림"
        lines.append(f"- [{tag}] {f.rule} {onto.rules[f.rule].name} v{f.version} — {f.message}"
                     + (f" ({f.detail})" if f.detail else ""))
    return "\n".join(lines)


def describe(onto: Ontology, a: Action) -> str:
    """도구 설명. 정의에서 만들므로 규칙을 고치면 설명도 함께 바뀐다."""
    blocks = ", ".join(f"{r} {onto.rules[r].name}" for r in a.block)
    notes = ", ".join(f"{r} {onto.rules[r].name}" for r in a.notify)
    text = f"{a.name}: {a.statement} 실행할 때 규칙을 직접 판정해, 다음 규칙을 어기면 기록하지 않고 이유를 돌려준다: {blocks}."
    if a.requires:
        text = text.replace(" 실행할 때", " 바꾸기 전 상태 조건: " + "; ".join(r.message for r in a.requires) + ". 실행할 때")
    return text + (f" 다음 규칙은 기록한 뒤 알린다: {notes}." if notes else "")


def input_schema(onto: Ontology, a: Action) -> dict:
    """행동 입력의 JSON Schema. 에이전트 도구와 MCP 도구가 같은 것을 쓴다."""
    props = {p.name: {"type": "integer" if p.type == "integer" else "string", "description": p.description}
             for p in a.parameters}
    return {"type": "object", "properties": props, "required": [p.name for p in a.parameters if p.required]}


def index(onto: Ontology) -> str:
    lines = []
    for a in onto.actions.values():
        what = f"만드는 기록 {a.creates}" if a.creates else f"바꾸는 기록 {a.updates}"
        lines.append(f"{a.id} ({tool_name(a)}) {a.name} — {what}, 막는 규칙 {a.block}, 알리는 규칙 {a.notify}"
                     + (f", 판정하지 않는 규칙 {list(a.skip)}" if a.skip else ""))
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="행동 정의대로 판정하고 실행한다")
    ap.add_argument("action", nargs="?")
    ap.add_argument("--actor", help="실행자 직원 ID (요청자로 기록된다)")
    ap.add_argument("--params", default="{}", help="입력 JSON")
    ap.add_argument("--now", default="2026-11-30 23:00:00", help="실행 시각")
    ap.add_argument("--commit", action="store_true", help="판정을 통과하면 실제로 기록한다")
    ap.add_argument("--validate", action="store_true", help="검증 응답(조건별·입력별 결과)을 JSON으로 출력")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    onto = load(level=5)
    if args.list or not args.action:
        print(index(onto))
        return 0
    if not args.actor:
        ap.error("--actor가 필요합니다")
    res = execute(onto, args.action, json.loads(args.params), args.actor,
                  datetime.fromisoformat(args.now), commit=args.commit and not args.validate)
    if args.validate:
        print(json.dumps(validation(onto, res), ensure_ascii=False, indent=2))
    else:
        print(render(onto, res))
    return 0 if res.status in ("done", "allowed") else 1


if __name__ == "__main__":
    sys.exit(main())
