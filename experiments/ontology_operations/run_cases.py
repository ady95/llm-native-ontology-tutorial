"""릴리스 검사 실험 (40장). cases.yaml의 변경 사례를 하나씩 넣고 ontology_core.release로 검사해, 어느 단계가 잡는지 기록한다.

준비 (원본 DB와 작업 트리는 건드리지 않는다. 39장 drill.py와 같은 방식):
    docker compose exec -T postgres createdb -U ontology manufacturing_drill
    docker compose exec -T postgres sh -c "pg_dump -U ontology manufacturing | psql -q -U ontology manufacturing_drill"
    git worktree add /tmp/ops-copy HEAD          # 기준 태그(mvo-v0.7.0)가 있는 저장소의 작업 트리
실행:
    POSTGRES_DB=manufacturing_drill python experiments/ontology_operations/run_cases.py --workdir /tmp/ops-copy
    POSTGRES_DB=manufacturing_drill python experiments/ontology_operations/run_cases.py --workdir /tmp/ops-copy --only F2,G3
결과: experiments/ontology_operations/results/cases.json

사례마다: 작업 트리 되돌리기 → 기준 정의로 sem 뷰 → (원천 변경 SQL) → 정의 편집 → release → (원천 되돌리기).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "cases.json"


def sh(args: list[str], cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")


def sql(statement: str) -> None:
    from common.database.db import connect
    with connect() as conn, conn.cursor() as cur:
        cur.execute(statement)
        conn.commit()


def guard() -> None:
    db = os.getenv("POSTGRES_DB", "manufacturing")
    if db == "manufacturing":
        sys.exit("원본 DB(manufacturing)에서는 돌리지 않습니다. POSTGRES_DB=manufacturing_drill 처럼 복사본을 지정하세요.")


def reset(w: Path) -> None:
    sh(["git", "checkout", "--", "."], w)
    sh(["git", "clean", "-fdq", "ontology_core"], w)


def edit(w: Path, e: dict) -> None:
    p = w / e["file"]
    text = p.read_text(encoding="utf-8")
    n = text.count(e["old"])
    if n != 1:
        raise ValueError(f"{e['file']}: 바꿀 글자가 {n}번 있습니다 (1번이어야 함): {e['old'][:60]!r}")
    p.write_text(text.replace(e["old"], e["new"]), encoding="utf-8", newline="\n")


def set_version(w: Path, version: str) -> None:
    p = w / "ontology_core" / "ontology.yaml"
    lines = p.read_text(encoding="utf-8").splitlines(keepends=True)
    p.write_text("".join(f"version: {version}\n" if x.startswith("version:") else x for x in lines),
                 encoding="utf-8", newline="\n")


def run_case(w: Path, base: str, case: dict, departments: list[str], env: dict) -> dict:
    reset(w)
    p = sh([sys.executable, "-m", "ontology_core.semantic", "--apply"], w, env)
    if p.returncode:
        raise RuntimeError(f"기준 뷰를 만들지 못함: {p.stderr[-300:]}")
    if case.get("db"):
        sql(case["db"])
    out = w / f".release-{case['id']}.json"
    t = time.time()
    try:
        for e in case.get("edits", []):
            edit(w, e)
        if case.get("version"):
            set_version(w, case["version"])
        approved = departments if case["approved"] == "all" else case["approved"]
        p = sh([sys.executable, "-m", "ontology_core.release", base, "--approved-by", ",".join(approved),
                "--out", str(out)], w, env)
    finally:
        if case.get("undo"):
            sql(case["undo"])
    rep = json.loads(out.read_text(encoding="utf-8"))
    out.unlink()
    stages = {s["name"]: s["status"] for s in rep["stages"]}
    caught = [s["name"] for s in rep["stages"] if s["status"] in ("실패", "확인 필요")]
    imp = rep.get("impact") or {}
    row = {"id": case["id"], "kind": case["kind"], "title": case["title"], "expect": case["expect"],
           "version": case.get("version"), "approved": approved, "exit": p.returncode,
           "releasable": rep["releasable"], "level": rep["level"], "stages": stages, "flagged": caught,
           "details": {s["name"]: s["detail"] for s in rep["stages"] if s["status"] in ("실패", "확인 필요")},
           "changed_results": {k: len(v) for k, v in rep["changed_results"].items()},
           "changed_examples": {k: v[:3] for k, v in rep["changed_results"].items()},
           "required": rep["required"],
           "impact": {"changes": len(imp.get("changes", [])), "views": len(imp.get("views", {})),
                      "affected": len(imp.get("affected", {})), "tools": sorted(imp.get("tools", {})),
                      "questions": len(imp.get("questions", [])), "reviewers": imp.get("reviewers"),
                      "notified": imp.get("notified")},
           "seconds": round(time.time() - t, 1)}
    if p.returncode and not rep["stages"]:
        row["stderr"] = p.stderr[-500:]
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True, help="기준 태그가 있는 저장소의 작업 트리 (이 스크립트가 파일을 고친다)")
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    guard()
    w = Path(args.workdir).resolve()
    spec = yaml.safe_load((HERE / "cases.yaml").read_text(encoding="utf-8"))
    only = {x for x in args.only.split(",") if x}
    env = {**os.environ, "PYTHONPATH": str(w), "PYTHONIOENCODING": "utf-8"}
    rows = []
    for case in spec["cases"]:
        if only and case["id"] not in only:
            continue
        print(f"[{case['id']}] {case['title']}", flush=True)
        try:
            row = run_case(w, spec["base"], case, spec["departments"], env)
        except Exception as e:
            row = {"id": case["id"], "kind": case["kind"], "title": case["title"], "error": f"{type(e).__name__}: {e}"}
        rows.append(row)
        print(f"   → 릴리스 가능 {row.get('releasable')}, 잡은 단계 {row.get('flagged')}, {row.get('seconds')}s"
              + (f" 오류 {row['error']}" if "error" in row else ""), flush=True)
    reset(w)
    sh([sys.executable, "-m", "ontology_core.semantic", "--apply"], w, env)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    old = []
    if only and Path(args.out).exists():
        old = [r for r in json.loads(Path(args.out).read_text(encoding="utf-8"))["cases"] if r["id"] not in only]
    order = [c["id"] for c in spec["cases"]]
    allrows = sorted(old + rows, key=lambda r: order.index(r["id"]))
    Path(args.out).write_text(json.dumps({"base": spec["base"], "db": os.getenv("POSTGRES_DB"), "cases": allrows},
                                         ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n저장: {args.out}")
    good = [r for r in allrows if r["kind"] == "good"]
    bad = [r for r in allrows if r["kind"] == "bad"]
    print(f"내보내도 되는 변경 {len(good)}건 중 통과 {sum(bool(r.get('releasable')) for r in good)}건, "
          f"잘못된 변경 {len(bad)}건 중 막음 {sum(not r.get('releasable') for r in bad)}건")


if __name__ == "__main__":
    main()
