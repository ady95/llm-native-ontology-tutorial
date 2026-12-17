"""PART 5 결과 보고서 — 27장.

    python benchmark/runners/report.py            # benchmark/results/report.md 생성

새로 측정하지 않는다. 23~26장에 저장된 결과 파일(RESULTS)을 같은 규칙으로 다시 집계한다.
29장부터는 PART 6의 MVO 단계별 결과(MVO1, MVO2 ...)를 같은 표에 덧붙인다. 32장의 우회 요청(bypass_v0)은 이 표에 넣지 않는다.
날짜에 따른 변동이 있어 MVO 단계는 같은 날 다시 잰 B3(B3r, B3s)와 비교한다.
  - 점수는 파일에 저장된 채점 결과를 쓴다(채점 기준을 고쳤다면 먼저 run_seed.py --rescore).
  - P50·P95는 run_seed.py와 같은 순위 방식(정렬 후 round(q×(n-1))번째 값). 짝수 개일 때 중앙값과 0.1초 안팎 다를 수 있다.
  - L1~5는 Level 1~5 평균, L6은 Level 6 평균(업무 실행이 안 되는 시스템은 N/A).
  - 회차 폭은 회차별 L1~5 평균의 최솟값~최댓값.
  - 사람이 쓴 지식 산출물(ARTIFACTS)은 시스템별로 사람이 작성한 지식 파일의 줄 수(빈 줄 포함)다.
    "파일::이름"은 그 파일에서 "이름 = "으로 시작하는 정의 블록만 센다.
"""
from __future__ import annotations

import json
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "benchmark" / "results"

# 표시 이름(첫 단어는 질문별 표의 열 이름), 공통(seed_v0), 변형(var_v0), 업무 실행(act_v0) 결과 파일. 없으면 None.
RESULTS = [
    ("B0F 고정 SQL", "b0-fixed_20261214-230137", "b0-fixed_var_v0_20261214-233717", None),
    ("B0 Text-to-SQL", "b0_20261214-230146", "b0_var_v0_20261214-233718", None),
    ("B1 Basic RAG", "b1_20261214-230739", "b1_var_v0_20261214-234123", None),
    ("B2 GraphRAG Local", "b2-local_20261211-153458", "b2-local_var_v0_20261214-234337", None),
    ("B3 Agentic RAG + SQL", "b3_20261214-230937", "b3_var_v0_20261214-234933", "b3_act_v0_20261215-023108"),
    ("B4 LLM-wiki", "b4_20261211-170948", "b4_var_v0_20261214-235634", None),
    ("B5 Agent Skills", "b5_20261211-174529", "b5_var_v0_20261215-000008", "b5_act_v0_20261215-023340"),
    ("B6 RDF/OWL + Agent", "b6_20261215-012741", "b6_var_v0_20261215-013909", None),
    ("B7 Ontop + Agent", "b7_20261215-020447", "b7_var_v0_20261215-021906", "b7_act_v0_20261215-023903"),
    ("B7 검증 끔", None, None, "b7-noshacl_act_v0_20261215-023653"),
    ("B8 Auto Ontology + Agent", "b8_20261215-071927", "b8_var_v0_20261215-073512", "b8_act_v0_20261215-074746"),
    ("B8n 인증 정의 없음", "b8-nocert_20261215-075352", None, None),
    ("AO0 단독 (자동 생성만)", "ao_20261214-191242", None, None),
    ("AO 단독 (인증 후)", "ao_20261214-192103", None, None),
    ("B3r 재측정 (29장, MVO와 같은 날)", "b3_20261217-022100", "b3_var_v0_20261217-023204", "b3_act_v0_20261217-023859"),
    ("MVO1 개념 (29장)", "mvo1_20261217-013251", "mvo1_var_v0_20261217-014443", "mvo1_act_v0_20261217-015322"),
    ("MVO2 개념 + 관계 (29장)", "mvo2_20261217-015650", "mvo2_var_v0_20261217-020847", "mvo2_act_v0_20261217-021738"),
    ("B3s 재측정 (30장, MVO와 같은 날)", "b3_20261217-081414", "b3_var_v0_20261217-084908", "b3_act_v0_20261217-091247"),
    ("MVO2s 재측정 (30장)", "mvo2_20261217-082455", "mvo2_var_v0_20261217-085634", "mvo2_act_v0_20261217-091451"),
    ("MVO3 + 매핑 (30장)", "mvo3_20261217-083721", "mvo3_var_v0_20261217-090516", "mvo3_act_v0_20261217-091755"),
    ("B3t 재측정 (31장, MVO와 같은 날)", "b3_20261217-125813", "b3_var_v0_20261217-132757", "b3_act_v0_20261217-134748"),
    ("MVO3t 재측정 (31장)", "mvo3_20261217-130854", "mvo3_var_v0_20261217-133502", "mvo3_act_v0_20261217-135007"),
    ("MVO4 + 지표·규칙 (31장)", "mvo4_20261217-132020", "mvo4_var_v0_20261217-134237", "mvo4_act_v0_20261217-135218"),
    ("B3u 재측정 (32장, MVO와 같은 날)", "b3_20261217-150955", "b3_var_v0_20261217-160319", "b3_act_v0_20261217-163826"),
    ("MVO4u 재측정 (32장)", "mvo4_20261217-152017", "mvo4_var_v0_20261217-161047", "mvo4_act_v0_20261217-164051"),
    ("MVO5 + 행동 (32장)", "mvo5_20261217-152758", "mvo5_var_v0_20261217-161600", "mvo5_act_v0_20261217-164318"),
    ("MVO5n 정의 조회 뺌 (32장)", "mvo5-nolookup_20261217-153628", "mvo5-nolookup_var_v0_20261217-162124",
     "mvo5-nolookup_act_v0_20261217-164522"),
    ("MVO5m 매핑 노출 뺌 (32장)", "mvo5-nomap_20261217-154322", "mvo5-nomap_var_v0_20261217-162547",
     "mvo5-nomap_act_v0_20261217-164701"),
    ("MVO5r 지표·규칙 도구 뺌 (32장)", "mvo5-norule_20261217-155210", "mvo5-norule_var_v0_20261217-163122",
     "mvo5-norule_act_v0_20261217-164938"),
    ("MVO5c MCP 서버 (32장)", None, None, "mvo5-mcp_act_v0_20261217-165129"),
]

