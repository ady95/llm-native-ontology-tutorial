"""MVO-5 행동: 행동 정의(actions/*.yaml)대로 입력을 확인하고 규칙을 판정한 뒤 기록한다 (32장).

    python -m ontology_core.action --list
    python -m ontology_core.action CreateMaintenanceRequest --actor EMP-0027 \
        --params '{"asset_id": "EQ-000412", "reason": "소음", "estimated_cost_krw": 1200000}'           # 판정만
    python -m ontology_core.action CreateMaintenanceRequest --actor EMP-0014 --params '{...}' --commit  # 기록까지

실행 순서
    1 입력     정의에 없는 입력은 거절한다. concept 입력은 그 개념에 있는 키인지 DB에서 확인한다
    2 채우기   set의 값($actor 실행자, $now 실행 시각)을 넣는다. 에이전트가 인자로 바꿀 수 없다
    3 판정     만들 기록 하나를 31장의 규칙 엔진으로 판정한다
    4 결과     block 규칙 위반이 하나라도 있으면 기록하지 않는다. notify 규칙의 결과는 기록하고 알린다
판정과 기록은 같은 트랜잭션에서 하지 않는다. 동시에 두 요청이 들어오는 경우는 36장에서 다룬다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import uuid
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
    status: str                      # done 기록함, blocked 규칙 위반으로 막음, invalid 입력 오류
    record: dict
    key: str | None = None
    findings: list[Finding] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)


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
    """입력을 확인하고 set 값을 채운 기록 하나를 만든다."""
    from common.database.db import connect
    errors, record = [], {}
    known = {p.name: p for p in a.parameters}
    for k in params:
        if k not in known:
            errors.append(f"{k}은(는) 이 행동의 입력이 아닙니다 (입력: {', '.join(known)})")
    with connect() as conn, conn.cursor() as cur:
        for p in a.parameters:
            v = params.get(p.name)
            if v is None or v == "":
                errors.append(f"{p.name}이(가) 없습니다 ({p.description})")
                continue
            if p.type == "integer":
                if isinstance(v, bool) or not isinstance(v, int):
                    errors.append(f"{p.name}은(는) 정수여야 합니다: {v!r}")
                    continue
                if p.min is not None and v < p.min:
                    errors.append(f"{p.name}은(는) {p.min} 이상이어야 합니다: {v}")
                    continue
            if p.concept:
                key = onto.base_table(p.concept).key
                cur.execute(f"SELECT 1 FROM {SCHEMA}.{view_name(p.concept)} WHERE {key} = %s", (str(v),))
                if cur.fetchone() is None:
                    c = onto.concepts[p.concept]
                    errors.append(f"{p.name} {v}은(는) {c.name}({p.concept})에 없습니다 ({p.description})")
                    continue
            record[p.name] = v
    fills = {"$actor": actor, "$now": f"{now:%Y-%m-%d %H:%M:%S}"}
    for k, v in a.set.items():
        record[k] = fills.get(v, v)
    return record, errors


def execute(onto: Ontology, action: str, params: dict, actor: str, now: datetime, commit: bool = True) -> Result:
    a = find_action(onto, action)
    record, errors = prepare(onto, a, params, actor, now)
    if errors:
        return Result(a.id, "invalid", record, errors=errors)
    found, checked = evaluate(onto, a.creates, now, new=record)
    found = [f for f in found if f.rule in a.block + a.notify]
    blocking = [f for f in found if f.rule in a.block and f.outcome == "violation"]
    if blocking:
        return Result(a.id, "blocked", record, findings=found, checked=checked)
    key = None
    if commit:
        key = insert(onto, a, record)
    return Result(a.id, "done" if commit else "allowed", record, key, found, checked=checked)


def insert(onto: Ontology, a: Action, record: dict) -> str:
    from common.database.db import connect
    m = onto.base_table(a.creates)
    cols = onto.writable(a.creates)
    key = f"{KEY_PREFIX}{uuid.uuid4().hex[:6].upper()}"
    names = [m.key, *(cols[k] for k in record)]
    sql = f"INSERT INTO {m.table} ({', '.join(names)}) VALUES ({', '.join(['%s'] * len(names))})"
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql, (key, *record.values()))
        conn.commit()
    return key


def render(onto: Ontology, res: Result) -> str:
    a = onto.actions[res.action]
    if res.status == "invalid":
        return f"{a.name}: 하지 않았습니다. 입력 오류\n" + "\n".join(f"- {e}" for e in res.errors)
    lines = []
    if res.status == "blocked":
        lines.append(f"{a.name}: 하지 않았습니다. 규칙 위반으로 막혔습니다 (판정한 규칙: {', '.join(res.checked)})")
    elif res.status == "allowed":
        lines.append(f"{a.name}: 규칙을 모두 통과해 실행할 수 있습니다 (기록하지 않음, 판정한 규칙: {', '.join(res.checked)})")
    else:
        lines.append(f"{a.name}: {res.key} 기록 완료 (판정한 규칙: {', '.join(res.checked)})")
    shown = {k: v for k, v in res.record.items() if k in ("asset_id", "requested_by", "estimated_cost_krw")}
    lines.append("기록 내용: " + ", ".join(f"{k}={v}" for k, v in shown.items()))
    for f in res.findings:
        tag = "막음" if f.rule in a.block and f.outcome == "violation" else "알림"
        lines.append(f"- [{tag}] {f.rule} {onto.rules[f.rule].name} v{f.version} — {f.message}"
                     + (f" ({f.detail})" if f.detail else ""))
    return "\n".join(lines)


def describe(onto: Ontology, a: Action) -> str:
    """도구 설명. 정의에서 만들므로 규칙을 고치면 설명도 함께 바뀐다."""
    blocks = ", ".join(f"{r} {onto.rules[r].name}" for r in a.block)
    notes = ", ".join(f"{r} {onto.rules[r].name}" for r in a.notify)
    return (f"{a.name}: {a.statement} 실행할 때 규칙을 직접 판정해, 다음 규칙을 어기면 기록하지 않고 이유를 돌려준다: "
            f"{blocks}. 다음 규칙은 기록한 뒤 알린다: {notes}.")


def input_schema(onto: Ontology, a: Action) -> dict:
    """행동 입력의 JSON Schema. 에이전트 도구와 MCP 도구가 같은 것을 쓴다."""
    props = {p.name: {"type": "integer" if p.type == "integer" else "string", "description": p.description}
             for p in a.parameters}
    return {"type": "object", "properties": props, "required": [p.name for p in a.parameters]}


def index(onto: Ontology) -> str:
    lines = []
    for a in onto.actions.values():
        lines.append(f"{a.id} ({tool_name(a)}) {a.name} — 만드는 기록 {a.creates}, 막는 규칙 {a.block}, 알리는 규칙 {a.notify}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="행동 정의대로 판정하고 실행한다")
    ap.add_argument("action", nargs="?")
    ap.add_argument("--actor", help="실행자 직원 ID (요청자로 기록된다)")
    ap.add_argument("--params", default="{}", help="입력 JSON")
    ap.add_argument("--now", default="2026-11-30 23:00:00", help="실행 시각")
    ap.add_argument("--commit", action="store_true", help="판정을 통과하면 실제로 기록한다")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    onto = load(level=5)
    if args.list or not args.action:
        print(index(onto))
        return 0
    if not args.actor:
        ap.error("--actor가 필요합니다")
    res = execute(onto, args.action, json.loads(args.params), args.actor,
                  datetime.fromisoformat(args.now), commit=args.commit)
    print(render(onto, res))
    return 0 if res.status in ("done", "allowed") else 1


if __name__ == "__main__":
    sys.exit(main())
