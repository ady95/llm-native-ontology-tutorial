"""MVO-4 업무 규칙: 규칙 정의(rules/*.yaml)를 sem 뷰 위의 SQL로 바꿔 데이터와 새 요청을 판정한다 (31장).

    python -m ontology_core.rule --list
    python -m ontology_core.rule MaintenanceOrder --since 2026-10-01                  # 정비 작업 기록 점검
    python -m ontology_core.rule Equipment --as-of 2026-11-30                         # 상태 규칙(예방정비 주기)
    python -m ontology_core.rule MaintenanceRequest --new '{"asset_id": "EQ-000412", "requested_by": "EMP-0014", "estimated_cost_krw": 3500000}'
    python -m ontology_core.rule --test     # 규칙마다 붙은 경계값 예제를 DB에서 돌려 본다. 틀리면 종료 코드 1
    python -m ontology_core.rule MaintenanceOrder --since 2026-10-01 --sql             # SQL만 출력

판정 규칙
    대상      applies_to 개념의 sem 뷰 행. 하위 개념에 붙은 규칙은 그 하위 개념의 조건을 만족하는 행에만 적용한다
    버전      basis 열의 날짜로 행마다 버전을 고른다. basis가 없으면 기준일(as_of)로 고른다
    예외      exception_of가 있는 규칙은 원래 규칙의 when에 해당하는 행 중 자기 개념에 속하는 행에서 원래 조건을 대신한다
    결과      violation 위반, approval 승인 필요(위반 아님), due 조치 대상
    실행자    조건에 {actor}가 있는 검사는 행동을 실행할 때(실행자가 있을 때)만 판정한다 (35장)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from ontology_core.loader import load
from ontology_core.model import Ontology, Rule, RuleCheck, RuleVersion
from ontology_core.semantic import SCHEMA, view_name

OUTCOME = {"violation": "위반", "approval": "승인 필요", "due": "조치 대상"}


@dataclass
class Finding:
    rule: str
    version: str
    outcome: str
    key: str
    message: str
    detail: str | None


ACTOR = re.compile(r"^[A-Z]{2,4}-\d{3,6}$")


def _fill(text: str | None, params: dict, as_of: datetime, actor: str | None = None) -> str | None:
    if text is None:
        return None
    if actor is not None and not ACTOR.match(actor):
        raise ValueError(f"실행자 ID 형식이 아닙니다: {actor!r}")
    return text.format_map({**params, "as_of": f"TIMESTAMP '{as_of:%Y-%m-%d %H:%M:%S}'",
                            "actor": f"'{actor}'" if actor else "NULL"})


def needs_actor(chk: RuleCheck) -> bool:
    return any("{actor}" in (x or "") for x in (chk.when, chk.require, chk.detail))


def _membership(onto: Ontology, cid: str, base: str) -> str:
    """base 개념의 행 중 하위 개념 cid에 속하는 행의 조건 (상위 개념까지의 filter를 잇는다)."""
    conds = []
    while cid and cid != base:
        m = onto.concept_maps[cid]
        if m.table:
            raise ValueError(f"{cid}는 {base}의 행을 거른 하위 개념이 아닙니다")
        conds.append(f"({m.filter})")
        cid = onto.concepts[cid].parent
    return " AND ".join(conds) or "TRUE"


def _range(v: RuleVersion, basis: str) -> str:
    cond = f"t.{basis} >= DATE '{v.effective_from}'"
    if v.effective_to:
        cond += f" AND t.{basis} < DATE '{v.effective_to + timedelta(days=1)}'"
    return cond


def checks_for(onto: Ontology, target: str, only: str | None = None,
               actor: str | None = None) -> list[tuple[Rule, RuleCheck]]:
    """target 개념의 행에 적용되는 (규칙, 검사). 상위 개념의 검사와 하위 개념의 검사를 모두 넣는다.
    실행자가 없으면 실행자 조건이 있는 검사는 뺀다."""
    out = []
    for r in onto.rules.values():
        if only and only not in (r.id, r.exception_of):
            continue
        for chk in r.checks:
            if needs_actor(chk) and actor is None:
                continue
            if onto.is_a(target, chk.applies_to) or onto.is_a(chk.applies_to, target):
                out.append((r, chk))
    return out


def build(onto: Ontology, target: str, rows_sql: str, as_of: datetime, since: date | None = None,
          until: date | None = None, only: str | None = None,
          actor: str | None = None) -> list[tuple[str, str, str, str, str]]:
    """(규칙, 버전, 결과, 메시지, SQL) 목록. SQL은 (키, 상세) 행을 돌려준다."""
    key = onto.base_table(target).key
    pairs = checks_for(onto, target, only, actor)
    exceptions = {}
    for r, chk in pairs:
        if r.exception_of:
            exceptions.setdefault(r.exception_of, []).append((r, chk))
    out = []
    for r, chk in pairs:
        if r.exception_of:
            continue
        sub = _membership(onto, chk.applies_to, target) if onto.is_a(chk.applies_to, target) else "TRUE"
        for v in r.versions:
            scope = [sub]
            if chk.basis and ((since and v.effective_to and v.effective_to < since)
                              or (until and v.effective_from > until)):
                continue  # 판정 기간과 겹치지 않는 버전
            if chk.basis:
                scope.append(_range(v, chk.basis))
                if since:
                    scope.append(f"t.{chk.basis} >= DATE '{since}'")
                if until:
                    scope.append(f"t.{chk.basis} < DATE '{until + timedelta(days=1)}'")
            elif not v.covers(as_of.date()):
                continue
            when = _fill(chk.when, v.params, as_of, actor)
            if when:
                scope.append(f"({when})")
            exc_scope = []
            for er, ec in exceptions.get(r.id, []):
                for ev in er.versions:
                    own = [_membership(onto, ec.applies_to, target), _range(ev, ec.basis) if ec.basis else "TRUE"]
                    ew = _fill(ec.when, ev.params, as_of, actor)
                    if ew:
                        own.append(f"({ew})")
                    own = [x for x in own if x != "TRUE"] or ["TRUE"]
                    exc_scope.append(" AND ".join(own))
                    out.append(_query(er, ev, ec, rows_sql, key, scope + own, as_of, actor))
            if exc_scope:  # 예외에 해당하는 행은 원래 규칙으로 판정하지 않는다
                scope.append("NOT (" + " OR ".join(dict.fromkeys(exc_scope)) + ")")
            out.append(_query(r, v, chk, rows_sql, key, scope, as_of, actor))
    return out


def _query(r: Rule, v: RuleVersion, chk: RuleCheck, rows_sql: str, key: str, scope: list[str], as_of: datetime,
           actor: str | None = None):
    cond = [x for x in dict.fromkeys(scope) if x != "TRUE"]
    if chk.require:
        cond.append(f"NOT COALESCE(({' '.join(_fill(chk.require, v.params, as_of, actor).split())}), FALSE)")
    detail = _fill(chk.detail, v.params, as_of, actor) or "NULL"
    sql = (f"SELECT t.{key}::text, ({' '.join(detail.split())})::text\nFROM ({rows_sql}) t\nWHERE "
           + "\n  AND ".join(cond or ["TRUE"]) + "\nORDER BY 1")
    return r.id, v.version, chk.outcome, _fill(chk.message, v.params, as_of), sql


def rows_of(target_view: str, new: dict | None) -> tuple[str, tuple]:
    if new is None:
        return f"SELECT * FROM {SCHEMA}.{target_view}", ()
    # 등록 전 기록 하나를 뷰와 같은 모양의 행으로 만든다. 없는 열은 NULL이다
    return f"SELECT * FROM jsonb_populate_record(NULL::{SCHEMA}.{target_view}, %s::jsonb)", (json.dumps(new, default=str),)


def evaluate(onto: Ontology, target: str, as_of: datetime, since: date | None = None, until: date | None = None,
             new: dict | None = None, only: str | None = None,
             actor: str | None = None, conn=None) -> tuple[list[Finding], list[str]]:
    from ontology_core.action import use
    if new and new.get("requested_at"):  # 등록 전 기록은 그 날짜에 유효한 버전만 본다
        since = until = date.fromisoformat(str(new["requested_at"])[:10])
    rows_sql, args = rows_of(view_name(target), new)
    queries = build(onto, target, rows_sql, as_of, since, until, only, actor)
    findings, checked = [], []
    with use(conn) as c, c.cursor() as cur:
        for rid, ver, outcome, msg, sql in queries:
            cur.execute(sql, args or None)
            for k, detail in cur.fetchall():
                findings.append(Finding(rid, ver, outcome, k, msg, detail))
            checked.append(f"{rid} v{ver}")
    return findings, list(dict.fromkeys(checked))


def find_target(onto: Ontology, term: str) -> tuple[str, str | None]:
    """개념 ID·이름·동의어나 규칙 ID·이름을 (적용 개념, 규칙 ID)로 바꾼다."""
    from ontology_core.lookup import find
    from ontology_core.model import normalize
    t = term.strip()
    for r in onto.rules.values():
        if normalize(t) in [normalize(x) for x in (r.id, r.name, *r.synonyms)]:
            return r.checks[0].applies_to, r.id
    targets = {chk.applies_to for r in onto.rules.values() for chk in r.checks}
    for c in find(onto, t):
        if c.id in onto.concept_maps and any(onto.is_a(c.id, x) or onto.is_a(x, c.id) for x in targets):
            return c.id, None
    raise ValueError(f"'{term}'에 적용할 규칙이 없습니다. 규칙이 있는 개념: "
                     + ", ".join(f"{onto.concepts[x].name}({x})" for x in sorted(targets)))


def render(onto: Ontology, target: str, findings: list[Finding], checked: list[str], new: dict | None,
           since: date | None, until: date | None, as_of: datetime) -> str:
    c = onto.concepts[target]
    scope = "새 기록 1건" if new else (f"기간 {since or '처음'}~{until or '끝'} (규칙별 기준 날짜 열)" if since or until
                                       else f"기준일 {as_of:%Y-%m-%d}")
    lines = [f"## {c.name}({target}) 규칙 판정 — {scope}", f"적용한 규칙과 버전: {', '.join(checked)}"]
    for outcome in OUTCOME:
        group = [f for f in findings if f.outcome == outcome]
        if group:
            lines.append(f"[{OUTCOME[outcome]}] {len(group)}건")
            for f in group:
                name = onto.rules[f.rule].name
                lines.append(f"- {'새 기록' if new else f.key}: {f.rule} {name} v{f.version} — {f.message}"
                             + (f" ({f.detail})" if f.detail else ""))
    if not findings:
        lines.append("해당 없음: 적용한 규칙을 모두 지킵니다.")
    return "\n".join(lines)


def run_examples(onto: Ontology) -> tuple[list[str], int]:
    lines, errors = [], 0
    for r in onto.rules.values():
        for chk in r.checks:
            for ex in chk.examples:
                as_of = datetime(2026, 11, 30, 23, 59, 59)
                found, _ = evaluate(onto, chk.applies_to, as_of, new=ex.row, only=r.exception_of or r.id, actor=ex.actor)
                got = found[0].outcome if found else "ok"
                bad = got != ex.expect
                errors += bad
                lines.append(f"{'오류' if bad else 'OK':<4} {r.id} {chk.applies_to}: {ex.note} → {OUTCOME.get(got, '해당 없음')}"
                             + (f" (기대 {OUTCOME.get(ex.expect, '해당 없음')})" if bad else "")
                             + "".join(f"\n       {f.rule}: {f.detail}" for f in found if f.detail))  # 이유가 맞는지 본다
    return lines, errors


def index(onto: Ontology) -> str:
    out = []
    for r in onto.rules.values():
        vs = ", ".join(f"{v.version}({v.effective_from}~{v.effective_to or ''})" for v in r.versions)
        on = ", ".join(sorted({c.applies_to for c in r.checks}))
        out.append(f"{r.id} {r.name} [{on}] 버전 {vs}" + (f" — {r.exception_of}의 예외" if r.exception_of else ""))
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", nargs="?")
    ap.add_argument("--since")
    ap.add_argument("--until")
    ap.add_argument("--as-of", default="2026-11-30")
    ap.add_argument("--new", help="등록 전 기록 (JSON)")
    ap.add_argument("--rule")
    ap.add_argument("--actor", help="실행자 직원 ID. 실행자 조건이 있는 규칙도 판정한다")
    ap.add_argument("--sql", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    onto = load(level=4)
    if a.test:
        lines, errors = run_examples(onto)
        print("\n".join(lines) + f"\n\n오류 {errors}건")
        return 1 if errors else 0
    if a.list or not a.target:
        print(index(onto))
        return 0
    as_of = datetime.combine(date.fromisoformat(a.as_of), datetime.max.time()).replace(microsecond=0)
    since = date.fromisoformat(a.since) if a.since else None
    until = date.fromisoformat(a.until) if a.until else None
    new = json.loads(a.new) if a.new else None
    if new is not None:
        new.setdefault("requested_at", f"{as_of:%Y-%m-%d %H:%M:%S}")
    target, only = find_target(onto, a.target)
    if a.sql:
        rows_sql, _ = rows_of(view_name(target), new)
        print("\n\n".join(f"-- {rid} v{ver} {outcome}: {msg}\n{sql}"
                          for rid, ver, outcome, msg, sql in build(onto, target, rows_sql, as_of, since, until,
                                                                   a.rule or only, a.actor)))
        return 0
    findings, checked = evaluate(onto, target, as_of, since, until, new, a.rule or only, a.actor)
    print(render(onto, target, findings, checked, new, since, until, as_of))
    return 0


if __name__ == "__main__":
    sys.exit(main())
