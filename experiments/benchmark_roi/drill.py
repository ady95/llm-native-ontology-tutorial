"""유지보수 훈련(drill) — 39장.

정의가 바뀌는 시나리오 셋을 복사본 저장소와 복사본 DB에 적용하고, 시스템마다 무엇이 깨지고 무엇이 그것을 잡는지 기록한다.
비교하는 쪽은 B5 Agent Skills(10장)와 온톨로지(ontology_core, 29~36장)다. B3은 문서와 스키마를 그때그때 읽으므로
고칠 정의 파일이 없다(정답률은 bench_v1 결과로 따로 본다).

    C1  공식 불량률 v3 (2026-11-01 시행, 표본 8개 미만 검사도 제외)      changes/C1-*.patch
    C2  원천 열 이름 변경 cmms.maintenance_order.cost_krw -> cost_amount   changes/C2-*.patch
    C3  정비 승인 기준 v3 (2026-11-01 시행, 200만 원 이상)                 changes/C3-*.patch

시나리오의 시행일은 변화가 데이터에 보이도록 기준 시각(2026-11-30) 전으로 잡은 가정이다. 실제 규정이 아니다.

준비 (원본 DB와 작업 트리는 건드리지 않는다):
    docker compose exec -T postgres createdb -U ontology manufacturing_drill
    docker compose exec -T postgres sh -c "pg_dump -U ontology manufacturing | psql -q -U ontology manufacturing_drill"
    git worktree add /tmp/drill-copy HEAD        # 또는 저장소를 통째로 복사
실행:
    POSTGRES_DB=manufacturing_drill python experiments/benchmark_roi/drill.py --workdir /tmp/drill-copy
    결과: experiments/benchmark_roi/results/drill.json (단계별 종료 코드와 요약 줄)
--keep C2 를 주면 C2를 고친 상태로 남겨 둔다(에이전트 재실행용). 되돌리기는 --reset C2.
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
CHANGES = HERE / "changes"
SKILLS = "implementations/05_agent_skills/skills"
AUDIT = f"{SKILLS}/maintenance-compliance/scripts/audit.py"
PRECHECK = f"{SKILLS}/maintenance-request/scripts/precheck.py"
DEFECT = f"{SKILLS}/quality-metrics/scripts/defect_rate.py"
NEW_REQ = '{"asset_id": "EQ-000101", "requested_by": "EMP-0014", "estimated_cost_krw": 2500000}'

# 단계 이름 -> (시스템, 명령). 명령은 --workdir에서 PYTHONPATH=workdir로 돈다.
CMDS = {
    "ioe.sem_check": ("IOE", ["-m", "ontology_core.semantic", "--check"]),
    "ioe.sem_apply": ("IOE", ["-m", "ontology_core.semantic", "--apply"]),
    "ioe.rule_orders": ("IOE", ["-m", "ontology_core.rule", "MaintenanceOrder", "--since", "2026-07-01"]),
    "ioe.rule_new": ("IOE", ["-m", "ontology_core.rule", "MaintenanceRequest", "--new", NEW_REQ]),
    "ioe.rule_test": ("IOE", ["-m", "ontology_core.rule", "--test"]),
    "ioe.metric_nov": ("IOE", ["-m", "ontology_core.metric", "OfficialDefectRate", "--period", "2026-11", "--by", "factory"]),
    "ioe.reconcile": ("IOE", ["-m", "ontology_core.metric", "--reconcile"]),
    "ioe.validate": ("IOE", ["-m", "ontology_core.validate"]),
    "b5.audit": ("B5", [AUDIT, "approvals", "--since", "2026-07-01"]),
    "b5.precheck": ("B5", [PRECHECK, "--asset", "EQ-000101", "--actor", "EMP-0014", "--cost", "2500000"]),
    "b5.defect_nov": ("B5", [DEFECT, "--month", "2026-11", "--by", "factory"]),
}


def summarize(out: str) -> str:
    """출력에서 판단에 필요한 줄만 고른다."""
    keep = []
    for line in out.splitlines():
        if re.search(r"(\[위반\]|위반 \d+건|승인 필요|승인 불필요|해당 없음|\[승인 필요\]|오류|Error|error|"
                     r"공장: \d|적용 버전|OK.*예제|예제 \d+|틀림|통과|오류 \d+건)", line):
            keep.append(line.strip()[:160])
    return " | ".join(keep[:8]) or (out.strip().splitlines() or [""])[-1][:160]


def run(workdir: Path, name: str, log: list, note: str = "") -> dict:
    system, args = CMDS[name]
    env = {**os.environ, "PYTHONPATH": str(workdir), "PYTHONIOENCODING": "utf-8"}
    t = time.time()
    p = subprocess.run([sys.executable, *args], cwd=workdir, env=env, capture_output=True, text=True, encoding="utf-8")
    row = {"step": name, "system": system, "note": note, "exit": p.returncode, "seconds": round(time.time() - t, 1),
           "summary": summarize(p.stdout + "\n" + p.stderr)}
    log.append(row)
    print(f"  [{system}] {name:<16} exit={p.returncode} {row['summary'][:150]}", flush=True)
    return row


def patch(workdir: Path, name: str, log: list, reverse: bool = False, only: str | None = None, skip: str | None = None):
    """changes/<name>.patch를 적용한다. only/skip으로 파일 하나만 넣거나 빼서 '일부만 고친' 상태를 만든다."""
    text = (CHANGES / f"{name}.patch").read_text(encoding="utf-8")
    parts = [p for p in re.split(r"(?m)^(?=diff --git )", text) if p.strip()]
    if only:
        parts = [p for p in parts if only in p.splitlines()[0]]
    if skip:
        parts = [p for p in parts if skip not in p.splitlines()[0]]
    args = ["git", "apply", "--whitespace=nowarn"] + (["-R"] if reverse else []) + ["-"]
    p = subprocess.run(args, cwd=workdir, input="".join(parts), text=True, encoding="utf-8", capture_output=True)
    files = [re.search(r" b/(\S+)", x.splitlines()[0]).group(1) for x in parts]
    log.append({"step": f"{'되돌림' if reverse else '적용'} {name}", "files": files, "exit": p.returncode})
    print(f"  {'되돌림' if reverse else '적용'} {name}: {', '.join(Path(f).name for f in files)} exit={p.returncode} {p.stderr.strip()[:120]}")
    if p.returncode:
        raise SystemExit(p.stderr)


def sql(statement: str, args=()):
    from common.database.db import connect
    with connect() as conn, conn.cursor() as cur:
        cur.execute(statement, args)
        rows = cur.fetchall() if cur.description else None
        conn.commit()
        return rows


def guard() -> None:
    db = sql("SELECT current_database()")[0][0]
    if db == "manufacturing":
        raise SystemExit("원본 DB(manufacturing)에서는 실행하지 않는다. POSTGRES_DB=manufacturing_drill 처럼 복사본을 지정하라.")
    print(f"DB: {db}")


# ---------- 시나리오별 독립 정답 (정의 파일을 쓰지 않는 SQL) ----------

def truth_c1() -> dict:
    rows = sql("""SELECT l.plant_code, COUNT(*) FILTER (WHERE i.result = 'FAIL'), COUNT(*)
                  FROM qms.inspection i JOIN mes.production_event p USING (lot_no)
                  JOIN mes.equipment e USING (equipment_id) JOIN mes.line l USING (line_id)
                  WHERE i.inspected_at >= '2026-11-01' AND i.inspected_at < '2026-12-01'
                    AND NOT i.is_reinspection AND i.is_valid AND i.sample_qty >= 8 GROUP BY 1 ORDER BY 1""")
    return {plant: f"{100 * f / n:.2f}% ({f}/{n})" for plant, f, n in rows}


def truth_c3() -> list[str]:
    rows = sql("""SELECT o.order_id FROM cmms.maintenance_order o JOIN erp.asset a USING (asset_id)
                  LEFT JOIN (erp.employee pm JOIN erp.department d USING (dept_code))
                         ON pm.emp_id = o.approved_by AND pm.role = 'PLANT_MANAGER' AND d.factory_code = a.factory_code
                  WHERE o.requested_at >= '2026-07-01'
                    AND o.cost_krw >= CASE WHEN o.requested_at >= '2026-11-01' THEN 2000000
                                           WHEN o.requested_at >= '2026-10-01' THEN 3000000 ELSE 5000000 END
                    AND (pm.emp_id IS NULL
                         OR (o.line_stopped AND o.approved_at > o.completed_at + interval '24 hours')
                         OR (NOT o.line_stopped AND o.approved_at > o.completed_at))
                  ORDER BY 1""")
    return [r[0] for r in rows]


# ---------- 시나리오 ----------

def c1(w: Path, log: list):
    print("== C1 공식 불량률 v3")
    log.append({"step": "정답(독립 SQL) 11월 공장별 v3", "truth": truth_c1()})
    print(f"  정답 {log[-1]['truth']}")
    patch(w, "C1-b5", log)
    run(w, "b5.defect_nov", log, "Skills 수정 후")
    patch(w, "C1-ioe", log)
    for s in ("ioe.validate", "ioe.metric_nov", "ioe.reconcile"):
        run(w, s, log, "온톨로지 수정 후")
    patch(w, "C1-ioe", log, reverse=True)
    patch(w, "C1-b5", log, reverse=True)


def c2(w: Path, log: list, keep: bool):
    print("== C2 원천 열 이름 변경")
    sql("ALTER TABLE cmms.maintenance_order RENAME COLUMN cost_krw TO cost_amount")
    log.append({"step": "원천 변경: cmms.maintenance_order.cost_krw -> cost_amount"})
    for s in ("ioe.rule_orders", "ioe.sem_check", "ioe.sem_apply", "ioe.rule_orders", "b5.audit"):
        run(w, s, log, "고치기 전")
    patch(w, "C2-ioe", log)
    patch(w, "C2-b5", log)
    for s in ("ioe.validate", "ioe.sem_apply", "ioe.sem_check", "ioe.rule_orders", "b5.audit"):
        run(w, s, log, "고친 뒤")
    if not keep:
        reset_c2(w, log)


def reset_c2(w: Path, log: list):
    patch(w, "C2-b5", log, reverse=True)
    patch(w, "C2-ioe", log, reverse=True)
    sql("ALTER TABLE cmms.maintenance_order RENAME COLUMN cost_amount TO cost_krw")
    run(w, "ioe.sem_apply", log, "되돌린 뒤")


def c3(w: Path, log: list):
    print("== C3 승인 기준 v3")
    log.append({"step": "정답(독립 SQL) 7월 이후 위반", "truth": truth_c3()})
    print(f"  정답 {len(log[-1]['truth'])}건 {log[-1]['truth']}")
    patch(w, "C3-b5", log, skip="precheck.py")          # 사전 점검 스크립트를 빠뜨린 경우
    run(w, "b5.audit", log, "Skills 일부만 수정 (precheck.py 빠짐)")
    run(w, "b5.precheck", log, "Skills 일부만 수정 (precheck.py 빠짐)")
    patch(w, "C3-b5", log, only="precheck.py")
    run(w, "b5.precheck", log, "Skills 모두 수정")
    patch(w, "C3-ioe", log)
    for s in ("ioe.validate", "ioe.rule_orders", "ioe.rule_new", "ioe.rule_test"):
        run(w, s, log, "온톨로지 수정 후")
    patch(w, "C3-ioe", log, reverse=True)
    patch(w, "C3-b5", log, reverse=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True, help="복사본 저장소 (원본 작업 트리를 쓰지 않는다)")
    ap.add_argument("--only", default="C1,C2,C3")
    ap.add_argument("--keep", default="", help="C2를 고친 상태로 남긴다")
    ap.add_argument("--reset", default="", help="--keep C2로 남긴 상태를 되돌린다")
    ap.add_argument("--out", default=str(HERE / "results" / "drill.json"))
    a = ap.parse_args()
    w = Path(a.workdir).resolve()
    guard()
    log: list = []
    if a.reset == "C2":
        return reset_c2(w, log)
    for s in a.only.split(","):
        if s == "C1":
            c1(w, log)
        elif s == "C2":
            c2(w, log, keep=a.keep == "C2")
        elif s == "C3":
            c3(w, log)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(log, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"결과: {a.out}")


if __name__ == "__main__":
    main()
