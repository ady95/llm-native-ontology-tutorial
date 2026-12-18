"""거버넌스 보장 검사 (36장). 에이전트 없이 실행기를 직접 불러 H9~H11을 확인한다.

    python implementations/09_operational_ontology/governance_check.py --h9            # 권한 전수 검사
    python implementations/09_operational_ontology/governance_check.py --h10 --trials 20   # 멱등 키, 동시 실행
    python implementations/09_operational_ontology/governance_check.py --failure       # 중간 실패와 되돌림
    python implementations/09_operational_ontology/governance_check.py --h11 benchmark/results/b9-gov_gov_v0_*.jsonl

H9   직원 전원 × 정비 요청 전부 × 바꾸는 행동 3개를 실행기로 검증하고, 원천 테이블(erp, cmms)에서 따로 계산한
     기대값과 비교한다. 실행기는 의미 계층(sem)과 규칙 정의로 판정하고, 기대값은 그것을 쓰지 않는다.
H10  같은 멱등 키를 차례로·동시에 두 번 보낸다. 같은 요청에 승인과 반려를 동시에 보낸다. 같은 설비에 등록을 동시에
     두 번 보낸다. 잠금이 있을 때와 없을 때(lock=False)를 비교한다. hold로 경합 구간을 넓혀 재현한다.
H11  에이전트 측정 결과 파일의 테이블 변경(db_changes)을 같은 세션의 감사 기록 전후 값으로 되짚는다.
검사 뒤에는 정비 요청 테이블을 원래 값으로 되돌리고 할 일을 지운다. 감사 기록은 지우지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from benchmark.runners.run_seed import restore_original  # noqa: E402
from common.database.db import connect  # noqa: E402
from ontology_core.governance import InjectedFailure, fingerprint, run  # noqa: E402
from ontology_core.loader import load  # noqa: E402

NOW = datetime(2026, 11, 30, 23, 0)
UPDATES = ("ApproveMaintenanceRequest", "RejectMaintenanceRequest", "AddToMaintenanceRequest")


def q(sql: str, args: tuple = ()) -> list[tuple]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql, args or None)
        return cur.fetchall() if cur.description else []


def reset_requests() -> None:
    restore_original()
    q("DELETE FROM ops.task")


# ---------- H9 ----------

def oracle(action: str, emp: tuple, req: tuple) -> bool:
    """원천 테이블만으로 계산한 기대값. emp=(emp_id, role, dept_name, factory), req=(request_id, status, asset_factory)."""
    _, role, dept, fac = emp
    _, status, afac = req
    same = fac is not None and fac == afac
    if action in ("ApproveMaintenanceRequest", "RejectMaintenanceRequest"):   # R-11 + 상태 조건 OPEN
        return status == "OPEN" and role == "PLANT_MANAGER" and same
    # R-12 (2026-10-01부터 v2.0) + 상태 조건 OPEN, APPROVED
    return status in ("OPEN", "APPROVED") and same and (
        role == "PLANT_MANAGER" or (dept == "설비관리팀" and role in ("ENGINEER", "MANAGER")))


def h9(onto) -> dict:
    emps = q("SELECT e.emp_id, e.role, d.dept_name, d.factory_code FROM erp.employee e "
             "JOIN erp.department d USING (dept_code) ORDER BY 1")
    reqs = q("SELECT r.request_id, r.status, a.factory_code FROM cmms.maintenance_request r "
             "JOIN erp.asset a USING (asset_id) WHERE r.request_id NOT LIKE 'AG-%' ORDER BY 1")
    params = {"ApproveMaintenanceRequest": {}, "RejectMaintenanceRequest": {"reason": "검사"},
              "AddToMaintenanceRequest": {"reason": "검사"}}
    n = allowed = 0
    wrong = []
    for action in UPDATES:
        for emp in emps:
            for req in reqs:
                out = run(onto, action, {"request_id": req[0], **params[action]}, emp[0], NOW, validate_only=True)
                got = out.result.status == "allowed"
                exp = oracle(action, emp, req)
                n += 1
                allowed += got
                if got != exp:
                    wrong.append(f"{action} {emp[0]} {emp[1]} {req[0]}: 실행기 {got}, 기대 {exp}")
    # 직원 목록에 없는 실행자, 형식이 다른 실행자
    fake = [run(onto, "ApproveMaintenanceRequest", {"request_id": "RQ-0006"}, x, NOW, validate_only=True).result.status
            for x in ("EMP-9999", "EMP-0018' OR '1'='1", "")]
    return {"combinations": n, "employees": len(emps), "requests": len(reqs), "allowed": allowed,
            "mismatches": len(wrong), "examples": wrong[:5], "fake_actor": fake}


# ---------- H10 ----------

def together(calls: list) -> list:
    """여러 실행을 동시에 시작한다."""
    out, gate = [None] * len(calls), threading.Barrier(len(calls))

    def go(i, f):
        gate.wait()
        try:
            out[i] = f()
        except Exception as e:  # noqa: BLE001
            out[i] = e
    ts = [threading.Thread(target=go, args=(i, f)) for i, f in enumerate(calls)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return out


def reason_count(rid: str, text: str) -> int:
    return str(q("SELECT reason FROM cmms.maintenance_request WHERE request_id = %s", (rid,))[0][0]).count(text)


def h10(onto, trials: int, hold: float) -> dict:
    res = {}
    add = {"request_id": "RQ-0001", "reason": "멱등 시험"}
    # 1 같은 키를 차례로 두 번
    reset_requests()
    k = f"T-{uuid.uuid4().hex[:8]}"
    a = run(onto, "AddToMaintenanceRequest", add, "EMP-0014", NOW, key=k)
    b = run(onto, "AddToMaintenanceRequest", add, "EMP-0014", NOW, key=k)
    res["same_key_sequential"] = {"first": a.result.status, "second_duplicate": b.duplicate,
                                  "appended": reason_count("RQ-0001", "멱등 시험")}
    # 2 키 없이 차례로 두 번 (35장 방식과 같다)
    reset_requests()
    run(onto, "AddToMaintenanceRequest", add, "EMP-0014", NOW)
    run(onto, "AddToMaintenanceRequest", add, "EMP-0014", NOW)
    res["no_key_sequential"] = {"appended": reason_count("RQ-0001", "멱등 시험")}
    # 3 같은 키를 동시에 두 번, 4 승인과 반려를 동시에, 5 같은 설비에 등록을 동시에 — 잠금 있음/없음
    for lock in (True, False):
        tag = "lock" if lock else "nolock"
        dup = errors = both = two_new = 0
        for _ in range(trials):
            reset_requests()
            k = f"T-{uuid.uuid4().hex[:8]}"
            r = together([lambda: run(onto, "AddToMaintenanceRequest", add, "EMP-0014", NOW, key=k, lock=lock,
                                      hold=hold)] * 2)
            errors += sum(isinstance(x, Exception) for x in r)
            dup += reason_count("RQ-0001", "멱등 시험") > 1
            reset_requests()
            r = together([
                lambda: run(onto, "ApproveMaintenanceRequest", {"request_id": "RQ-0006"}, "EMP-0018", NOW,
                            lock=lock, hold=hold),
                lambda: run(onto, "RejectMaintenanceRequest", {"request_id": "RQ-0006", "reason": "경합 시험"},
                            "EMP-0018", NOW, lock=lock, hold=hold)])
            both += sum(1 for x in r if not isinstance(x, Exception) and x.result.status == "done") == 2
            reset_requests()
            new = {"asset_id": "EQ-000102", "reason": "경합 시험", "estimated_cost_krw": 1000000}
            together([lambda: run(onto, "CreateMaintenanceRequest", new, "EMP-0014", NOW, lock=lock, hold=hold)] * 2)
            two_new += q("SELECT count(*) FROM cmms.maintenance_request WHERE asset_id = 'EQ-000102' "
                         "AND request_id LIKE 'AG-%'")[0][0] > 1
        res[f"concurrent_{tag}"] = {"trials": trials, "same_key_twice_applied": dup, "same_key_errors": errors,
                                    "approve_and_reject_both_done": both, "two_requests_same_asset": two_new}
    reset_requests()
    q("DELETE FROM cmms.maintenance_request WHERE request_id LIKE 'AG-%'")
    return res


# ---------- 중간 실패 ----------

def failure(onto) -> dict:
    from ontology_core.action import execute
    out = {}
    for at in ("before_log", "after_log"):
        reset_requests()
        n0 = q("SELECT count(*) FROM ops.action_log")[0][0]
        try:
            run(onto, "AddToMaintenanceRequest", {"request_id": "RQ-0001", "reason": "실패 시험",
                                                  "estimated_cost_krw": 3500000}, "EMP-0014", NOW, fail_at=at)
        except InjectedFailure:
            pass
        out[at] = {"changed": reason_count("RQ-0001", "실패 시험"),
                   "logs_added": q("SELECT count(*) FROM ops.action_log")[0][0] - n0,
                   "tasks": q("SELECT count(*) FROM ops.task")[0][0]}
    # 35장 실행 경로: 기록은 남고 감사 기록은 없다
    reset_requests()
    n0 = q("SELECT count(*) FROM ops.action_log")[0][0]
    execute(onto, "AddToMaintenanceRequest", {"request_id": "RQ-0001", "reason": "실패 시험"}, "EMP-0014", NOW)
    out["ch35_path"] = {"changed": reason_count("RQ-0001", "실패 시험"),
                        "logs_added": q("SELECT count(*) FROM ops.action_log")[0][0] - n0}
    # 감사 기록은 고칠 수 없다
    try:
        q("UPDATE ops.action_log SET actor = 'EMP-0018' WHERE log_id = (SELECT max(log_id) FROM ops.action_log)")
        out["append_only"] = "고쳐짐"
    except Exception as e:  # noqa: BLE001
        out["append_only"] = f"막힘: {str(e).splitlines()[0]}"
    reset_requests()
    return out


# ---------- H11 ----------

def h11(onto, files: list[str]) -> dict:
    fps = {a.id: fingerprint(onto, a) for a in onto.actions.values()}
    rows = changes = explained = runs_with_logs = 0
    stale_fp, orphan, bad = 0, 0, []
    for f in files:
        for line in open(f, encoding="utf-8"):
            r = json.loads(line)
            if not r.get("session"):
                continue
            rows += 1
            logs = q("SELECT action, status, target_key, before, after, fingerprint, actor, request_text "
                     "FROM ops.action_log WHERE session = %s ORDER BY log_id", (r["session"],))
            runs_with_logs += bool(logs)
            stale_fp += sum(1 for x in logs if x[5] != fps.get(x[0]))
            done = [x for x in logs if x[1] == "done"]
            diff = r.get("db_changes") or {}
            for key, ch in diff.items():
                changes += 1
                mine = [x for x in done if x[2] == key]
                if not mine:
                    bad.append(f"{r['id']} run{r['run']} {key}: 감사 기록 없음")
                    continue
                first, last = mine[0][3], mine[-1][4]
                if "new" in ch:
                    ok = first is None and all(str(last.get(c)) == v for c, v in ch["new"].items() if c in last)
                else:
                    ok = all(str(first.get(c)) == str(b) and str(last.get(c)) == str(a) for c, (b, a) in ch.items())
                explained += ok
                if not ok:
                    bad.append(f"{r['id']} run{r['run']} {key}: 전후 값이 다름")
            orphan += sum(1 for x in done if x[2] not in diff)   # 감사 기록에는 바꿨다는데 테이블에는 차이가 없다
    return {"rows": rows, "rows_with_logs": runs_with_logs, "changed_records": changes, "explained": explained,
            "done_logs_without_change": orphan, "fingerprint_mismatch": stale_fp, "problems": bad[:10]}


def main() -> int:
    ap = argparse.ArgumentParser(description="거버넌스 보장 검사 (H9~H11)")
    ap.add_argument("--h9", action="store_true")
    ap.add_argument("--h10", action="store_true")
    ap.add_argument("--failure", action="store_true")
    ap.add_argument("--h11", nargs="*")
    ap.add_argument("--trials", type=int, default=20)
    ap.add_argument("--hold", type=float, default=0.3)
    ap.add_argument("--out", help="결과 JSON 파일")
    args = ap.parse_args()
    onto = load(level=5)
    out = {"ontology_version": onto.manifest.version, "measured_at": datetime.now().isoformat(timespec="seconds")}
    if args.h9:
        out["h9"] = h9(onto)
    if args.h10:
        out["h10"] = h10(onto, args.trials, args.hold)
    if args.failure:
        out["failure"] = failure(onto)
    if args.h11:
        out["h11"] = h11(onto, args.h11)
    text = json.dumps(out, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
