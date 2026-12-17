"""MVO-4 공식 지표: 지표 정의(metrics/*.yaml)를 sem 뷰 위의 SQL로 바꿔 계산한다 (31장).

    python -m ontology_core.metric --list
    python -m ontology_core.metric OfficialDefectRate --period 2026-11 --by equipment --top 5
    python -m ontology_core.metric OfficialDefectRate --period 2026-11 --by factory --version 1.0   # 폐지된 기준과 비교
    python -m ontology_core.metric ProductionQuantity --period 2026-11 --by factory --sql          # SQL만 출력
    python -m ontology_core.metric --reconcile     # 정의를 공식 보고서 수치와 대조. 다르면 종료 코드 1

계산 규칙
    기간      지표의 period 열로 거른다. 2026-11은 [11-01, 12-01), 2026-10-01~2026-11-30은 끝 날짜를 포함한다
    버전      기간 전체에 유효한 버전을 고른다. 기간이 버전 경계를 지나면 오류로 알린다 (나눠서 계산)
    차원      관계 경로(N:1)를 따라 sem 뷰를 잇는다. 예: 검사 → LOT → 설비 → 라인 → 공장
    순위      ranking.by 차원으로 묶을 때 분모가 최소 건수보다 적은 행은 순위에서 뺀다 (R-03)
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta

from ontology_core.loader import load
from ontology_core.model import Metric, MetricVersion, Ontology
from ontology_core.semantic import SCHEMA, view_name

UNIT = {"percent": "%", "count": "건", "quantity": "개"}


class MetricError(ValueError):
    pass


@dataclass
class Result:
    metric: Metric
    version: MetricVersion
    start: date
    end: date            # 포함하지 않는 끝
    by: str | None
    sql: str
    rows: list[tuple] = field(default_factory=list)       # (키, 이름, 분자, 분모)
    excluded: list[tuple] = field(default_factory=list)   # 순위에서 뺀 행
    notes: list[str] = field(default_factory=list)


def parse_period(text: str) -> tuple[date, date]:
    text = text.strip()
    if "~" in text:
        a, b = (x.strip() for x in text.split("~"))
        return date.fromisoformat(a), date.fromisoformat(b) + timedelta(days=1)
    y, m = map(int, text.split("-")[:2])
    return date(y, m, 1), date(y + (m == 12), m % 12 + 1, 1)


def find_metric(onto: Ontology, term: str) -> Metric:
    from ontology_core.model import normalize
    key = normalize(term)
    for m in onto.metrics.values():
        if key in [normalize(x) for x in (m.id, m.name, *m.synonyms, m.concept or "")]:
            return m
    raise MetricError(f"'{term}' 지표가 없습니다. 정의된 지표: "
                      + ", ".join(f"{m.name}({m.id})" for m in onto.metrics.values()))


def pick_version(m: Metric, start: date, end: date, wanted: str | None) -> tuple[MetricVersion, list[str]]:
    last = end - timedelta(days=1)
    if wanted:
        v = next((v for v in m.versions if v.version == wanted), None)
        if not v:
            raise MetricError(f"{m.id}에 버전 {wanted}이(가) 없습니다: {[v.version for v in m.versions]}")
        if v.covers(start) and v.covers(last):
            return v, []
        return v, [f"주의: 버전 {v.version}은(는) 이 기간에 유효한 기준이 아닙니다(유효 {v.effective_from}~"
                   f"{v.effective_to or ''}). 비교용으로만 쓰세요."]
    for v in m.versions:
        if v.covers(start) and v.covers(last):
            return v, []
    bounds = sorted(v.effective_from for v in m.versions if start < v.effective_from <= last)
    if bounds:
        raise MetricError(f"{m.id}: 기간 {start}~{last}이(가) 규정 개정일 {bounds[0]}을(를) 지납니다. "
                          f"개정 전후로 나눠 계산하세요.")
    raise MetricError(f"{m.id}: 기간 {start}~{last}에 유효한 버전이 없습니다")


def build_sql(onto: Ontology, m: Metric, v: MetricVersion, start: date, end: date, by: str | None) -> str:
    where = f" AND ({v.where})" if v.where else ""
    src = (f"(SELECT * FROM {SCHEMA}.{view_name(v.over)} "
           f"WHERE {m.period} >= DATE '{start}' AND {m.period} < DATE '{end}'{where}) t")
    joins, dim, label, prev = [], "'전체'", "NULL", "t"
    if by:
        if by not in m.dimensions:
            raise MetricError(f"{m.id}는 {by}(으)로 나눌 수 없습니다. 가능한 차원: {list(m.dimensions)}")
        for i, rid in enumerate(m.dimensions[by], 1):
            r, rm = onto.relationships[rid], onto.relationship_maps[rid]
            tkey = onto.base_table(r.target).key
            joins.append(f"LEFT JOIN {SCHEMA}.{view_name(r.target)} j{i} ON j{i}.{tkey} = {prev}.{rm.column}")
            prev = f"j{i}"
        target = onto.relationships[m.dimensions[by][-1]].target
        dim = f"{prev}.{onto.base_table(target).key}"
        lab = onto.concept_maps[target].label
        label = f"{prev}.{lab}" if lab else "NULL"
    den = v.denominator or "NULL"
    body = "\n".join([f"SELECT {dim} AS key, {label} AS label, t.*", f"FROM {src}", *joins])
    # 산식의 열 이름이 조인한 뷰의 열과 겹치지 않게, 먼저 행을 만들고 그 위에서 집계한다
    return (f"WITH x AS (\n{body}\n)\n"
            f"SELECT key, label, {v.numerator} AS num, {den} AS den FROM x GROUP BY key, label ORDER BY key")


def compute(onto: Ontology, metric: str, period: str, by: str | None = None, top: int = 0,
            version: str | None = None, run: bool = True) -> Result:
    m = find_metric(onto, metric)
    start, end = parse_period(period)
    v, notes = pick_version(m, start, end, version)
    res = Result(m, v, start, end, by or None, build_sql(onto, m, v, start, end, by or None), notes=notes)
    if not run:
        return res
    from common.database.db import connect
    with connect() as conn, conn.cursor() as cur:
        cur.execute(res.sql)
        rows = [(k, lab, float(n or 0), float(d) if d is not None else None) for k, lab, n, d in cur.fetchall()]
    if m.unit == "percent":
        rows = [r for r in rows if r[3]]
    rk = m.ranking
    if rk and by == rk.by:
        res.excluded = [r for r in rows if r[3] < rk.min_denominator]
        rows = [r for r in rows if r[3] >= rk.min_denominator]
    if top or (rk and by == rk.by):
        rows.sort(key=lambda r: (-value(m, r), str(r[0])))
    res.rows = rows[:top] if top else rows
    return res


def value(m: Metric, row: tuple) -> float:
    _, _, num, den = row
    return num / den * 100 if m.unit == "percent" else num


def fmt(m: Metric, row: tuple) -> str:
    key, label, num, den = row
    name = f"{key} {label}" if label else str(key)
    if m.unit == "percent":
        return f"{name}: {value(m, row):.2f}% ({int(num):,}/{int(den):,})"
    return f"{name}: {int(num):,}{UNIT[m.unit]}"


def render(res: Result) -> str:
    m, v = res.metric, res.version
    last = res.end - timedelta(days=1)
    lines = [f"## {m.name}({m.id}) {res.start}~{last}" + (f", {res.by}별" if res.by else ""),
             f"정의: {m.definition}",
             f"적용 버전: {v.version} (유효 {v.effective_from}~{v.effective_to or ''}"
             + (f", 규칙 {v.rule}" if v.rule else "") + f") 근거: {v.source}",
             f"산식: {v.numerator}" + (f" / {v.denominator}" if v.denominator else "")
             + f", 대상 {SCHEMA}.{view_name(v.over)}" + (f" 중 {v.where}" if v.where else ""),
             f"기간 기준: {m.period} — {m.period_basis}", *res.notes]
    if m.ranking and res.by == m.ranking.by:
        lines.append(f"순위 제외({m.ranking.rule}): 분모 {m.ranking.min_denominator} 미만 {len(res.excluded)}개"
                     + (f" ({', '.join(str(r[0]) for r in res.excluded[:8])}{' ...' if len(res.excluded) > 8 else ''})"
                        if res.excluded else ""))
    lines += [f"{i}. {fmt(m, r)}" for i, r in enumerate(res.rows, 1)] or ["결과 없음"]
    return "\n".join(lines)


def reconcile(onto: Ontology) -> tuple[list[str], int]:
    lines, errors = [], 0
    for m in onto.metrics.values():
        for rc in m.reconcile:
            res = compute(onto, m.id, rc.period, rc.by)
            got = {str(r[0]): r for r in res.rows + res.excluded}
            bad = []
            for key, want in rc.values.items():
                r = got.get(key)
                digits = len(str(want).split(".")[1]) if "." in str(want) else 0
                if r is None:
                    bad.append(f"{key} 없음")
                    continue
                val = round(value(m, r), digits)
                if val != want:
                    bad.append(f"{key} 계산 {val} / 보고서 {want}")
                if key in rc.counts and int(r[3]) != rc.counts[key]:
                    bad.append(f"{key} 분모 {int(r[3])} / 보고서 {rc.counts[key]}")
            errors += bool(bad)
            lines.append(f"{'오류' if bad else 'OK':<4} {m.id} v{res.version.version} {rc.period} {rc.by} "
                         f"— {rc.name}: {len(rc.values)}개 값" + (f" / {', '.join(bad)}" if bad else " 일치"))
    return lines, errors


def index(onto: Ontology) -> str:
    out = []
    for m in onto.metrics.values():
        vs = ", ".join(f"{v.version}({v.effective_from}~{v.effective_to or ''})" for v in m.versions)
        out.append(f"{m.name}({m.id}) 차원 {list(m.dimensions)} 버전 {vs}")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("metric", nargs="?")
    ap.add_argument("--period")
    ap.add_argument("--by")
    ap.add_argument("--top", type=int, default=0)
    ap.add_argument("--version")
    ap.add_argument("--sql", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--reconcile", action="store_true")
    a = ap.parse_args()
    onto = load(level=4)
    if a.list or not (a.metric or a.reconcile):
        print(index(onto))
        return 0
    if a.reconcile:
        lines, errors = reconcile(onto)
        print("\n".join(lines) + f"\n\n오류 {errors}건")
        return 1 if errors else 0
    try:
        res = compute(onto, a.metric, a.period, a.by, a.top, a.version, run=not a.sql)
    except MetricError as e:
        print(e)
        return 1
    print(res.sql if a.sql else render(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
