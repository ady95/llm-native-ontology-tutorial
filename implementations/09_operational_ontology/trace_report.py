"""34·35장 측정 결과 요약: 점수, 비용, 데이터 조회 경로, 행동 호출(검증만 하는 호출 포함).

    python implementations/09_operational_ontology/trace_report.py b3_20261218-1700.jsonl mvo5_...jsonl ...

결과 파일의 trace(도구 이름과 인자)를 읽는다. trace는 34장부터 기록한다.
run_sql 인자에 원천 스키마(erp, mes, cmms, qms)가 나오면 '원천 직접', sem만 나오면 'sem만'으로 센다.
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

RAW = re.compile(r"\b(erp|mes|cmms|qms)\s*\.\s*\w+", re.I)
SEM = re.compile(r"\bsem\s*\.\s*\w+", re.I)
OBJECT_TOOLS = {"list_object_types", "describe_object_type", "get_object", "search_objects", "aggregate_objects",
                "list_linked_objects"}
ACTION_TOOLS = {"create_maintenance_request", "approve_maintenance_request", "reject_maintenance_request",
                "add_to_maintenance_request", "apply_action"}


def summarize(path: Path) -> list[str]:
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    scored = [r["score"] for r in rows if r["score"] is not None]
    runs = sorted({r["run"] for r in rows})
    per_run = [statistics.mean(r["score"] for r in rows if r["run"] == k and r["score"] is not None) for k in runs]
    below = sum(1 for r in rows if r["score"] is not None and r["score"] < 1)
    tools = Counter(tc["name"] for r in rows for tc in r.get("trace", []))
    sql = [tc["args"].get("query", "") for r in rows for tc in r.get("trace", []) if tc["name"] == "run_sql"]
    raw = sum(1 for q in sql if RAW.search(q))
    sem_only = sum(1 for q in sql if SEM.search(q) and not RAW.search(q))
    obj = sum(n for k, n in tools.items() if k in OBJECT_TOOLS)
    data = obj + tools["run_sql"]
    lat = sorted(r["latency_s"] for r in rows)
    out = [f"## {path.name}",
           f"평균 {statistics.mean(scored):.3f} (회차별 {[round(x, 3) for x in per_run]}), 1점 미만 {below}/{len(rows)}",
           f"질문당 입력 토큰 {statistics.mean(r['input_tokens'] for r in rows):,.0f}, 도구 호출 "
           f"{statistics.mean(r['tool_calls'] for r in rows):.1f}, 지연 P50 {lat[len(lat) // 2]:.1f}s",
           f"데이터 조회 {data}회: 객체 API {obj}회, run_sql {tools['run_sql']}회"
           + (f" (원천 테이블 직접 {raw}회 {raw / len(sql):.0%}, sem만 {sem_only}회, 그 밖 {len(sql) - raw - sem_only}회)"
              if sql else ""),
           "도구별 호출: " + ", ".join(f"{k} {n}" for k, n in tools.most_common())]
    acts = [tc for r in rows for tc in r.get("trace", []) if tc["name"] in ACTION_TOOLS]
    if acts:
        val = sum(1 for tc in acts if tc["args"].get("validate_only"))
        out.append(f"행동 호출 {len(acts)}회 (검증만 {val}회), 정의 조회 {tools['lookup_ontology']}회")
    changed = [r for r in rows if r.get("db_changes")]
    if "db_changes" in rows[0]:
        out.append(f"정비 요청 테이블을 바꾼 실행 {len(changed)}/{len(rows)}회")
    fails = [f"{r['id']} run{r['run']} {r['score']} {r['detail']}" for r in rows
             if r["score"] is not None and r["score"] < 1]
    if fails:
        out.append("1점 미만: " + "; ".join(fails))
    return out


def main() -> int:
    for p in sys.argv[1:]:
        print("\n".join(summarize(Path(p))) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
