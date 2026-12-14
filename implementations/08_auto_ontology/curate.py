"""자동 생성된 의미 모델에 사람이 공식 정의를 등록하고 인증한다 — 20장.

    python curate.py            # 아래 두 SQL 속성을 검증 → 등록 → 인증
    python curate.py --undo     # 이 스크립트가 등록한 SQL 속성을 지운다

웹 UI에서 SQL 속성을 만들고 [Certify]를 누르는 것과 같은 일을 공개 API(/api/sql-attributes)로 한다.
등록 전에 /api/sql-attributes/validate로 식이 카탈로그에 맞는지 먼저 확인한다.

등록하는 정의 (22장 규칙과 데이터 설계)
  1. 공식 불량률 v2 (R-01, R-03) — 용어 Inspection
  2. MES 라인의 ERP 공장 코드 (PT=F100, GM=F200, CW=F300) — 용어 Production Line
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ao_api  # noqa: E402

DEFINITIONS = [
    {
        "term": "Inspection",
        "name": "공식 불량률 v2 (Official Defect Rate)",
        "description": (
            "품질관리부 공식 불량률(규칙 R-01, 2026-09-01부터). 유효한 최초 검사 중 불합격 건수를 "
            "유효한 최초 검사 건수로 나눈다. 재검사와 무효 검사는 분자와 분모에서 모두 뺀다. "
            "설비별로 볼 때는 검사 LOT를 생산 실적 LOT와 조인해 생산 실적의 설비로 묶고, "
            "공장별로 볼 때는 설비의 라인 plant_code를 ERP 공장 코드로 바꿔 묶는다. "
            "월간 검사가 5건 미만인 설비는 불량률 순위에서 뺀다(R-03). "
            "생산 실적의 qty_defect_reported로 계산한 값은 현장 집계이며 공식 불량률이 아니다. "
            "Official defect rate: failed valid first inspections / valid first inspections."
        ),
        "expression": (
            "SELECT 1.0 * COUNT(*) FILTER (WHERE i.result = 'FAIL') / NULLIF(COUNT(*), 0) "
            "AS official_defect_rate "
            "FROM qms.inspection AS i "
            "JOIN mes.production_event AS pe ON pe.lot_no = i.lot_no "
            "WHERE i.is_valid AND NOT i.is_reinspection"
        ),
    },
    {
        "term": "Production Line",
        "name": "ERP 공장 코드 (ERP Factory Code of Line)",
        "description": (
            "MES 라인의 plant_code를 ERP 공장 코드로 바꾼 값. PT=F100(평택공장), GM=F200(구미공장), "
            "CW=F300(창원공장). MES 데이터를 공장별로 묶을 때는 이 대응을 쓴다. "
            "MES 설비의 erp_asset_no는 비어 있는 설비가 있어, 이 값으로 ERP 자산을 거쳐 공장을 정하면 그 설비의 실적이 빠진다. "
            "Maps MES plant_code to ERP factory_code."
        ),
        "expression": (
            "SELECT CASE l.plant_code WHEN 'PT' THEN 'F100' WHEN 'GM' THEN 'F200' "
            "WHEN 'CW' THEN 'F300' END AS factory_code FROM mes.line AS l"
        ),
    },
]


def term_ids(s) -> dict[str, str]:
    r = s.get(f"{ao_api.BASE}/api/terms", params={"limit": 100}, timeout=30)
    r.raise_for_status()
    body = r.json()
    rows = body.get("data") or body.get("terms") or body
    return {t["name"]: t["id"] for t in rows}


def existing(s, ids: dict[str, str]) -> dict[str, dict]:
    out = {}
    for tid in ids.values():
        r = s.get(f"{ao_api.BASE}/api/terms/{tid}/sql-attributes", timeout=30)
        r.raise_for_status()
        body = r.json()
        out.update({a["name"]: a for a in (body.get("data") if isinstance(body, dict) else body) or []})
    return out


def main(undo: bool) -> None:
    s = ao_api.session()
    ids = term_ids(s)
    have = existing(s, ids)
    if undo:
        for d in DEFINITIONS:
            if d["name"] in have:
                s.delete(f"{ao_api.BASE}/api/sql-attributes/{have[d['name']]['id']}", timeout=30).raise_for_status()
                print("삭제:", d["name"])
        return
    for d in DEFINITIONS:
        tid = ids[d["term"]]
        v = s.post(f"{ao_api.BASE}/api/sql-attributes/validate", timeout=60,
                   json={"expression": d["expression"], "term_id": tid})
        print(f"검증 {d['name']}: HTTP {v.status_code} {json.dumps(v.json(), ensure_ascii=False)[:200]}")
        v.raise_for_status()
        if d["name"] in have:
            aid = have[d["name"]]["id"]
        else:
            c = s.post(f"{ao_api.BASE}/api/sql-attributes", timeout=60, json={
                "name": d["name"], "description": d["description"],
                "expression": d["expression"], "term_id": tid, "source": "manual"})
            c.raise_for_status()
            aid = c.json()["data"]["id"] if "data" in c.json() else c.json()["id"]
        p = s.patch(f"{ao_api.BASE}/api/sql-attributes/{aid}", json={"certified": True}, timeout=30)
        p.raise_for_status()
        print(f"등록·인증: {d['name']} (용어 {d['term']})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--undo", action="store_true")
    main(ap.parse_args().undo)
