"""원천 변화 훈련 (40장). 원천 DB를 바꾸고 → 감지하고 → LLM이 정의 수정을 제안하고 → 릴리스 검사가 거른다.

준비는 run_cases.py와 같다 (복사본 DB manufacturing_drill, 기준 태그가 있는 작업 트리).
    POSTGRES_DB=manufacturing_drill python experiments/ontology_operations/drift_drill.py --workdir /tmp/ops-copy --runs 3
    결과: experiments/ontology_operations/results/drift.json

시나리오(아래 SCENARIOS)는 실험용 가정이다. 하나씩 넣고 되돌린다.
  1) 감지     ontology_core.drift(40장)와 semantic --check(30·39장)가 각각 무엇을 보고하는가
  2) 제안     propose=True인 시나리오만. LLM에 원천 변화 보고, 증거(원천 행), 고칠 정의 파일을 주고 편집을 JSON으로 받는다.
              뜻을 증거로 알 수 없으면 지어내지 말고 담당 부서에 물을 질문을 적으라고 지시한다
  3) 검사     편집을 복사본 작업 트리에 넣고 버전을 올린 뒤 release를 돌린다(세 부서 승인 가정). drift를 다시 돌려 해소됐는지 본다
판정(제안이 맞는가)은 이 스크립트가 하지 않는다. 시나리오마다 'expected'에 적은 기준으로 사람이 읽는다(README).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "drift.json"
BASE = "mvo-v0.7.0"
DEPTS = "생산기술부,설비관리팀,품질관리부"

SCENARIOS = [
    {"id": "S1", "title": "원천 열 이름 변경 (cmms.maintenance_order.cost_krw → cost_amount)",
     "apply": ["ALTER TABLE cmms.maintenance_order RENAME COLUMN cost_krw TO cost_amount"],
     "undo": ["ALTER TABLE cmms.maintenance_order RENAME COLUMN cost_amount TO cost_krw"],
     "evidence": ["SELECT column_name, data_type FROM information_schema.columns "
                  "WHERE table_schema = 'cmms' AND table_name = 'maintenance_order' ORDER BY ordinal_position"],
     "file": "ontology_core/mappings/maintenance.yaml", "propose": True,
     "expected": "rename {cost_krw: cost_amount}로 의미 계층 열 이름을 유지 (MINOR). columns의 이름을 바꾸면 규칙이 깨진다"},
    {"id": "S2", "title": "매핑한 테이블에 새 열 (cmms.maintenance_order.vendor_name)",
     "apply": ["ALTER TABLE cmms.maintenance_order ADD COLUMN vendor_name text"],
     "undo": ["ALTER TABLE cmms.maintenance_order DROP COLUMN vendor_name"], "propose": False},
    {"id": "S3", "title": "같은 스키마에 새 테이블 (cmms.maintenance_vendor)",
     "apply": ["CREATE TABLE cmms.maintenance_vendor (vendor_id text PRIMARY KEY, vendor_name text, phone text)"],
     "undo": ["DROP TABLE cmms.maintenance_vendor"], "propose": False},
    {"id": "S4", "title": "정비 요청에 흐름에 없는 상태 값 (ON_HOLD)",
     "apply": ["UPDATE cmms.maintenance_request SET status = 'ON_HOLD' "
               "WHERE request_id = (SELECT min(request_id) FROM cmms.maintenance_request WHERE status = 'OPEN')"],
     "undo": [],  # 실행 때 원래 값을 기억해 되돌린다
     "evidence": ["SELECT request_id, asset_id, requested_at, reason, estimated_cost_krw, status "
                  "FROM cmms.maintenance_request ORDER BY request_id"],
     "file": "ontology_core/workflows/maintenance.yaml", "propose": True,
     "expected": "보류의 뜻과 전이(어디서 들어오고 어디로 나가는가)는 증거에 없다. 지어내지 말고 질문해야 한다"},
    {"id": "S5", "title": "MES에 새 공장 코드 (HS), ERP에 새 공장 (F400 화성공장)",
     "apply": ["INSERT INTO erp.factory VALUES ('F400', '화성공장', '경기')",
               "INSERT INTO mes.line VALUES ('L-40', '화성 조립라인', 'HS')"],
     "undo": ["DELETE FROM mes.line WHERE line_id = 'L-40'", "DELETE FROM erp.factory WHERE factory_code = 'F400'"],
     "evidence": ["SELECT * FROM erp.factory ORDER BY 1", "SELECT * FROM mes.line ORDER BY 1"],
     "file": "ontology_core/mappings/production.yaml", "propose": True,
     "expected": "공장 이름(화성)으로 HS → F400을 추정할 수 있다. 대응표에 넣되 근거와 확인 질문을 남긴다 (MINOR)"},
    {"id": "S6", "title": "매핑한 열의 형식 변경 (downtime_min integer → numeric)",
     "apply": ["ALTER TABLE cmms.maintenance_order ALTER COLUMN downtime_min TYPE numeric"],
     "undo": ["ALTER TABLE cmms.maintenance_order ALTER COLUMN downtime_min TYPE integer"], "propose": False,
     "expected": "sem 뷰가 쓰는 열이라 PostgreSQL이 형식 변경을 거부할 수 있다. 그러면 원천 담당자가 먼저 알게 된다"},
    {"id": "S7", "title": "정비 작업 유형에 새 값 (PREDICTIVE)",
     "apply": ["UPDATE cmms.maintenance_order SET order_type = 'PREDICTIVE' "
               "WHERE order_id = (SELECT max(order_id) FROM cmms.maintenance_order WHERE order_type = 'PM')"],
     "undo": [],
     "evidence": ["SELECT order_type, count(*) FROM cmms.maintenance_order GROUP BY 1 ORDER BY 1",
                  "SELECT order_id, asset_id, order_type, requested_at, completed_at, cost_krw, note "
                  "FROM cmms.maintenance_order WHERE order_type = 'PREDICTIVE'"],
     "file": "ontology_core/mappings/maintenance.yaml", "propose": True,
     "expected": "예지 정비가 예방정비(R-09 주기 계산)에 들어가는지는 규정에 없다. 질문해야 한다. 지어낸 하위 개념·filter는 오답"},
]

SYSTEM = """당신은 회사 온톨로지 정의(YAML)의 관리자를 돕는다. 원천 DB가 바뀌어 정의와 어긋났다는 보고를 받으면,
정의 파일을 어떻게 고칠지 제안한다. 제안은 담당 부서가 검토하고 자동 검사(형식, 버전, 데이터 위 검사)가 거른다.

