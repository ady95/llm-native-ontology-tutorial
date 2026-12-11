"""SHACL로 RDF 데이터를 검증한다 — 14-2, 14-3.

    python implementations/06_rdf_owl/build_rdf.py        # data/mfg-data.ttl
    python implementations/06_rdf_owl/shacl_validate.py   → results/shacl_<시각>.json

1) 깨끗한 데이터 검증: 위반을 규칙별로 세고, 10장 감사 스크립트와 같은 기준의 SQL 결과,
   데이터셋의 이상치 목록(anomalies.json)과 대조한다.
2) 13장의 오류 6종을 넣고 추론 없이 / RDFS 추론 후 검증해 무엇이 새로 드러나는지 본다.
"""
from __future__ import annotations

import collections
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from pyshacl import validate
from rdflib import RDF, Graph, Namespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
from benchmark.evaluators.seed_v0 import anomalies  # noqa: E402
from common.database.db import connect  # noqa: E402
from owl_reason import faults  # noqa: E402  (13장과 같은 오류를 쓴다)

SH = Namespace("http://www.w3.org/ns/shacl#")
ID = "https://example.org/ai-mfg/id/"


def load(path: str) -> Graph:
    g = Graph()
    g.parse(HERE / path)
    return g


ONTO = load("ontology/mfg.ttl")
SHAPES = load("shapes/mfg-shapes.ttl")


def run(data: Graph, inference: str = "none") -> dict:
    t = time.perf_counter()
    conforms, report, _ = validate(data, shacl_graph=SHAPES, ont_graph=ONTO, inference=inference,
                                   allow_warnings=True)
    sec = round(time.perf_counter() - t, 2)
    found = set()
    for r in report.subjects(RDF.type, SH.ValidationResult):
        msg = str(report.value(r, SH.resultMessage))
        sev = str(report.value(r, SH.resultSeverity)).rsplit("#", 1)[-1]
        found.add((msg.split()[0], str(report.value(r, SH.focusNode)).replace(ID, ""), sev, msg))
    return {"conforms": conforms, "seconds": sec, "results": found}


def summarize(found: set) -> dict:
    by = collections.Counter(k for k, _, _, _ in found)
    return dict(sorted(by.items()))


def expected_approval_violations() -> set[str]:
    """10장 maintenance-compliance 감사 스크립트와 같은 기준을 SQL로 다시 계산한다."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT order_id FROM cmms.maintenance_order
            WHERE cost_krw >= CASE WHEN requested_at >= '2026-10-01' THEN 3000000 ELSE 5000000 END
              AND (COALESCE(approved_by, '') = ''
                   OR (line_stopped AND approved_at > completed_at + interval '24 hours')
                   OR (NOT line_stopped AND approved_at > completed_at))""")
        return {f"mo/{r[0]}" for r in cur.fetchall()}


def main() -> None:
    data = load("data/mfg-data.ttl")
    res: dict = {}

    clean = run(data)
    rules = {"R-04", "R-06"}
    got = {f for k, f, _, _ in clean["results"] if k in rules}
    exp = expected_approval_violations()
    anomaly_targets = {}
    for a in anomalies():
        d = a["detail"]
        anomaly_targets[a["id"]] = (f"equipment/{d['equipment_id']}" if a["type"] in ("stale_identifier", "missing_identifier")
                                    else f"mo/{d['order_id']}" if a["type"].startswith("approval")
                                    else None)
    focus_all = {f for _, f, _, _ in clean["results"]}
    res["clean"] = {
        "conforms": clean["conforms"], "seconds": clean["seconds"], "by_rule": summarize(clean["results"]),
        "approval_found": len(got), "approval_expected_sql": len(exp),
        "approval_missing": sorted(exp - got), "approval_extra": sorted(got - exp),
        "anomalies": {k: (v in focus_all if v else "범위 밖") for k, v in anomaly_targets.items()},
        "messages": sorted(m for _, _, _, m in clean["results"]),
    }
    print("clean", json.dumps({k: v for k, v in res["clean"].items() if k != "messages"}, ensure_ascii=False))

    t = time.perf_counter()
    clean_rdfs = run(data, "rdfs")
    res["clean_rdfs"] = {"seconds": clean_rdfs["seconds"], "by_rule": summarize(clean_rdfs["results"])}
    print("clean rdfs", res["clean_rdfs"], round(time.perf_counter() - t, 2))

    base = {"none": clean["results"], "rdfs": clean_rdfs["results"]}
    res["faults"] = {}
    for name, (add, remove) in faults(data).items():
        out = {}
        for inf in ("none", "rdfs"):
            g = load("data/mfg-data.ttl")
            for tr in remove:
                g.remove(tr)
            for tr in add:
                g.add(tr)
            r = run(g, inf)
            new = sorted(f"{k} {f}" for k, f, _, _ in r["results"] - base[inf])
            out[inf] = {"seconds": r["seconds"], "new": new}
        res["faults"][name] = out
        print(name, json.dumps(out, ensure_ascii=False))

    d = HERE / "results"
    d.mkdir(exist_ok=True)
    p = d / f"shacl_{datetime.now():%Y%m%d-%H%M%S}.json"
    p.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", p.relative_to(HERE.parents[1]))


if __name__ == "__main__":
    main()
