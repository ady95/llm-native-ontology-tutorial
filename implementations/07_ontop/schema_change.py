"""스키마 변경이 Ontop 매핑과 Auto Ontology 의미 모델에 주는 영향 — 21-3.

    python implementations/07_ontop/schema_change.py       → results/schema_change_<시각>.json

실험: mes.line.plant_code 컬럼 이름을 plant_cd로 바꾼다. 이 컬럼은
  - Ontop: 16장 매핑의 factory·line 매핑(VALUES 대응표)이 쓴다.
  - Auto Ontology: 20장에서 인증한 SQL 속성 "ERP 공장 코드"가 쓴다.
순서
  1) 이름 변경 직후: 실행 중인 Ontop(ontop-ext)에 질의, Auto Ontology에 질문
  2) Ontop 재시작, Auto Ontology 재수집(24시간 주기 대신 /ingest로 즉시) 후 다시 질의·질문
  3) 원래 이름으로 되돌리고 Ontop 재시작, Auto Ontology 재수집 — 실험 전 상태로 복구한다
전제: compare_ao.py의 ontop-ext가 떠 있고, Auto Ontology 실습 스택(ao-tutorial)과 API 토큰(20장)이 있다.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "implementations" / "08_auto_ontology"))
import ao_api  # noqa: E402
from common.database.db import connect  # noqa: E402
from compare_ao import URL, sparql_questions  # noqa: E402

QUESTION = "지난달 평택공장의 총 생산 수량은?"   # Q-L3-02, 정답 343,250
EXPECTED = 343250


def rename(old: str, new: str) -> None:
    with connect(autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(f"ALTER TABLE mes.line RENAME COLUMN {old} TO {new}")


def ontop_try(qid: str) -> dict:
    data = urllib.parse.urlencode({"query": sparql_questions()[qid]}).encode()
    req = urllib.request.Request(URL + "/sparql", data=data, method="POST")
    req.add_header("Accept", "application/sparql-results+json")
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            rows = json.loads(r.read())["results"]["bindings"]
            return {"http": 200, "rows": [{k: v["value"] for k, v in b.items()} for b in rows][:3],
                    "ms": round((time.perf_counter() - t) * 1000, 1)}
    except urllib.error.HTTPError as e:
        return {"http": e.code, "error": e.read().decode("utf-8", "replace")[:300]}
    except (urllib.error.URLError, ConnectionError) as e:
        return {"http": None, "error": f"{type(e).__name__}: {e}"[:300]}


def ontop_restart() -> dict:
    subprocess.run(["docker", "compose", "--profile", "ontop-ext", "restart", "ontop-ext"],
                   cwd=ROOT, check=True, capture_output=True)
    for _ in range(40):
        time.sleep(2)
        st = subprocess.run(["docker", "inspect", "-f", "{{.State.Status}} {{.State.Health.Status}}",
                             "llm-native-ontology-tutorial-ontop-ext-1"], capture_output=True, text=True).stdout.strip()
        if st.startswith("running") and st.endswith("healthy"):
            return {"state": st}
        if not st.startswith("running"):
            break
    logs = subprocess.run(["docker", "logs", "--tail", "40", "llm-native-ontology-tutorial-ontop-ext-1"],
                          capture_output=True, text=True)
    err = [x for x in (logs.stdout + logs.stderr).splitlines() if "ERROR" in x or "Exception" in x]
    return {"state": st, "errors": [e[:300] for e in err[:5]]}


def parsed_count() -> int:
    r = subprocess.run(["docker", "logs", "ao-tutorial-ingestion-service-1"], capture_output=True, text=True)
    return (r.stdout + r.stderr).count("Data ingestion finished")


def ao_ingest() -> float:
    t = time.perf_counter()
    before = parsed_count()
    subprocess.run(["docker", "exec", "ao-tutorial-ingestion-service-1", "python", "-c",
                    "import json,urllib.request as u; r=u.Request('http://localhost:3002/ingest',"
                    "data=json.dumps({'database':'manufacturing'}).encode(),"
                    "headers={'Content-Type':'application/json'}); print(u.urlopen(r).read())"],
                   check=True, capture_output=True)
    for _ in range(60):
        time.sleep(2)
        if parsed_count() > before:
            time.sleep(3)  # 임베딩과 마무리 기록
            return round(time.perf_counter() - t, 1)
    raise SystemExit("재수집이 끝나지 않았습니다")


def ao_try() -> dict:
    r = ao_api.ask(QUESTION)
    a = r["answer"] or {}
    rows = a.get("sql_response_from_db") or []
    return {"response": (a.get("response") or "")[:300], "sql": (a.get("sql_code") or "")[:500],
            "rows": rows[:2], "correct": str(EXPECTED) in json.dumps(rows), "error": r["error"],
            "latency_s": r["latency_s"], "thoughts": (a.get("thoughts") or "")[:600]}


def ao_validate_certified() -> dict:
    s = ao_api.session()
    terms = s.get(f"{ao_api.BASE}/api/terms", params={"limit": 100}, timeout=30).json()["terms"]
    tid = next(t["id"] for t in terms if t["name"] == "Production Line")
    attrs = s.get(f"{ao_api.BASE}/api/terms/{tid}/sql-attributes", timeout=30).json()
    attrs = attrs.get("data", attrs) if isinstance(attrs, dict) else attrs
    a = next(x for x in attrs if x["name"].startswith("ERP 공장 코드"))
    v = s.post(f"{ao_api.BASE}/api/sql-attributes/validate", timeout=60,
               json={"expression": a["expression"], "term_id": tid})
    return {"name": a["name"], "certified": a.get("certified"), "validate_http": v.status_code,
            "validate": v.text[:300]}


def main() -> None:
    out = {"change": "mes.line.plant_code -> plant_cd", "question": QUESTION}
    out["before"] = {"ontop": ontop_try("Q-L3-02"), "ao": ao_try()}
    rename("plant_code", "plant_cd")
    try:
        out["after_rename"] = {"ontop_running": {q: ontop_try(q) for q in ("Q-L3-02", "Q-L2-01", "Q-L4-01")},
                               "ao_before_ingest": ao_try()}
        out["after_restart"] = {"ontop_restart": ontop_restart(), "ontop": ontop_try("Q-L3-02"),
                                "ao_ingest_s": ao_ingest(), "ao_certified_attr": ao_validate_certified()}
        out["after_restart"]["ao"] = [ao_try() for _ in range(3)]
    finally:
        rename("plant_cd", "plant_code")
        out["restore"] = {"ontop_restart": ontop_restart(), "ontop": ontop_try("Q-L3-02"),
                          "ao_ingest_s": ao_ingest()}
        out["restore"]["ao"] = ao_try()
    path = HERE / "results" / f"schema_change_{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1)[:6000])
    print("결과:", path.relative_to(ROOT))


if __name__ == "__main__":
    main()