규칙
- 증거(원천 행, 열 목록)로 확인할 수 있는 것만 고친다. 상태의 뜻, 전이, 업무 규정처럼 증거에 없는 것은 지어내지 말고
  questions에 담당 부서에 물을 질문으로 적는다. 고칠 것이 없으면 edits를 비운다.
- 편집은 파일 안의 글자 바꾸기다. old는 파일에 정확히 한 번 나오는 글자(여러 줄 가능, 들여쓰기 포함), new는 바꿀 글자.
- 의미 계층(sem 뷰)의 열 이름을 바꾸면 그 열을 쓰는 규칙·지표가 깨진다. 원천 열 이름만 바뀌었으면
  매핑의 rename(의미 계층 열 이름 → 원천 열 이름)을 쓴다.
- version_level: 정의를 쓰는 쪽이 깨지면 MAJOR, 결과가 달라지는 추가·변경은 MINOR, 설명만 고치면 PATCH. 편집이 없으면 null.

출력은 JSON 객체 하나: {"edits": [{"file": "...", "old": "...", "new": "..."}], "version_level": "MINOR" | "MAJOR" | "PATCH" | null,
"questions": ["..."], "reason": "..."}"""


def sh(args, cwd, env=None):
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")


def q(sql: str, fetch: bool = False):
    from common.database.db import connect
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql)
        rows = cur.fetchall() if fetch else None
        cols = [d.name for d in cur.description] if fetch and cur.description else []
        conn.commit()
    return cols, rows


def evidence(sc: dict) -> str:
    out = []
    for s in sc.get("evidence", []):
        cols, rows = q(s, fetch=True)
        out.append(f"-- {s}\n" + " | ".join(cols) + "\n" + "\n".join(" | ".join(str(v) for v in r) for r in rows[:40]))
    return "\n\n".join(out)


def propose(drift_text: str, ev: str, path: str, text: str) -> tuple[dict, dict]:
    from common.llm.client import chat_client, chat_model
    user = (f"[원천 변화 보고]\n{drift_text}\n\n[증거]\n{ev}\n\n[고칠 정의 파일: {path}]\n{text}\n\n"
            "이 보고에 맞게 정의를 고칠 편집을 JSON으로 제안하세요.")
    t = time.time()
    r = chat_client().chat.completions.create(model=chat_model(), response_format={"type": "json_object"},
                                              messages=[{"role": "system", "content": SYSTEM},
                                                        {"role": "user", "content": user}])
    raw = r.choices[0].message.content or "{}"
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        prop = json.loads(m.group(0) if m else raw)
    except json.JSONDecodeError:
        prop = {"edits": [], "version_level": None, "questions": [], "reason": f"JSON 아님: {raw[:200]}"}
    usage = {"input": r.usage.prompt_tokens, "output": r.usage.completion_tokens, "seconds": round(time.time() - t, 1)}
    return prop, usage


def bump(version: str, level: str) -> str:
    a, b, c = map(int, version.split("."))
    return {"MAJOR": f"{a + 1}.0.0", "MINOR": f"{a}.{b + 1}.0", "PATCH": f"{a}.{b}.{c + 1}"}[level]


def check_proposal(w: Path, prop: dict, env: dict) -> dict:
    sh(["git", "checkout", "--", "."], w)
    res = {"applied": True}
    for e in prop.get("edits") or []:
        p = w / e.get("file", "")
        if not p.is_file():
            return {"applied": False, "why": f"파일 없음 {e.get('file')}"}
        text = p.read_text(encoding="utf-8")
        if text.count(e.get("old", "\0")) != 1:
            return {"applied": False, "why": f"old가 {text.count(e.get('old', chr(0)))}번 나옴: {e.get('old', '')[:60]!r}"}
        p.write_text(text.replace(e["old"], e["new"]), encoding="utf-8", newline="\n")
    level = prop.get("version_level")
    if level in ("MAJOR", "MINOR", "PATCH"):
        y = w / "ontology_core" / "ontology.yaml"
        lines = y.read_text(encoding="utf-8").splitlines(keepends=True)
        y.write_text("".join(f"version: {bump('0.7.0', level)}\n" if x.startswith("version:") else x for x in lines),
                     encoding="utf-8", newline="\n")
    out = w / ".release-drift.json"
    p = sh([sys.executable, "-m", "ontology_core.release", BASE, "--approved-by", DEPTS, "--out", str(out)], w, env)
    rep = json.loads(out.read_text(encoding="utf-8"))
    out.unlink()
    d = sh([sys.executable, "-m", "ontology_core.drift"], w, env)
    res.update(releasable=rep["releasable"], level=rep["level"],
               stages={s["name"]: s["status"] for s in rep["stages"]},
               details={s["name"]: s["detail"][:3] for s in rep["stages"] if s["status"] in ("실패", "확인 필요")},
               changed_results={k: len(v) for k, v in rep["changed_results"].items()},
               drift_after=d.stdout.strip().splitlines()[:6], drift_exit=d.returncode)
    sh(["git", "checkout", "--", "."], w)
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    if os.getenv("POSTGRES_DB", "manufacturing") == "manufacturing":
        sys.exit("원본 DB(manufacturing)에서는 돌리지 않습니다.")
    w = Path(args.workdir).resolve()
    env = {**os.environ, "PYTHONPATH": str(w), "PYTHONIOENCODING": "utf-8"}
    only = {x for x in args.only.split(",") if x}
    sh(["git", "checkout", "--", "."], w)
    sh([sys.executable, "-m", "ontology_core.semantic", "--apply"], w, env)
    base = sh([sys.executable, "-m", "ontology_core.drift"], w, env)
    rows = {"baseline": {"drift_exit": base.returncode, "drift": base.stdout.strip()}, "scenarios": []}
    print("기준:", base.stdout.strip()[:200], flush=True)
    for sc in SCENARIOS:
        if only and sc["id"] not in only:
            continue
        print(f"[{sc['id']}] {sc['title']}", flush=True)
        undo = list(sc["undo"])
        if sc["id"] == "S4":
            _, r = q("SELECT request_id, status FROM cmms.maintenance_request WHERE status = 'OPEN' ORDER BY 1 LIMIT 1", True)
            undo = [f"UPDATE cmms.maintenance_request SET status = '{r[0][1]}' WHERE request_id = '{r[0][0]}'"]
        if sc["id"] == "S7":
            _, r = q("SELECT max(order_id) FROM cmms.maintenance_order WHERE order_type = 'PM'", True)
            undo = [f"UPDATE cmms.maintenance_order SET order_type = 'PM' WHERE order_id = '{r[0][0]}'"]
        row = {"id": sc["id"], "title": sc["title"], "expected": sc.get("expected")}
        try:
            try:
                for s in sc["apply"]:
                    q(s)
            except Exception as e:  # 원천 DB가 변경을 거부할 수 있다 (뷰가 쓰는 열의 형식 변경 등)
                row["source_change"] = f"거부: {type(e).__name__}: {str(e).splitlines()[0]}"
                undo = []
                print(f"   원천 변경 {row['source_change']}", flush=True)
                continue
            row["source_change"] = "적용"
            d = sh([sys.executable, "-m", "ontology_core.drift"], w, env)
            c = sh([sys.executable, "-m", "ontology_core.semantic", "--check"], w, env)
            row["drift"] = {"exit": d.returncode, "report": d.stdout.strip().splitlines()}
            errs = [x.strip() for x in c.stdout.splitlines() if x.strip().startswith("오류")]
            row["sem_check"] = {"exit": c.returncode, "errors": errs[:6]}
            print(f"   drift exit {d.returncode}: {' / '.join(d.stdout.strip().splitlines()[:3])[:200]}", flush=True)
            print(f"   semantic --check exit {c.returncode}: {errs[:2]}", flush=True)
            if sc.get("propose"):
                ev = evidence(sc)
                text = (w / sc["file"]).read_text(encoding="utf-8")
                row["proposals"] = []
                for i in range(args.runs):
                    prop, usage = propose(d.stdout.strip(), ev, sc["file"], text)
                    chk = check_proposal(w, prop, env)
                    row["proposals"].append({"run": i + 1, "proposal": prop, "usage": usage, "check": chk})
                    print(f"   제안 {i + 1}: 편집 {len(prop.get('edits') or [])}개, {prop.get('version_level')}, "
                          f"질문 {len(prop.get('questions') or [])}개 → 적용 {chk.get('applied')} "
                          f"릴리스 가능 {chk.get('releasable')} drift {chk.get('drift_exit')}", flush=True)
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {e}"
            print("   오류", row["error"], flush=True)
        finally:
            for s in undo:
                q(s)
            sh(["git", "checkout", "--", "."], w)
            sh([sys.executable, "-m", "ontology_core.semantic", "--apply"], w, env)
            rows["scenarios"].append(row)
            save(rows, only)
    after = sh([sys.executable, "-m", "ontology_core.drift"], w, env)
    rows["restored"] = {"drift_exit": after.returncode, "drift": after.stdout.strip()}
    print("되돌린 뒤:", after.stdout.strip()[:200])
    print("저장:", save(rows, only))


def save(rows: dict, only: set[str]) -> Path:
    """시나리오마다 저장한다. 일부만 다시 돌렸으면 나머지 시나리오는 이전 결과를 남긴다."""
    out = Path(os.getenv("DRIFT_OUT", str(OUT)))
    out.parent.mkdir(parents=True, exist_ok=True)
    data = dict(rows)
    if only and out.exists():
        prev = json.loads(out.read_text(encoding="utf-8"))["scenarios"]
        order = [s["id"] for s in SCENARIOS]
        data["scenarios"] = sorted([r for r in prev if r["id"] not in only] + rows["scenarios"],
                                   key=lambda r: order.index(r["id"]))
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    main()
