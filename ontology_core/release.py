"""릴리스 검사 (40장). 작업 트리의 정의 변경을 기준 태그와 비교해, 내보내도 되는지 단계별로 확인한다.

    python -m ontology_core.release mvo-v0.7.0                                   # 검사만 (sem 뷰는 기준으로 되돌린다)
    python -m ontology_core.release mvo-v0.7.0 --approved-by 설비관리팀,품질관리부 --out report.json
    python -m ontology_core.release mvo-v0.7.0 --approved-by ... --deploy --tag    # 통과하면 새 뷰와 원천 스냅숏을 남기고 태그를 만든다
    python -m ontology_core.release mvo-v0.7.0 --offline                          # DB 없이 앞 단계만

단계 (앞 단계가 실패해도 뒤 단계는 가능한 한 돈다. 한 번에 문제를 모두 보기 위해서다)
    validate     정의 형식·참조·이름 충돌, JSON Schema 최신 여부                    (29장)
    tests        tests/test_ontology_core.py. diff 분류표가 모든 필드를 다루는지 포함   (29~40장)
    version      diff가 요구하는 버전 올림(MAJOR·MINOR·PATCH)을 했는가, 태그가 비어 있는가
    impact       바뀐 뷰·정의·도구·질문. 뷰를 만들 수 없으면 실패                      (40장 impact.py)
    snapshot     기준 정의로 sem 뷰를 다시 만들고 지표 값·규칙 판정을 저장한다           (DB)
    apply        새 정의로 sem 뷰를 만든다. 실패하면 트랜잭션이 되돌린다                  (30장)
    sem-check    원천 열, 키 중복, 관계 개수, 필수 관계, 대조 출처                       (30장, 39장)
    rule-test    규칙 경계값 예제                                                       (31장)
    reconcile    지표를 공식 보고서 수치와 대조                                          (31장)
    objects      객체 API 링크 검사                                                     (34장)
    results      snapshot과 같은 계산을 새 정의로 다시 해서 바뀐 값·판정을 보여 준다.
                 바뀌었으면 '확인 필요'이고, 그 지표·규칙의 소유 부서 승인이 있어야 한다
    approval     리뷰 부서(바뀐 정의의 소유 부서)는 항상, MAJOR면 통보 부서도, 결과가 바뀌면 그 결과의 소유 부서도 승인해야 한다

상태: 통과 / 실패 / 확인 필요(사람이 보고 승인하면 통과) / 건너뜀
릴리스 가능 = 실패 0, 확인 필요는 모두 승인으로 덮임.
DB를 쓰는 단계는 POSTGRES_DB가 가리키는 DB에서 돈다. 검사가 끝나면 sem 뷰를 기준 정의로 되돌린다(--deploy가 없으면).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path

from ontology_core.diff import RANK, bump_level, owner_of
from ontology_core.impact import Impact, analyze, render
from ontology_core.loader import CORE, OntologyError, load, metric_key, rule_key

ROOT = CORE.parent
AS_OF = datetime(2026, 11, 30, 23, 59, 59)
MONTHS = ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]
SINCE = date(2026, 6, 1)


@dataclass
class Stage:
    name: str
    status: str = "건너뜀"
    detail: list[str] = field(default_factory=list)
    seconds: float = 0.0


@dataclass
class Report:
    base: str
    version: str
    level: str | None
    stages: list[Stage] = field(default_factory=list)
    impact: dict | None = None
    changed_results: dict[str, list[str]] = field(default_factory=dict)
    required: list[str] = field(default_factory=list)
    approved: list[str] = field(default_factory=list)
    releasable: bool = False


def stage(report: Report, name: str):
    """with stage(...) as s: 안에서 예외가 나면 실패로 적는다."""
    class _S:
        def __enter__(self):
            self.s, self.t = Stage(name), time.time()
            return self.s

        def __exit__(self, et, e, tb):
            self.s.seconds = round(time.time() - self.t, 1)
            if e is not None:
                self.s.status = "실패"
                self.s.detail.append(f"{et.__name__}: {str(e).strip().splitlines()[0][:300]}")
            report.stages.append(self.s)
            print(f"  {self.s.name:<10} {self.s.status:<6} {self.s.seconds:>5}s  "
                  f"{(self.s.detail or [''])[0][:110]}", flush=True)
            return True
    return _S()


def run_tests(base: str) -> tuple[int, str]:
    """코드 테스트는 기준 태그의 정의로 돈다. 테스트 일부가 지금 정의의 값을 기대값으로 쓰기 때문이다 (40-2)."""
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8", "ONTOLOGY_TEST_REF": base}
    p = subprocess.run([sys.executable, "-m", "pytest", "tests/test_ontology_core.py", "-q", "-p", "no:cacheprovider"],
                       cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
    return p.returncode, p.stdout + p.stderr


def snapshot(onto) -> dict[str, str]:
    """지표 값(월 × 전체·공장)과 규칙 판정(기준 시각, SINCE 이후 기록). 키 → 값 글자."""
    from ontology_core.metric import compute, value
    from ontology_core.rule import evaluate
    out = {}
    for mid, m in onto.metrics.items():
        for month in MONTHS:
            for by in (None, "factory"):
                try:
                    res = compute(onto, mid, month, by)
                    for r in res.rows + res.excluded:
                        out[f"{metric_key(mid)} {month} {r[0] if by else '전체'}"] = f"{value(m, r):.4f} ({r[2]:g}/{r[3]})"
                except Exception as e:
                    out[f"{metric_key(mid)} {month} {by or '전체'}"] = f"오류 {type(e).__name__}"
    targets = sorted({c.applies_to for r in onto.rules.values() for c in r.checks})
    for t in targets:
        try:
            found, _ = evaluate(onto, t, AS_OF, since=SINCE)
            for f in found:
                out[f"{rule_key(f.rule)} {f.key}"] = f.outcome
        except Exception as e:
            out[f"(판정 {t})"] = f"오류 {type(e).__name__}"
    return out


def compare(before: dict[str, str], after: dict[str, str]) -> dict[str, list[str]]:
    """정의 키 → 바뀐 항목 목록."""
    out: dict[str, list[str]] = {}
    for k in sorted(before.keys() | after.keys()):
        a, b = before.get(k, "없음"), after.get(k, "없음")
        if a != b:
            owner = k.split(") ")[0] + ")" if ") " in k else k
            out.setdefault(owner, []).append(f"{k.removeprefix(owner).strip()}: {a} → {b}")
    return out


def check(base: str, approved: set[str], offline: bool = False, deploy: bool = False, tests: bool = True) -> Report:
    old = load(level=5, ref=base)
    rep = Report(base, "?", None)
    new = None
    print(f"릴리스 검사: {base} → 작업 트리 (DB {os.getenv('POSTGRES_DB', 'manufacturing')})", flush=True)

    with stage(rep, "validate") as s:
        try:
            new = load(level=5)
        except OntologyError as e:
            s.status = "실패"
            s.detail = [x.strip().split(" [type=")[0] for x in str(e).splitlines()
                        if x.strip() and "validation error" not in x and "errors.pydantic.dev" not in x][:8]
        else:
            from ontology_core.validate import SCHEMAS, schema_text
            stale = [n for n, m in SCHEMAS.items() if (CORE / "schema" / n).read_text(encoding="utf-8") != schema_text(m)]
            s.status = "실패" if stale else "통과"
            s.detail = [f"JSON Schema가 모델과 다름: {stale}"] if stale else [f"v{new.manifest.version}"]
            rep.version = new.manifest.version

    with stage(rep, "tests") as s:
        if tests:
            code, out = run_tests(base)
            s.status = "통과" if code == 0 else "실패"
            s.detail = [x for x in out.strip().splitlines() if "passed" in x or "failed" in x or "Error" in x][-3:]

    imp: Impact | None = None
    with stage(rep, "version") as s:
        if new is not None:
            imp = analyze(old, new, base, "작업 트리")
            rep.level = imp.level
            got = bump_level(old.manifest.version, new.manifest.version)
            tags = subprocess.run(["git", "tag", "-l", f"mvo-v{new.manifest.version}"], cwd=ROOT,
                                  capture_output=True, text=True).stdout.strip()
            s.detail = [f"필요 {imp.level or '없음'} / 실제 {got or '없음'} "
                        f"({old.manifest.version} → {new.manifest.version}), 변경 {len(imp.changes)}건"]
            if imp.level and (got is None or RANK[got] < RANK[imp.level]):
                s.status = "실패"
                s.detail.append("버전 올림이 부족합니다 (ontology.yaml)")
            elif tags and imp.changes:
                s.status = "실패"
                s.detail.append(f"태그 mvo-v{new.manifest.version}이(가) 이미 있습니다")
            else:
                s.status = "통과"

    with stage(rep, "impact") as s:
        if imp is not None:
            rep.impact = asdict(imp)
            s.status = "실패" if imp.errors else "통과"
            s.detail = imp.errors + [f"뷰 {len(imp.views)}, 정의 {len(imp.affected)}, 도구 {len(imp.tools)}, "
                                     f"질문 {len(imp.questions)}, 리뷰 {imp.reviewers}, 통보 {imp.notified}"]

    if not offline and new is not None:
        from ontology_core import semantic
        before = after = None
        with stage(rep, "snapshot") as s:
            # 지금 배포된 뷰(= 기준 정의)로 계산한다. 뷰를 다시 만들지 않는다: 원천이 먼저 바뀌었으면
            # 기준 정의로는 뷰를 만들 수 없지만, 이미 있는 뷰는 계속 동작한다 (39장 C2)
            before = snapshot(old)
            s.status, s.detail = "통과", [f"배포된 뷰로 {len(before)}개 값·판정 저장"]
        applied = False
        with stage(rep, "apply") as s:
            n = semantic.apply(new)
            applied = True
            s.status, s.detail = "통과", [f"뷰 {n}개"]
        for name, fn in (("sem-check", lambda: semantic.check(new)),
                         ("rule-test", lambda: _rule_test(new)),
                         ("reconcile", lambda: _reconcile(new)),
                         ("objects", lambda: _objects(new))):
            with stage(rep, name) as s:
                if not applied:
                    s.detail = ["뷰를 만들지 못해 건너뜀"]
                    continue
                lines, errors = fn()
                s.status = "실패" if errors else "통과"
                bad = [x.strip() for x in lines if x.strip().startswith("오류")]
                s.detail = (bad[:6] + [f"오류 {errors}건"]) if errors else [f"{len(lines)}줄, 오류 0건"]
        with stage(rep, "results") as s:
            if applied and before is not None:
                after = snapshot(new)
                broken = sorted(k for k, v in after.items() if v.startswith("오류") and not before.get(k, "").startswith("오류"))
                rep.changed_results = compare({k: v for k, v in before.items() if k not in broken},
                                              {k: v for k, v in after.items() if k not in broken})
                n = sum(len(v) for v in rep.changed_results.values())
                s.status = "실패" if broken else "확인 필요" if n else "통과"
                s.detail = [f"새 정의로 계산하면 오류: {k} {after[k]}" for k in broken][:4] + \
                    [f"{k}: {len(v)}건 (예: {v[0]})" for k, v in rep.changed_results.items()][:8] \
                    or [f"{len(after)}개 값·판정 모두 같음"]
        if not (deploy and _ok_so_far(rep)):
            try:
                semantic.apply(old)
            except Exception as e:  # 원천이 이미 바뀌어 기준 정의로는 뷰를 못 만드는 경우 (39장 C2)
                print(f"  기준 정의로 되돌리지 못함: {type(e).__name__}: {str(e).splitlines()[0][:120]}")

    with stage(rep, "approval") as s:
        if imp is not None:
            owners = {**old.owners, **new.owners}
            need = set(imp.reviewers)
            if imp.level == "MAJOR":
                need |= set(imp.notified)
            need |= {owner_of(owners, k) for k in rep.changed_results}
            rep.required, rep.approved = sorted(need), sorted(approved)
            missing = sorted(need - approved)
            s.status = "실패" if missing else "통과"
            s.detail = [f"필요 {sorted(need)} / 승인 {sorted(approved)}"] + ([f"승인 없음: {missing}"] if missing else [])

    rep.releasable = all(st.status in ("통과", "건너뜀") or (st.status == "확인 필요" and _approved(rep))
                         for st in rep.stages) and not any(st.status == "실패" for st in rep.stages)
    return rep


def _approved(rep: Report) -> bool:
    return set(rep.required) <= set(rep.approved)


def _ok_so_far(rep: Report) -> bool:
    return not any(st.status == "실패" for st in rep.stages)


def _rule_test(onto):
    from ontology_core.rule import run_examples
    return run_examples(onto)


def _reconcile(onto):
    from ontology_core.metric import reconcile
    return reconcile(onto)


def _objects(onto):
    from ontology_core.objects import check
    errors = check(onto)
    return [f"오류 {e}" for e in errors], len(errors)


def note(rep: Report) -> str:
    """릴리스 노트 (사람이 읽는 요약)."""
    lines = [f"# mvo-v{rep.version} 릴리스 검사 (기준 {rep.base})", "",
             f"- 변경 수준: {rep.level or '없음'}", f"- 릴리스 가능: {'예' if rep.releasable else '아니요'}", "",
             "| 단계 | 상태 | 내용 |", "|---|---|---|"]
    lines += [f"| {s.name} | {s.status} | {'; '.join(s.detail)[:200].replace('|', '/')} |" for s in rep.stages]
    if rep.changed_results:
        lines += ["", "## 바뀐 결과"]
        for k, v in rep.changed_results.items():
            lines.append(f"- {k}: {len(v)}건")
            lines += [f"  - {x}" for x in v[:5]]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base", help="기준 git 태그·커밋 (지금 배포된 정의)")
    ap.add_argument("--approved-by", default="", help="승인한 부서 (쉼표로 구분)")
    ap.add_argument("--offline", action="store_true", help="DB 단계를 건너뛴다")
    ap.add_argument("--no-tests", action="store_true", help="pytest 단계를 건너뛴다")
    ap.add_argument("--deploy", action="store_true", help="통과하면 새 sem 뷰를 남긴다")
    ap.add_argument("--tag", action="store_true", help="릴리스 가능하면 git 태그 mvo-vX.Y.Z를 만든다 (push는 하지 않음)")
    ap.add_argument("--out", help="결과 JSON")
    ap.add_argument("--note", help="릴리스 노트(markdown) 파일")
    args = ap.parse_args()
    approved = {x.strip() for x in args.approved_by.split(",") if x.strip()}
    rep = check(args.base, approved, args.offline, args.deploy, not args.no_tests)
    if rep.impact:
        print("\n" + render(Impact(**rep.impact)))
    print(f"\n릴리스 가능: {'예' if rep.releasable else '아니요'}")
    if args.out:
        Path(args.out).write_text(json.dumps(asdict(rep), ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    if args.note:
        Path(args.note).write_text(note(rep), encoding="utf-8")
    if rep.releasable and args.deploy and not args.offline:
        # 배포한 정의와 지금 원천을 함께 기준으로 남긴다. 이후의 원천 변화는 drift가 이 스냅숏과 비교한다
        from ontology_core.drift import SNAPSHOT, catalog
        SNAPSHOT.write_text(json.dumps(catalog(load(level=5)), ensure_ascii=False, indent=1) + "\n",
                            encoding="utf-8", newline="\n")
        print(f"원천 스냅숏 갱신: {SNAPSHOT.relative_to(ROOT)}")
    if rep.releasable and args.tag:
        subprocess.run(["git", "tag", "-a", f"mvo-v{rep.version}", "-m", f"ontology {rep.version} (기준 {rep.base})"],
                       cwd=ROOT, check=True)
        print(f"태그 mvo-v{rep.version} 생성")
    return 0 if rep.releasable else 1


if __name__ == "__main__":
    sys.exit(main())
