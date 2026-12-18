"""IOE 단계 게이트 검사 (38장). gates.yaml의 Level별 완료 조건을 한 시점의 코드와 정의에서 실행한다.

    python experiments/incremental_ontology/ioe/gates.py                                  # 작업 트리
    python experiments/incremental_ontology/ioe/gates.py --root /path/to/worktree-ch31 --prev ch30 --out ch31.json

--root의 코드로 검사한다(PYTHONPATH=root). 게이트 정의(gates.yaml)는 이 스크립트 옆의 것을 쓰므로,
예전 태그를 지금의 완료 조건으로 잴 수 있다. 검사 명령이 그 시점에 없으면(모듈·옵션 없음) '없음'으로 적는다.
semantic --apply는 sem 스키마를 다시 만든다. 예전 태그를 잰 뒤에는 작업 트리에서 다시 실행해 되돌린다.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MISSING = re.compile(r"No module named|can't open file|No such file or directory|unrecognized arguments|invalid choice")


def run(cmd: str, root: Path, prev: str | None) -> tuple[int, str, str, float]:
    cmd = cmd.replace("{prev}", prev or "HEAD")
    args = cmd.split()
    if args[0] == "python":
        args[0] = sys.executable
    env = {**os.environ, "PYTHONPATH": str(root), "PYTHONIOENCODING": "utf-8"}
    t = time.time()
    p = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True, encoding="utf-8", timeout=900)
    return p.returncode, p.stdout, p.stderr, round(time.time() - t, 1)


def check(g: dict, root: Path, prev: str | None) -> dict:
    out = {"id": g["id"], "what": g["what"]}
    if g["kind"] == "files":
        hits = glob.glob(str(root / g["path"]))
        out.update(status="통과" if hits else "없음", detail=f"{len(hits)}개")
        return out
    if "{prev}" in g["run"] and not prev:
        out.update(status="건너뜀", detail="이전 태그 없음")
        return out
    code, so, se, sec = run(g["run"], root, prev)
    tail = (so.strip().splitlines() or [""])[-1][:160]
    if code != 0 and MISSING.search(se):
        out.update(status="없음", detail=MISSING.search(se).group(0), seconds=sec)
    elif code == 0 and (not g.get("expect") or re.search(g["expect"], so)):
        out.update(status="통과", detail=g.get("expect") or tail, seconds=sec)
    else:
        err = (se.strip().splitlines() or [""])[-1][:160]
        out.update(status="실패", detail=f"종료 코드 {code}: {err or tail}", seconds=sec)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--prev", help="버전 올림을 비교할 이전 태그")
    ap.add_argument("--label", help="결과에 적을 이름 (예: ch31)")
    ap.add_argument("--gates", default=str(HERE / "gates.yaml"))
    ap.add_argument("--out")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    spec = yaml.safe_load(Path(args.gates).read_text(encoding="utf-8"))
    res = {"label": args.label or "worktree", "prev": args.prev, "levels": []}
    reached = -1
    for lv in spec["levels"]:
        setup = []
        for cmd in lv.get("setup", []):
            code, _, se, sec = run(cmd, root, args.prev)
            setup.append({"run": cmd, "code": code, "seconds": sec})
        gates = [check(g, root, args.prev) for g in lv["gates"]]
        ok = all(g["status"] in ("통과", "건너뜀") for g in gates)
        if ok and reached == lv["level"] - 1:
            reached = lv["level"]
        res["levels"].append({"level": lv["level"], "name": lv["name"], "passed": ok, "setup": setup, "gates": gates})
        print(f"Level {lv['level']} {lv['name']}: {'완료' if ok else '미완'}")
        for g in gates:
            print(f"  {g['status']:<3} {g['id']}: {g['detail']}")
    res["reached"] = reached
    print(f"연속으로 완료한 Level: {reached}")
    if args.out:
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