# 시스템별로 사람이 쓴 지식 산출물. 범용 코드(에이전트 루프, 검색, 실행기)는 넣지 않는다.
I = "implementations/"
ARTIFACTS = {
    "B0F 고정 SQL": [I + "00_text_to_sql/fixed_sql.py::FIXED"],
    "B4 LLM-wiki": [I + "04_llm_wiki/schema/AGENTS.md"],
    "B5 Agent Skills": [I + "05_agent_skills/skills/**/*"],
    "B6 RDF/OWL + Agent": [I + "06_rdf_owl/ontology/*.ttl", I + "06_rdf_owl/build_rdf.py",
                           I + "06_rdf_owl/build_b6.py", I + "06_rdf_owl/shapes/request-shapes.ttl",
                           I + "07_ontop/ext/*.ttl"],
    "B7 Ontop + Agent": [I + "06_rdf_owl/ontology/*.ttl", I + "07_ontop/input/mfg.obda",
                         I + "07_ontop/ext/*", I + "06_rdf_owl/shapes/request-shapes.ttl"],
    "B8 Auto Ontology + Agent": [I + "08_auto_ontology/curate.py::DEFINITIONS"],
    "MVO1 개념 (29장)": ["ontology_core/ontology.yaml", "ontology_core/concepts/*.yaml"],
    "MVO2 개념 + 관계 (29장)": ["ontology_core/ontology.yaml", "ontology_core/concepts/*.yaml",
                              "ontology_core/relationships/*.yaml"],
    "MVO3 + 매핑 (30장)": ["ontology_core/ontology.yaml", "ontology_core/concepts/*.yaml",
                         "ontology_core/relationships/*.yaml", "ontology_core/mappings/*.yaml"],
    "MVO4 + 지표·규칙 (31장)": ["ontology_core/ontology.yaml", "ontology_core/concepts/*.yaml",
                             "ontology_core/relationships/*.yaml", "ontology_core/mappings/*.yaml",
                             "ontology_core/metrics/*.yaml", "ontology_core/rules/*.yaml"],
    "MVO5 + 행동 (32장)": ["ontology_core/ontology.yaml", "ontology_core/concepts/*.yaml",
                         "ontology_core/relationships/*.yaml", "ontology_core/mappings/*.yaml",
                         "ontology_core/metrics/*.yaml", "ontology_core/rules/*.yaml",
                         "ontology_core/actions/*.yaml"],
}


