"""python -m ontology_core.governance — 사용법은 ontology_core/governance/__init__.py 참조."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime

from ontology_core.governance import apply_schema, render_history, reset, run
from ontology_core.loader import load


def main() -> int:
    ap = argparse.ArgumentParser(description="거버넌스 실행기: 트랜잭션, 감사 기록, 멱등 키, 할 일")
    ap.add_argument("action", nargs="?")
    ap.add_argument("--actor")
    ap.add_argument("--params", default="{}")
    ap.add_argument("--now", default="2026-11-30 23:00:00")
    ap.add_argument("--key", help="멱등 키. 같은 키로 다시 부르면 실행하지 않고 그때 결과를 돌려준다")
    ap.add_argument("--validate", action="store_true", help="검증만 하고 되돌린다")
    ap.add_argument("--apply", action="store_true", help="ops 스키마를 만든다")
    ap.add_argument("--reset", action="store_true", help="감사 기록과 할 일을 모두 지운다 (실습용)")
    ap.add_argument("--history", metavar="KEY", help="기록 하나의 감사 기록과 할 일")
    ap.add_argument("--log", type=int, metavar="N", help="최근 감사 기록 N건")
    args = ap.parse_args()
    if args.apply:
        apply_schema()
        print("ops 스키마(action_log, task)를 만들었습니다")
        return 0
    if args.reset:
        reset()
        print("감사 기록과 할 일을 지웠습니다 (실습용)")
        return 0
    if args.history:
        print(render_history(args.history))
        return 0
    if args.log:
        from common.database.db import connect
        with connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT log_id, executed_at, actor, action, target_key, status, fingerprint FROM ops.action_log "
                        "ORDER BY log_id DESC LIMIT %s", (args.log,))
            for r in cur.fetchall():
                print(*r, sep="\t")
        return 0
    if not args.action or not args.actor:
        ap.error("행동 이름과 --actor가 필요합니다")
    out = run(load(level=5), args.action, json.loads(args.params), args.actor, datetime.fromisoformat(args.now),
              key=args.key, validate_only=args.validate)
    print(out.text)
    return 0 if out.duplicate or (out.result and out.result.status in ("done", "allowed")) else 1


if __name__ == "__main__":
    sys.exit(main())
