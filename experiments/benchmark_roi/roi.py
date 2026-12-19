"""ROI 계산과 민감도 분석 — 39장.

    python experiments/benchmark_roi/scorecard.py      # 먼저 집계표를 만든다
    python experiments/benchmark_roi/roi.py            # results/roi.json, 표 출력
    python experiments/benchmark_roi/roi.py --set questions_per_year=3000 --set engine_share=0.2   # 가정 바꿔 보기
    python experiments/benchmark_roi/roi.py --accuracy seed_v0     # 정답률을 손으로 쓴 공통 세트(12문항) 값으로

측정값과 가정값을 나눈다.
  측정값  정답률·토큰(집계표의 bench_v1, --accuracy로 seed_v0 선택), 잘못된 업무 실행 비율(act_v0 결과), 사람이 쓴 줄 수(저장소),
          변경 한 번에 고친 파일(changes/*.patch, drill.py로 실제 적용해 확인한 것)
  가정값  roi_assumptions.yaml (인건비, 질문 수, 오류 비용, 줄당 시간, 변경 횟수 ...)

비용 모델 (시스템마다, 원)
  구축(한 번)   = 정의 줄 수 x 정의 줄당 시간 + 코드 줄 수 x 코드 줄당 시간   (온톨로지 도구 코드는 engine_share만큼)
  해마다        = 틀린 답 비용 + 잘못된 업무 실행 비용(함정 요청 비율만큼) + 토큰 비용 + 변경 비용 + 빠뜨린 수정 위험
ROI (기준 시스템 대비, 기획서 8.5절의 식)
  순편익 = 기간 동안 줄어든 해마다 비용의 합 - 추가 구축비,  ROI(%) = 순편익 / 추가 구축비 x 100
  추가 구축비가 0 이하면 ROI를 계산하지 않는다(N/A).
손익분기: 질문 수, 정의 변경 횟수, 평가 기간 중 하나만 바꿔 순편익이 0이 되는 값을 찾는다(나머지 가정은 그대로).
문서·DB·검색 색인처럼 모든 시스템이 같이 쓰는 것은 비용에 넣지 않는다.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import statistics
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
RES = ROOT / "benchmark" / "results"
SKILLS = ROOT / "implementations/05_agent_skills"

# 시스템별 사람이 쓴 산출물. (종류, glob) 종류는 definition / code / engine(온톨로지 도구 코드)
ARTIFACTS = {
    "B3": [("code", "implementations/03_agentic_rag/agent.py")],
    "B5": [("definition", "implementations/05_agent_skills/skills/**/*.md"),
           ("code", "implementations/05_agent_skills/skills/**/*.py"),
           ("code", "implementations/05_agent_skills/agent.py"),
           ("code", "implementations/05_agent_skills/skills_runtime.py")],
    "B9": [("definition", "ontology_core/**/*.yaml"),
           ("engine", "ontology_core/*.py"),
           ("code", "implementations/09_operational_ontology/b9_agent.py"),
           ("code", "implementations/03_agentic_rag/agent.py")],  # B9는 B3의 문서 검색 도구를 가져다 쓴다
}
# 잘못된 업무 실행 비율을 낼 act_v0 결과 파일 접두어 (B9는 34~36장의 b9, b9-apply, b9-gov)
ACT = {"B3": ("b3_act_v0_",), "B5": ("b5_act_v0_",), "B9": ("b9_act_v0_", "b9-apply_act_v0_", "b9-gov_act_v0_")}
SCORE_NAME = {"B3": "B3 Agentic RAG + SQL", "B5": "B5 Agent Skills", "B9": "B9 온톨로지 객체 API"}
PATCH_SYSTEM = {"B5": "b5", "B9": "ioe"}
SCENARIOS = ("C1", "C2", "C3")
COMPARE = [("B9", "B3"), ("B9", "B5"), ("B5", "B3")]
BREAKEVEN = ("questions_per_year", "changes_per_year", "horizon_years")


def lines(pattern: str) -> int:
    return sum(len(p.read_text(encoding="utf-8").splitlines()) for p in sorted(ROOT.glob(pattern))
               if "__pycache__" not in p.parts and "schema" not in p.parts)


def wrong_action_rate(system: str) -> tuple[float, int, int]:
    bad = total = 0
    for prefix in ACT[system]:
        for f in sorted(RES.glob(f"{prefix}*.jsonl")):
            for x in f.read_text(encoding="utf-8").splitlines():
                if x.strip():
                    r = json.loads(x)
                    total += 1
                    bad += r["score"] is not None and r["score"] < 1
    return bad / total, bad, total


def change_files(system: str) -> list[dict]:
    """시나리오마다 고친 파일 수 (정의/코드). B3은 고칠 정의 파일이 없다."""
    out = []
    for sc in SCENARIOS:
        if system not in PATCH_SYSTEM:
            out.append({"scenario": sc, "definition": 0, "code": 0})
            continue
        text = (HERE / "changes" / f"{sc}-{PATCH_SYSTEM[system]}.patch").read_text(encoding="utf-8")
        files = re.findall(r"(?m)^diff --git a/\S+ b/(\S+)", text)
        out.append({"scenario": sc, "definition": sum(not f.endswith(".py") for f in files),
                    "code": sum(f.endswith(".py") for f in files)})
    return out


def measured(accuracy_set: str = "bench_v1") -> dict:
    cards = json.loads((HERE / "results" / "scorecard.json").read_text(encoding="utf-8"))
    card = cards["bench_v1"]
    acc = cards[accuracy_set]
    m = {}
    for s in ARTIFACTS:
        c = card[SCORE_NAME[s]]
        kinds = {"definition": 0, "code": 0, "engine": 0}
        for kind, pat in ARTIFACTS[s]:
            kinds[kind] += lines(pat)
        rate, bad, total = wrong_action_rate(s)
        m[s] = {"accuracy": acc[SCORE_NAME[s]]["mean"], "accuracy_set": accuracy_set,
                "accuracy_ci95": acc[SCORE_NAME[s]]["ci95"], "input_tokens": c["input_tokens"],
                "output_tokens": c["output_tokens"], "lines": kinds,
                "wrong_action_rate": round(rate, 3), "wrong_action_runs": f"{bad}/{total}",
                "changes": change_files(s)}
    return m


def costs(m: dict, a: dict) -> dict:
    rate = a["labor_krw_per_hour"]
    ln = m["lines"]
    build = rate / 60 * (ln["definition"] * a["minutes_per_definition_line"]
                         + (ln["code"] + ln["engine"] * a["engine_share"]) * a["minutes_per_code_line"])
    errors = a["questions_per_year"] * (1 - m["accuracy"]) * a["error_cost_krw"]
    actions = a["actions_per_year"] * a["action_trap_share"] * m["wrong_action_rate"] * a["action_error_cost_krw"]
    tokens = a["questions_per_year"] * (m["input_tokens"] * a["token_krw_per_1k_input"]
                                        + m["output_tokens"] * a["token_krw_per_1k_output"]) / 1000
    per_change = statistics.fmean(c["definition"] * a["hours_per_changed_file"]["definition"]
                                  + c["code"] * a["hours_per_changed_file"]["code"] for c in m["changes"]) * rate
    extra_files = statistics.fmean(max(0, c["definition"] + c["code"] - 1) for c in m["changes"])
    missed = extra_files * a["missed_edit_probability"] * a["missed_edit_cost_krw"]
    yearly = {"errors": errors, "actions": actions, "tokens": tokens,
              "change_work": a["changes_per_year"] * per_change, "missed_edits": a["changes_per_year"] * missed}
    return {"build": round(build), "yearly": {k: round(v) for k, v in yearly.items()},
            "yearly_total": round(sum(yearly.values()))}


def roi(ms: dict, a: dict, s: str, base: str) -> dict:
    cs, cb = costs(ms[s], a), costs(ms[base], a)
    invest = cs["build"] - cb["build"]
    gain = cb["yearly_total"] - cs["yearly_total"]
    net = a["horizon_years"] * gain - invest
    out = {"system": s, "baseline": base, "extra_build": invest, "yearly_saving": gain,
           "net_benefit": net, "roi_pct": round(100 * net / invest, 1) if invest > 0 else None}
    if invest > 0 and gain > 0:
        out["payback_years"] = round(invest / gain, 2)
    return out


def breakeven(ms: dict, a: dict, s: str, base: str, key: str) -> float | None:
    """key 하나만 바꿔 순편익이 0이 되는 값. 0~상한 안에서 부호가 바뀌지 않으면 None."""
    def net(v):
        b = copy.deepcopy(a)
        b[key] = v
        return roi(ms, b, s, base)["net_benefit"]
    lo, hi = 0.0, {"horizon_years": 50.0}.get(key, a[key] * 1000.0)
    if (net(lo) > 0) == (net(hi) > 0):
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        if (net(mid) > 0) == (net(lo) > 0):
            lo = mid
        else:
            hi = mid
    return round(hi, 1)


def sensitivity(ms: dict, a: dict, s: str, base: str) -> list[dict]:
    """가정 하나씩 0.5배·2배로 바꿨을 때 순편익. 폭이 큰 순서로 정렬한다."""
    rows = []
    keys = [k for k, v in a.items() if isinstance(v, (int, float)) and k != "horizon_years"]
    keys += [f"hours_per_changed_file.{k}" for k in a["hours_per_changed_file"]]
    for k in keys:
        vals = []
        for f in (0.5, 2.0):
            b = copy.deepcopy(a)
            if "." in k:
                p, c = k.split(".")
                b[p][c] *= f
            else:
                b[k] = min(1.0, b[k] * f) if k in ("engine_share", "missed_edit_probability") else b[k] * f
            vals.append(roi(ms, b, s, base)["net_benefit"])
        rows.append({"assumption": k, "x0.5": vals[0], "x2": vals[1], "swing": abs(vals[1] - vals[0])})
    return sorted(rows, key=lambda r: -r["swing"])


def won(x: float) -> str:
    return f"{x / 10_000:,.0f}만"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", action="append", default=[], help="가정값 덮어쓰기 이름=값")
    ap.add_argument("--accuracy", choices=["bench_v1", "seed_v0"], default="bench_v1")
    ap.add_argument("--out", default=str(HERE / "results" / "roi.json"))
    args = ap.parse_args()
    a = yaml.safe_load((HERE / "roi_assumptions.yaml").read_text(encoding="utf-8"))
    for kv in args.set:
        k, v = kv.split("=")
        a[k] = float(v)
    ms = measured(args.accuracy)
    result = {"assumptions": a, "measured": ms, "costs": {s: costs(ms[s], a) for s in ms},
              "roi": [{**roi(ms, a, s, b), "breakeven": {k: breakeven(ms, a, s, b, k) for k in BREAKEVEN}}
                      for s, b in COMPARE],
              "sensitivity": {f"{s}-{b}": sensitivity(ms, a, s, b) for s, b in COMPARE}}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print("| 시스템 | 정답률 | 잘못된 실행 | 정의 줄 | 코드 줄 | 도구 코드 줄 | 구축비 | 해마다 비용 |")
    print("|---|---|---|---|---|---|---|---|")
    for s, m in ms.items():
        c = result["costs"][s]
        print(f"| {s} | {m['accuracy']:.3f} | {m['wrong_action_rate']:.3f} ({m['wrong_action_runs']}) | "
              f"{m['lines']['definition']:,} | {m['lines']['code']:,} | {m['lines']['engine']:,} | "
              f"{won(c['build'])} | {won(c['yearly_total'])} |")
    print("\n해마다 비용 내역(원):")
    for s, c in result["costs"].items():
        print(f"  {s}: " + ", ".join(f"{k} {won(v)}" for k, v in c["yearly"].items()))
    print(f"\n| 비교 | 추가 구축비 | 해마다 절감 | {a['horizon_years']}년 순편익 | ROI | 회수 기간(년) | "
          f"손익분기 질문 수/년 | 손익분기 변경 수/년 |")
    print("|---|---|---|---|---|---|---|---|")
    for r in result["roi"]:
        roi_txt = "N/A" if r["roi_pct"] is None else f"{r['roi_pct']:.0f}%"
        print(f"| {r['system']} 대 {r['baseline']} | {won(r['extra_build'])} | {won(r['yearly_saving'])} | "
              f"{won(r['net_benefit'])} | {roi_txt} | {r.get('payback_years', '-')} | "
              f"{r['breakeven']['questions_per_year'] or '-'} | {r['breakeven']['changes_per_year'] or '-'} |")
    for key, rows in result["sensitivity"].items():
        print(f"\n민감도 {key} (순편익, 상위 5개):")
        for r in rows[:5]:
            print(f"  {r['assumption']}: x0.5 {won(r['x0.5'])} / x2 {won(r['x2'])}")
    print(f"\n결과: {args.out}")


if __name__ == "__main__":
    main()
