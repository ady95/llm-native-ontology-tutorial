"""벤치마크 집계표 — 39장.

    python experiments/benchmark_roi/scorecard.py      # results/scorecard.json 생성, 표 출력

새로 측정하지 않는다. 저장된 결과 파일(jsonl)을 읽어 다음을 계산한다.
  - 시스템별 평균 점수와 95% 신뢰구간: 질문을 단위로 다시 뽑는 부트스트랩(10,000번, 시드 고정).
    한 질문의 반복 실행(3회)은 서로 독립이 아니므로, 질문마다 평균을 낸 뒤 질문을 다시 뽑는다.
  - 두 시스템의 차이와 그 신뢰구간: 같은 질문끼리 짝지어 다시 뽑는다(짝지은 부트스트랩).
  - 템플릿별 평균, 식별자 함정 설비(trap) 묶음과 아닌 묶음, 1점 미만 실행 수, 입력 토큰, 지연시간 P50·P95.
손으로 쓴 공통 세트(seed_v0, 12문항)도 같은 방식으로 신뢰구간을 내어 문항 수에 따른 폭을 비교한다.
"""
from __future__ import annotations

import json
import random
import statistics
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "benchmark" / "results"
OUT = Path(__file__).resolve().parent / "results" / "scorecard.json"
B = 10_000

# (표시 이름, bench_v1 결과, 같은 시스템의 seed_v0 결과)
SYSTEMS = [
    ("B3 Agentic RAG + SQL", "b3_bench_v1_20261219-100301", "b3_20261218-182942"),
    ("B5 Agent Skills", "b5_bench_v1_20261219-100301", "b5_20261211-174529"),
    ("B9 온톨로지 객체 API", "b9_bench_v1_20261219-100302", "b9_20261218-184742"),
]
PAIRS = [(2, 0), (2, 1), (1, 0)]  # B9-B3, B9-B5, B5-B3


def load(stem: str) -> list[dict]:
    path = RES / f"{stem}.jsonl"
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def per_question(rows: list[dict]) -> dict[str, float]:
    by = defaultdict(list)
    for r in rows:
        if r["score"] is not None:
            by[r["id"]].append(r["score"])
    return {q: statistics.mean(v) for q, v in by.items()}


def boot(values: list[float], rng: random.Random) -> tuple[float, float]:
    n = len(values)
    means = sorted(statistics.fmean(rng.choices(values, k=n)) for _ in range(B))
    return means[int(0.025 * B)], means[int(0.975 * B) - 1]


def pct(values: list[float], q: float) -> float:
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def describe(rows: list[dict], meta: dict, rng: random.Random) -> dict:
    pq = per_question(rows)
    lo, hi = boot(list(pq.values()), rng)
    runs = sorted({r["run"] for r in rows})
    out = {"questions": len(pq), "runs": len(runs), "mean": round(statistics.fmean(pq.values()), 3),
           "ci95": [round(lo, 3), round(hi, 3)],
           "per_run": [round(statistics.fmean(r["score"] for r in rows if r["run"] == k and r["score"] is not None), 3)
                       for k in runs],
           "below_1_runs": sum(r["score"] is not None and r["score"] < 1 for r in rows), "total_runs": len(rows),
           "input_tokens": round(statistics.fmean(r["input_tokens"] for r in rows)),
           "output_tokens": round(statistics.fmean(r["output_tokens"] for r in rows)),
           "tool_calls": round(statistics.fmean(r["tool_calls"] for r in rows), 1),
           "p50_s": round(pct([r["latency_s"] for r in rows], 0.5), 1),
           "p95_s": round(pct([r["latency_s"] for r in rows], 0.95), 1)}
    if meta:
        groups = defaultdict(list)
        for q, s in pq.items():
            groups[f"template:{meta[q]['template']}"].append(s)
            if meta[q]["template"] in ("maint_cost", "pm_overdue"):
                groups["trap" if meta[q]["trap"] else "no_trap"].append(s)
        out["groups"] = {k: {"n": len(v), "mean": round(statistics.fmean(v), 3)} for k, v in sorted(groups.items())}
    return out


def paired(a: dict[str, float], b: dict[str, float], rng: random.Random) -> dict:
    qs = sorted(set(a) & set(b))
    d = [a[q] - b[q] for q in qs]
    lo, hi = boot(d, rng)
    return {"n": len(qs), "diff": round(statistics.fmean(d), 3), "ci95": [round(lo, 3), round(hi, 3)],
            "better": sum(x > 0 for x in d), "worse": sum(x < 0 for x in d), "same": sum(x == 0 for x in d)}


def main() -> None:
    meta = {q["id"]: q for q in yaml.safe_load((ROOT / "benchmark/questions/bench_v1.yaml")
                                               .read_text(encoding="utf-8"))["questions"]}
    rng = random.Random(20261219)
    result = {"bench_v1": {}, "seed_v0": {}, "paired_bench_v1": {}, "paired_seed_v0": {}}
    pqs = {"bench_v1": [], "seed_v0": []}
    for name, bench, seed in SYSTEMS:
        for key, stem, m in (("bench_v1", bench, meta), ("seed_v0", seed, None)):
            rows = load(stem)
            result[key][name] = {"file": stem, **describe(rows, m, rng)}
            pqs[key].append(per_question(rows))
    for key in ("bench_v1", "seed_v0"):
        for i, j in PAIRS:
            label = f"{SYSTEMS[i][0].split()[0]} - {SYSTEMS[j][0].split()[0]}"
            result[f"paired_{key}"][label] = paired(pqs[key][i], pqs[key][j], rng)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    for key in ("bench_v1", "seed_v0"):
        print(f"\n## {key}")
        print("| 시스템 | 문항 | 평균 | 95% 구간 | 회차별 | 1점 미만 | 입력 토큰 | P50 | P95 |")
        print("|---|---|---|---|---|---|---|---|---|")
        for name, r in result[key].items():
            print(f"| {name} | {r['questions']} | {r['mean']:.3f} | {r['ci95'][0]:.3f}~{r['ci95'][1]:.3f} | {r['per_run']} | "
                  f"{r['below_1_runs']}/{r['total_runs']} | {r['input_tokens']:,} | {r['p50_s']} | {r['p95_s']} |")
        for label, p in result[f"paired_{key}"].items():
            print(f"  {label}: {p['diff']:+.3f} ({p['ci95'][0]:+.3f}~{p['ci95'][1]:+.3f}), "
                  f"나음 {p['better']} / 못함 {p['worse']} / 같음 {p['same']} (문항 {p['n']})")
    print("\n## bench_v1 묶음별 평균")
    groups = sorted({g for r in result["bench_v1"].values() for g in r["groups"]})
    print("| 묶음 | " + " | ".join(n.split()[0] for n, *_ in SYSTEMS) + " |")
    for g in groups:
        cells = [f"{result['bench_v1'][n]['groups'][g]['mean']:.3f}" for n, *_ in SYSTEMS]
        print(f"| {g} (n={result['bench_v1'][SYSTEMS[0][0]]['groups'][g]['n']}) | " + " | ".join(cells) + " |")
    print(f"\n결과: {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
