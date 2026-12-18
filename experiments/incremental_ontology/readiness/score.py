"""진단 결과를 데이터셋의 이상 목록(anomalies.json)과 대조한다 (37장).

    python experiments/incremental_ontology/readiness/score.py experiments/incremental_ontology/results/readiness.json

검사마다 찾은 이상과 이상 목록에 없는 발견(그 밖)을 센다. 그 밖이 모두 틀린 것은 아니다.
목록은 생성기가 일부러 심은 것만 적었고, 생성 과정에서 생긴 위반은 없다 (14-2의 R-06 5건처럼).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ANOMALIES = ROOT / "datasets/manufacturing/generated/anomalies.json"


def targets(a: dict) -> set[str]:
    """이상 하나를 가리키는 키들. 같은 이상을 다른 열로 볼 수 있다 (설비 ID, 자산번호)."""
    d = a["detail"]
    if a["type"] == "missing_relationship":
        eq = re.match(r"(E-\d+)", a["description"]).group(1)
        return {f"{eq}/{d['part_no']}"}
    keys = {d[k] for k in ("equipment_id", "order_id", "request_id") if k in d}
    if a["type"] in ("missing_identifier", "stale_identifier"):
        keys.add(d["correct_value"])
    return keys


def key_of(f: dict) -> str:
    return f"{f['key']}/{f['detail']}" if f["check"].startswith("components_by_type") else f["key"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("result")
    ap.add_argument("--out")
    args = ap.parse_args()
    res = json.loads(Path(args.result).read_text(encoding="utf-8"))
    anomalies = json.loads(ANOMALIES.read_text(encoding="utf-8"))
    findings = [f for st in res["stages"].values() for f in st["findings"]]
    checks = sorted({f["check"] for f in findings})
    rows = []
    for chk in checks:
        fs = [f for f in findings if f["check"] == chk]
        keys = {key_of(f) for f in fs}
        hit = [a["id"] for a in anomalies if targets(a) & keys]
        matched = {k for a in anomalies for k in targets(a)} & keys
        rows.append({"check": chk, "findings": len(fs), "distinct_keys": len(keys),
                     "anomalies": hit, "other": sorted(keys - matched)})
    by_type: dict[str, dict] = {}
    for a in anomalies:
        t = by_type.setdefault(a["type"], {"count": 0, "found_by": {}})
        t["count"] += 1
        for r in rows:
            if a["id"] in r["anomalies"]:
                t["found_by"][r["check"]] = t["found_by"].get(r["check"], 0) + 1
    out = {"anomalies": len(anomalies), "checks": rows, "by_type": by_type}
    for r in rows:
        other = r["other"][:6] + (["..."] if len(r["other"]) > 6 else [])
        print(f"{r['check']:<34} 발견 {r['distinct_keys']:>3}  이상 {len(r['anomalies']):>2} "
              f"{','.join(r['anomalies'])}  그 밖 {len(r['other'])} {' '.join(other)}")
    print()
    for t, v in by_type.items():
        print(f"{t:<32} {v['count']}  " + ", ".join(f"{k} {n}" for k, n in v["found_by"].items()))
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
