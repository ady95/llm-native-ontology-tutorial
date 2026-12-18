"""거버넌스 실행기 (36장). 행동 하나를 트랜잭션 하나로 실행하고 감사 기록을 남긴다.

    python -m ontology_core.governance --apply                       # ops 스키마 만들기 (schema.sql)
    python -m ontology_core.governance ApproveMaintenanceRequest --actor EMP-0018 \
        --params '{"request_id": "RQ-0006"}' --key demo-1              # 실행 (멱등 키 demo-1)
    python -m ontology_core.governance --history RQ-0006              # 그 기록의 감사 기록과 할 일
    python -m ontology_core.governance --log 10                       # 최근 감사 기록

실행 순서 (한 트랜잭션)
    1 멱등 키   같은 키로 이미 실행했으면 다시 실행하지 않고 그때의 결과를 돌려준다
    2 실행자    실행자가 직원 목록에 있는지 본다
    3 잠금      바꿀 기록(행 잠금)이나, 만들 기록이 가리키는 개념 값(자문 잠금)을 잠근다
    4 판정·기록 action.execute를 같은 연결로 부른다 (입력, 전제, 규칙, 기록)
    5 감사 기록 실행자, 시각, 함수 지문, 정의 버전, 규칙별 판정, 전후 값, 돌려준 글을 ops.action_log에 쓴다
    6 할 일     흐름 정의의 tasks대로 할 일을 열고 닫는다 (R-04 → 공장장 승인)
    7 커밋      중간에 오류가 나면 아무것도 남지 않는다
검증만 하는 호출은 1~4를 하고 되돌린다(감사 기록 없음).
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ontology_core.action import Result, execute, find_action, render, render_validation, tool_name, validation
from ontology_core.model import Action, Ontology
from ontology_core.semantic import SCHEMA, view_name

SCHEMA_SQL = Path(__file__).with_name("schema.sql")


class InjectedFailure(RuntimeError):
    """시험용 중간 실패 (fail_at)."""


@dataclass
class Outcome:
    result: Result | None
    text: str
    log_id: int | None = None
    duplicate: bool = False
    opened: list[int] = field(default_factory=list)    # 연 할 일
    closed: list[int] = field(default_factory=list)    # 닫은 할 일


def fingerprint(onto: Ontology, a: Action) -> str:
    """행동 함수의 지문. 등록부(b9-gov 프로필)와 같은 계산이다: 행동, 막고 알리는 규칙, 그 행동이 속한 흐름."""
    from ontology_core.registry import _fp
    wf = onto.workflow_of(a.id)
    return _fp(a, *[onto.rules[r] for r in a.block + a.notify], *([wf[0]] if wf else []))


def _dump(x) -> str | None:
    return None if x is None else json.dumps(x, ensure_ascii=False, default=str)


def _lock(cur, onto: Ontology, a: Action, params: dict) -> None:
    if a.updates:  # 바꿀 기록의 행을 잠근다. 동시에 들어온 다른 행동은 이 트랜잭션이 끝날 때까지 기다린다
        m = onto.base_table(a.updates)
        cur.execute(f"SELECT 1 FROM {m.table} WHERE {m.key} = %s FOR UPDATE", (str(params.get(a.key)),))
    for p in a.parameters:  # 만들 기록은 아직 행이 없으니, 가리키는 개념 값(예: 자산)을 자문 잠금으로 잠근다 (R-07 중복 방지)
        if a.creates and p.concept and params.get(p.name) is not None:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{p.concept}:{params[p.name]}",))


def _row(cur, onto: Ontology, a: Action, key: str) -> dict | None:
    kcol = onto.base_table(a.target).key
    cur.execute(f"SELECT * FROM {SCHEMA}.{view_name(a.target)} WHERE {kcol} = %s", (key,))
    row = cur.fetchone()
    return dict(zip([d.name for d in cur.description], row)) if row else None


def _tasks(cur, onto: Ontology, a: Action, res: Result, log_id: int, now: datetime) -> tuple[list[int], list[int]]:
    wf = onto.workflow_of(a.id)
    if not wf or res.status != "done":
        return [], []
    w, opened, closed = wf[0], [], []
    kcol = onto.base_table(w.concept).key
    for k in w.tasks:
        if any(f.rule == k.when_rule for f in res.findings) and k.when_rule in a.notify:
            cur.execute(f"SELECT ({k.assignee}) FROM {SCHEMA}.{view_name(w.concept)} t WHERE t.{kcol} = %s", (res.key,))
            who = cur.fetchone()[0]
            cur.execute("INSERT INTO ops.task (workflow, task, rule, target_key, assignee, opened_log, opened_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (task, target_key) WHERE status = 'OPEN' "
                        "DO NOTHING RETURNING task_id", (w.id, k.id, k.when_rule, res.key, who, log_id, now))
            opened += [r[0] for r in cur.fetchall()]
        if a.id in k.closed_by:
            cur.execute("UPDATE ops.task SET status = 'CLOSED', closed_log = %s, closed_at = %s "
                        "WHERE task = %s AND target_key = %s AND status = 'OPEN' RETURNING task_id",
                        (log_id, now, k.id, res.key))
            closed += [r[0] for r in cur.fetchall()]
    return opened, closed


def run(onto: Ontology, action: str, params: dict, actor: str, now: datetime, *, key: str | None = None,
        session: str | None = None, request_text: str | None = None, validate_only: bool = False,
        lock: bool = True, fail_at: str | None = None, hold: float = 0) -> Outcome:
    """행동 하나를 트랜잭션 하나로 실행한다. lock=False, fail_at, hold는 시험용이다(36-3).
    hold는 판정·기록 뒤 커밋 전에 기다리는 초. 동시 실행의 경합 구간을 넓혀 재현할 수 있게 한다."""
    from common.database.db import connect
    from ontology_core.rule import ACTOR
    a = find_action(onto, action)
    with connect() as conn:
        with conn.cursor() as cur:
            if key and not validate_only:
                if lock:  # 같은 키의 동시 실행은 앞의 것이 끝날 때까지 기다린다. 잠금이 없어도 UNIQUE 제약이 둘째를 막는다
                    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"idem:{key}",))
                cur.execute("SELECT log_id, response FROM ops.action_log WHERE idem_key = %s", (key,))
                hit = cur.fetchone()
                if hit:
                    return Outcome(None, f"같은 요청(멱등 키)을 이미 처리했습니다. 다시 실행하지 않았습니다 "
                                         f"(감사 기록 #{hit[0]}). 그때 결과:\n{hit[1]}", hit[0], duplicate=True)
            cur.execute(f"SELECT 1 FROM {SCHEMA}.employee WHERE emp_id = %s", (actor,))
            if not ACTOR.match(actor or "") or cur.fetchone() is None:
                res = Result(a.id, "invalid", {}, errors=[f"실행자 {actor}이(가) 직원 목록에 없습니다"])
            else:
                if lock and not validate_only:
                    _lock(cur, onto, a, params)
                res = execute(onto, a.id, params, actor, now, commit=not validate_only, conn=conn)
        if hold:
            time.sleep(hold)
        if validate_only:
            conn.rollback()
            return Outcome(res, render_validation(onto, res))
        if res.status == "invalid" and not res.param_errors and res.errors and res.errors[0].startswith("실행자"):
            text = f"{a.name}: 하지 않았습니다. " + res.errors[0]
        else:
            text = render(onto, res)
        if fail_at == "before_log":
            raise InjectedFailure("기록 뒤, 감사 기록 전 실패 (시험)")
        with conn.cursor() as cur:
            after = _row(cur, onto, a, res.key) if res.status == "done" else None
            v = validation(onto, res) if res.status != "invalid" or res.param_errors else {"errors": res.errors}
            cur.execute(
                "INSERT INTO ops.action_log (idem_key, session, action, function, fingerprint, ontology_version, actor, "
                "executed_at, target_key, params, status, criteria, rule_versions, before, after, response, request_text) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING log_id",
                (key, session, a.id, tool_name(a), fingerprint(onto, a), onto.manifest.version, actor, now,
                 res.key, _dump(params), res.status, _dump(v), _dump(res.checked), _dump(res.before), _dump(after),
                 text, request_text))
            log_id = cur.fetchone()[0]
            opened, closed = _tasks(cur, onto, a, res, log_id, now)
        if fail_at == "after_log":
            raise InjectedFailure("감사 기록 뒤, 커밋 전 실패 (시험)")
        conn.commit()
    names = {k.id: k.name for w in onto.workflows.values() for k in w.tasks}
    extra = [f"감사 기록 #{log_id}"]
    if opened or closed:
        with connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT task_id, task, assignee, status FROM ops.task WHERE task_id = ANY(%s) ORDER BY 1",
                        (opened + closed,))
            for tid, task, who, st in cur.fetchall():
                extra.append(f"할 일 #{tid} {names.get(task, task)} (담당 {who}): {'열림' if st == 'OPEN' else '닫힘'}")
    return Outcome(res, text + "\n" + "\n".join(f"- {x}" for x in extra), log_id, opened=opened, closed=closed)


# ---------- 조회 ----------

def history(target_key: str) -> list[dict]:
    """한 기록의 감사 기록(시간 순). 전후 값으로 무엇이 바뀌었는지 되짚는다."""
    from common.database.db import connect
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT log_id, executed_at, actor, action, status, fingerprint, ontology_version, rule_versions, "
                    "before, after, session FROM ops.action_log WHERE target_key = %s ORDER BY log_id", (target_key,))
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def changed(before: dict | None, after: dict | None) -> dict:
    if after is None:
        return {}
    return {k: [None if before is None else before.get(k), v] for k, v in after.items()
            if before is None or before.get(k) != v}


def render_history(target_key: str) -> str:
    from common.database.db import connect
    rows = history(target_key)
    lines = [f"{target_key} 감사 기록 {len(rows)}건"]
    for r in rows:
        ch = changed(r["before"], r["after"])
        what = ", ".join(f"{k} {a!r} → {b!r}" for k, (a, b) in ch.items() if k != "reason")
        if "reason" in ch:
            what += (", " if what else "") + "사유 덧붙임"
        lines.append(f"#{r['log_id']} {r['executed_at']} {r['actor']} {r['action']} {r['status']} "
                     f"(지문 {r['fingerprint']}, v{r['ontology_version']}, 규칙 {', '.join(r['rule_versions'])})"
                     + (f": {what}" if what else ""))
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT task_id, task, assignee, status, opened_log, closed_log FROM ops.task "
                    "WHERE target_key = %s ORDER BY 1", (target_key,))
        for tid, task, who, st, o, c in cur.fetchall():
            lines.append(f"할 일 #{tid} {task} 담당 {who} {st} (연 기록 #{o}" + (f", 닫은 기록 #{c})" if c else ")"))
    return "\n".join(lines)


def apply_schema() -> None:
    from common.database.db import connect
    with connect() as conn, conn.cursor() as cur:
        cur.execute(SCHEMA_SQL.read_text(encoding="utf-8"))


def reset() -> None:
    """실습용 초기화. 감사 기록은 행 단위로 지울 수 없으므로 TRUNCATE를 쓴다."""
    from common.database.db import connect
    with connect() as conn, conn.cursor() as cur:
        cur.execute("TRUNCATE ops.task, ops.action_log RESTART IDENTITY")
