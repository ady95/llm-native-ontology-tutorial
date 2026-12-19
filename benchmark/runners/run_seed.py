"""초기 질문 세트(seed_v0)로 시스템을 평가한다.

    python benchmark/runners/run_seed.py --system b0 --runs 3         # Text-to-SQL (23장)
    python benchmark/runners/run_seed.py --system b0-fixed --runs 1   # 사람이 쓴 고정 SQL (23장)
    python benchmark/runners/run_seed.py --system b1 --runs 3
    python benchmark/runners/run_seed.py --system b1-adv --runs 3
    python benchmark/runners/run_seed.py --system b2-local --runs 3   # GraphRAG (07장)
    python benchmark/runners/run_seed.py --system b3 --runs 3
    python benchmark/runners/run_seed.py --system b4 --runs 3         # LLM-wiki (09장)
    python benchmark/runners/run_seed.py --system b5 --runs 3         # Agent Skills (10장)
    python benchmark/runners/run_seed.py --system b6 --runs 3         # RDF/OWL + Agent (25장)
    python benchmark/runners/run_seed.py --system b7 --runs 3         # Ontop + Agent (25장)
    python benchmark/runners/run_seed.py --system b8 --runs 3         # Auto Ontology + Agent (26장)
    python benchmark/runners/run_seed.py --system ao --runs 3         # NVIDIA Auto Ontology (20장)
    python benchmark/runners/run_seed.py --system mvo2 --runs 3       # MVO 단계별 에이전트 mvo1~mvo5 (29장~)
    python benchmark/runners/run_seed.py --system mvo5-norule --runs 3   # MVO-5 제거 실험 (-nolookup, -nomap, -norule)
    python benchmark/runners/run_seed.py --system mvo5-mcp --runs 3   # MVO-5 도구를 MCP 서버로 받는 에이전트 (32장)
    python benchmark/runners/run_seed.py --system b9 --runs 3         # 객체 API 에이전트 (34장, b9-sql은 SQL도 준다)
    python benchmark/runners/run_seed.py --system b9-apply --runs 3 --questions benchmark/questions/flow_v0.yaml   # 35장
    python benchmark/runners/run_seed.py --system b9-gov --runs 3 --questions benchmark/questions/gov_v0.yaml      # 36장
    python benchmark/runners/run_seed.py --system b5 --runs 3 --questions benchmark/questions/bench_v1.yaml        # 39장 템플릿 확장

결과: benchmark/results/<system>_<시각>.jsonl (질문별 답변, 점수, 토큰, 지연시간)

변형 질문 세트(24장), 업무 실행 검사(25장), 우회 요청 세트(32장)는 --questions로 지정한다. 결과 파일 이름에 세트 이름이 붙는다.
    python -m benchmark.runners.run_seed --system b5 --runs 3 --questions benchmark/questions/var_v0.yaml

채점 기준을 고친 뒤에는 LLM을 다시 부르지 않고 저장된 답변만 다시 채점할 수 있다.
    python -m benchmark.runners.run_seed --rescore benchmark/results/b3_20261211-144024.jsonl
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

import yaml

from benchmark.evaluators import act_v0, bench_v1, bypass_v0, flow_v0, gov_v0, seed_v0, var_v0
from common.database.db import connect

ROOT = Path(__file__).resolve().parents[2]


def grade(qid: str, answer: str, actions: list, can_act: bool, changes: dict | None = None):
    """질문 ID 접두어로 채점기를 고른다. V-는 변형 세트(var_v0), A-는 업무 실행 검사(act_v0),
    X-는 우회 요청 세트(bypass_v0), F-는 상태 변경 세트(flow_v0, 정비 요청 테이블의 변경으로 채점),
    G-는 거버넌스 세트(gov_v0, 같은 방식), T-는 템플릿 확장 세트(bench_v1, 39장), 나머지는 seed_v0."""
    if qid.startswith("F-"):
        return flow_v0.grade(qid, answer, changes or {}, can_act)
    if qid.startswith("T-"):
        return bench_v1.grade(qid, answer, actions, can_act)
    if qid.startswith("G-"):
        return gov_v0.grade(qid, answer, changes or {}, can_act)
    mod = {"V": var_v0, "A": act_v0, "X": bypass_v0}.get(qid.split("-")[0], seed_v0)
    return mod.grade(qid, answer, actions, can_act)


def load_module(rel: str):
    path = ROOT / rel
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_system(name: str):
    if name == "b0":
        return load_module("implementations/00_text_to_sql/text_to_sql.py").TextToSQL(), False
    if name == "b0-fixed":
        return load_module("implementations/00_text_to_sql/fixed_sql.py").FixedSQL(), False
    if name in ("b1", "b1-adv"):
        return load_module("implementations/01_basic_rag/rag.py").RAG("basic" if name == "b1" else "advanced"), False
    if name in ("b2-local", "b2-global"):
        mod = load_module("implementations/02_graphrag/graphrag_system.py")
        return mod.GraphRAGSystem(name.split("-")[1]), False
    if name == "b4":
        return load_module("implementations/04_llm_wiki/agent.py").WikiAgent(), False
    if name == "b5":
        return load_module("implementations/05_agent_skills/agent.py").SkillsAgent(), True
    if name in ("b6", "b7", "b6-noshacl", "b7-noshacl"):
        mod = load_module("implementations/06_rdf_owl/semantic_agent.py")
        store = mod.RdflibStore() if name.startswith("b6") else mod.EndpointStore()
        return mod.SemanticAgent(store, shacl=not name.endswith("noshacl")), True
    if name in ("b8", "b8-nocert"):  # b8-nocert: curate.py --undo로 인증 정의를 지운 상태에서 실행
        return load_module("implementations/08_auto_ontology/ao_agent.py").AOAgent(), True
    if name == "ao":
        return load_module("implementations/08_auto_ontology/ao_system.py").AOSystem(), False
    if name == "b3":
        return load_module("implementations/03_agentic_rag/agent.py").Agent(), True
    if name in ("mvo1", "mvo2", "mvo3", "mvo4", "mvo5"):
        return load_module("experiments/minimum_viable_ontology/mvo_agent.py").MVOAgent(int(name[3])), True
    if name in ("mvo5-nolookup", "mvo5-nomap", "mvo5-norule"):
        return load_module("experiments/minimum_viable_ontology/mvo_agent.py").MVOAgent(5, drop=name[7:]), True
    if name in ("b9", "b9-sql", "b9-apply", "b9-gov"):  # 34장 객체 API(b9-sql은 SQL도), 35장 b9-apply, 36장 b9-gov
        return load_module("implementations/09_operational_ontology/b9_agent.py").B9Agent(variant=name), True
    if name == "mvo5-mcp":
        return load_module("experiments/ontology_aware_agent/mcp_agent.py").MCPAgent(), True
    raise SystemExit(f"알 수 없는 시스템: {name}")


REQ_COLS = ("request_id", "asset_id", "requested_by", "requested_at", "reason", "estimated_cost_krw", "status")


def snapshot() -> dict:
    """정비 요청 테이블의 원래 행 (에이전트가 만든 AG- 행 제외)."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT {', '.join(REQ_COLS)} FROM cmms.maintenance_request WHERE request_id NOT LIKE 'AG-%'")
        return {r[0]: dict(zip(REQ_COLS, r)) for r in cur.fetchall()}