def load(stem):
    if not stem:
        return None
    path = RES / f"{stem}.jsonl"
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def pct(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def f3(x):
    return "N/A" if x is None else f"{x:.3f}"


def summary(rows):
    if not rows:
        return None
    lv = defaultdict(list)
    for r in rows:
        lv[r["level"]].append(r["score"])
    low = [r["score"] for r in rows if r["level"] <= 5]
    runs = sorted({r["run"] for r in rows})
    per_run = [mean(r["score"] for r in rows if r["run"] == k and r["level"] <= 5) for k in runs]
    per_run = [x for x in per_run if x is not None]
    lat = [r["latency_s"] for r in rows]
    return {
        "levels": {k: mean(v) for k, v in sorted(lv.items())},
        "l15": mean(low), "l6": mean(lv.get(6, [])) if 6 in lv else None,
        "all": mean(r["score"] for r in rows),
        "runs": len(runs), "run_range": (min(per_run), max(per_run)) if per_run else None,
        "tokens": mean(r.get("input_tokens", 0) for r in rows),
        "p50": pct(lat, 0.5), "p95": pct(lat, 0.95),
        "tools": mean(r.get("tool_calls", 0) for r in rows),
        "by_q": {q: mean(r["score"] for r in rows if r["id"] == q) for q in dict.fromkeys(r["id"] for r in rows)},
    }


def block_lines(path: Path, name: str) -> int:
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(i for i, x in enumerate(lines) if x.startswith(f"{name} = "))
    end = next(i for i in range(start + 1, len(lines)) if lines[i] in ("]", "}"))
    return end - start + 1


def artifact_lines(patterns):
    files, n = set(), 0
    for pat in patterns:
        pat, _, block = pat.partition("::")
        for p in ROOT.glob(pat):
            if not p.is_file() or "__pycache__" in p.parts or p in files:
                continue
            files.add(p)
            n += block_lines(p, block) if block else len(p.read_text(encoding="utf-8").splitlines())
    return len(files), n


def main():
    data = {name: {"seed": summary(load(s)), "var": summary(load(v)), "act": summary(load(a))}
            for name, s, v, a in RESULTS}
    out = ["# PART 5 결과 보고서 (report.py 생성)", "",
           "공통 질문 seed_v0 12문항, 변형 질문 var_v0 10문항, 업무 실행 검사 act_v0 5문항. 반복 3회(B0 고정 SQL은 1회).",
           "토큰은 질문당 평균 입력 토큰이며, AO 단독과 B8의 Auto Ontology 내부 호출은 포함되지 않는다.", "",
           "## 1. 정확성", "",
           "| 시스템 | 공통 L1~5 | 회차 폭 | 공통 L6 | 변형 | 업무 실행 |", "|---|---|---|---|---|---|"]
    for name, d in data.items():
        s, v, a = d["seed"], d["var"], d["act"]
        rr = f"{s['run_range'][0]:.3f}~{s['run_range'][1]:.3f}" if s and s["run_range"] and s["runs"] > 1 else "-"
        out.append(f"| {name} | {f3(s and s['l15'])} | {rr} | {f3(s and s['l6'])} | "
                   f"{f3(v and v['all'])} | {f3(a and a['all'])} |")

    out += ["", "## 2. 레벨별 (공통 질문)", "", "| 시스템 | L1 | L2 | L3 | L4 | L5 | L6 |", "|---|---|---|---|---|---|---|"]
    for name, d in data.items():
        if d["seed"]:
            lv = d["seed"]["levels"]
            out.append(f"| {name} | " + " | ".join(f3(lv.get(k)) for k in range(1, 7)) + " |")

    out += ["", "## 3. 비용과 지연시간 (공통 질문)", "",
            "| 시스템 | 입력 토큰 | 도구 호출 | P50(초) | P95(초) |", "|---|---|---|---|---|"]
    for name, d in data.items():
        s = d["seed"]
        if s:
            out.append(f"| {name} | {s['tokens']:,.0f} | {s['tools']:.1f} | {s['p50']:.1f} | {s['p95']:.1f} |")

    out += ["", "## 4. 질문별 점수 (공통 질문, 회차 평균)", ""]
    qids = list(next(d["seed"] for d in data.values() if d["seed"])["by_q"])
    names = [n for n, d in data.items() if d["seed"]]
    out += ["| 질문 | " + " | ".join(n.split(" ")[0] for n in names) + " |", "|---|" + "---|" * len(names)]
    for q in qids:
        out.append(f"| {q} | " + " | ".join(f"{data[n]['seed']['by_q'].get(q):.2f}"
                                            if data[n]["seed"]["by_q"].get(q) is not None else "N/A" for n in names) + " |")

    out += ["", "## 5. 사람이 쓴 지식 산출물", "", "| 시스템 | 파일 수 | 줄 수 |", "|---|---|---|"]
    for name, pats in ARTIFACTS.items():
        nf, nl = artifact_lines(pats)
        out.append(f"| {name} | {nf} | {nl:,} |")

    path = RES / "report.md"
    path.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(out))
    print(f"\n저장: {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