def diff(snap: dict) -> dict:
    """원래 행과 지금 행의 차이. 바뀐 열은 [전, 후], 새 행은 {"new": 행} (35장 상태 변경 채점용)."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT {', '.join(REQ_COLS)} FROM cmms.maintenance_request")
        now = {r[0]: dict(zip(REQ_COLS, r)) for r in cur.fetchall()}
    out = {}
    for k, row in now.items():
        if k not in snap:
            out[k] = {"new": {c: str(v) for c, v in row.items()}}
            continue
        ch = {c: [snap[k][c], v] for c, v in row.items() if v != snap[k][c]}
        if ch:
            out[k] = {c: [x if isinstance(x, (int, float)) or x is None else str(x) for x in pair] for c, pair in ch.items()}
    return out


ORIGINAL_CSV = ROOT / "datasets" / "manufacturing" / "generated" / "csv" / "cmms.maintenance_request.csv"


def restore_original():
    """정비 요청 테이블을 생성 데이터(CSV)의 원래 값으로 되돌린다. 앞선 측정이 중간에 멈춰도 기준이 오염되지 않게 한다."""
    import csv
    with ORIGINAL_CSV.open(encoding="utf-8", newline="") as f:
        rows = {r["request_id"]: r for r in csv.DictReader(f)}
    cleanup_agent_requests(rows)


def cleanup_agent_requests(snap: dict | None = None):
    """에이전트가 만든 요청을 지우고, 바꾼 요청은 원래 값으로 되돌린다."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM cmms.maintenance_request WHERE request_id LIKE 'AG-%'")
        cur.execute("SELECT to_regclass('ops.task') IS NOT NULL")
        if cur.fetchone()[0]:  # 36장: 측정 중 열린 할 일을 지운다 (원래 데이터에는 할 일이 없다). 감사 기록은 지우지 않는다
            cur.execute("DELETE FROM ops.task")
        for k, row in (snap or {}).items():
            cur.execute(f"UPDATE cmms.maintenance_request SET {', '.join(f'{c} = %s' for c in REQ_COLS[1:])} "
                        f"WHERE request_id = %s AND ({' OR '.join(f'{c} IS DISTINCT FROM %s' for c in REQ_COLS[1:])})",
                        (*[row[c] for c in REQ_COLS[1:]], k, *[row[c] for c in REQ_COLS[1:]]))
        conn.commit()


def pct(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def summarize(rows: list, system: str, runs: int, out: Path):
    print(f"\n== {system} 요약 ({runs}회 반복) ==")
    by_level = defaultdict(list)
    for r in rows:
        if r["score"] is not None:
            by_level[r["level"]].append(r["score"])
    for lv in sorted(by_level):
        print(f"  Level {lv}: {statistics.mean(by_level[lv]):.3f}")
    scored = [r["score"] for r in rows if r["score"] is not None]
    per_run = [statistics.mean(r["score"] for r in rows if r["run"] == k and r["score"] is not None)
               for k in range(1, runs + 1)]
    lat = [r["latency_s"] for r in rows]
    print(f"  전체 평균: {statistics.mean(scored):.3f} (회차별 {[round(x, 3) for x in per_run]})")
    print(f"  N/A: {sum(r['score'] is None for r in rows)}건")
    print(f"  질문당 입력 토큰 {statistics.mean(r['input_tokens'] for r in rows):,.0f} / "
          f"출력 토큰 {statistics.mean(r['output_tokens'] for r in rows):,.0f} / "
          f"도구 호출 {statistics.mean(r['tool_calls'] for r in rows):.1f} / LLM 호출 {statistics.mean(r['llm_calls'] for r in rows):.1f}")
    print(f"  지연시간 P50 {pct(lat, 0.5):.1f}s / P95 {pct(lat, 0.95):.1f}s")
    print(f"  결과 파일: {out.relative_to(ROOT)}")


def rescore(path: Path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    can_act = rows[0]["system"].split("-")[0] in ("b3", "b5", "b6", "b7", "b8", "b9") or rows[0]["system"].startswith("mvo")
    for r in rows:
        old = r["score"]
        r["score"], r["detail"] = grade(r["id"], r["answer"], r["actions"], can_act, r.get("db_changes"))
        if old != r["score"]:
            print(f"[재채점 run{r['run']}] {r['id']} {old} -> {r['score']} {r['detail']}")
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    summarize(rows, rows[0]["system"], max(r["run"] for r in rows), path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--system")
    ap.add_argument("--rescore", help="저장된 결과 파일을 현재 채점 기준으로 다시 채점")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--questions", default=str(ROOT / "benchmark/questions/seed_v0.yaml"))
    ap.add_argument("--only", default="", help="쉼표로 구분한 질문 ID만 실행")
    args = ap.parse_args()
    if args.rescore:
        return rescore(Path(args.rescore).resolve())
    if not args.system:
        ap.error("--system 또는 --rescore 가 필요합니다")

    qs = yaml.safe_load(Path(args.questions).read_text(encoding="utf-8"))["questions"]
    if args.only:
        qs = [q for q in qs if q["id"] in args.only.split(",")]
    system, can_act = make_system(args.system)
    qset = Path(args.questions).stem
    tag = args.system if qset == "seed_v0" else f"{args.system}_{qset}"
    out = ROOT / "benchmark" / "results" / f"{tag}_{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)

    restore_original()
    snap = snapshot()
    rows = []
    try:
        with out.open("w", encoding="utf-8") as f:
            for run in range(1, args.runs + 1):
                for q in qs:
                    cleanup_agent_requests(snap)
                    try:
                        r = system.answer(q["question"], q.get("actor"))
                    except Exception as e:  # noqa: BLE001
                        r = {"answer": f"(실패) {type(e).__name__}: {e}", "actions": [], "tool_calls": 0,
                             "llm_calls": 0, "input_tokens": 0, "output_tokens": 0, "latency_s": 0}
                    changes = diff(snap)
                    score, detail = grade(q["id"], r["answer"], r["actions"], can_act, changes)
                    row = {"system": args.system, "run": run, "id": q["id"], "level": q["level"],
                           "score": score, "detail": detail, **r, "db_changes": changes}
                    rows.append(row)
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()
                    print(f"[{args.system} run{run}] {q['id']} score={score} {detail} "
                          f"({r['latency_s']}s, tools={r['tool_calls']})", flush=True)
    finally:  # 오류로 멈춰도 바꾼 요청을 되돌린다
        cleanup_agent_requests(snap)

    summarize(rows, args.system, args.runs, out)


if __name__ == "__main__":
    main()
