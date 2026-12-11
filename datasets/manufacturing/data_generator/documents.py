"""기업 문서 생성: 업무 규정, 용어집, 설비 매뉴얼, 월간 보고서, 공지.

문서 내용은 생성된 데이터와 맞물린다. 월간 보고서의 수치는 그 달에 유효했던 정의로 계산한다.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from .model import (
    APPROVAL_THRESHOLD_V1, APPROVAL_THRESHOLD_V2, APPROVAL_V2_FROM, COMPONENTS, DEFECT_CODES,
    EQUIPMENT_TYPES, FACTORIES, MIN_INSPECTIONS_FOR_RANKING, PM_INTERVAL_DAYS,
    QUALITY_METRIC_V2_FROM, REPLACED_EQUIPMENT, TYPE_COMPONENTS,
)

PART_NAME = {p: n for p, n, _ in COMPONENTS}
DEFECT_NAME = dict(DEFECT_CODES)
FACTORY_NAME = {c: n for c, n, *_ in FACTORIES}
REPORT_MONTHS = [(2026, m) for m in range(6, 11)]   # 11월 보고서는 기준 일시(11-30) 현재 미발행

TYPE_CHECKS = {
    "CNC가공기": (["주축(스핀들) 이상 소음과 진동 확인", "절삭유 농도와 수위 확인", "툴홀더 체결 상태 확인"],
               ["스핀들 베어링 온도 측정", "서보모터 부하율 이력 점검", "백래시 측정 및 보정"]),
    "프레스": (["유압 압력 게이지 확인", "금형 체결 볼트 점검", "안전 센서 동작 시험"],
            ["유압유 오염도 검사", "금형 마모 측정", "슬라이드 평행도 측정"]),
    "사출성형기": (["실린더 온도 설정값 확인", "호퍼 이물질 점검", "금형 냉각수 유량 확인"],
              ["스크류 마모 측정", "밴드히터 저항 측정", "유압 펌프 소음 점검"]),
    "용접로봇": (["토치 팁 오염 확인", "와이어 공급 상태 확인", "보호가스 유량 확인"],
             ["토치 케이블 절연 점검", "와이어 피더 롤 마모 확인", "감속기 윤활유 교환"]),
    "도장설비": (["노즐 막힘 확인", "부스 배기 상태 확인", "도료 점도 측정"],
             ["에어필터 교체", "노즐 분사 패턴 시험", "모터 절연 저항 측정"]),
    "조립로봇": (["그리퍼 파지력 확인", "원점 복귀 정확도 확인", "근접 센서 감지 확인"],
             ["감속기 백래시 측정", "서보모터 부하율 이력 점검", "케이블 굴곡부 손상 점검"]),
    "비전검사기": (["렌즈 오염 확인", "조명 밝기 확인", "기준 시편 판정 시험"],
              ["카메라 초점 및 캘리브레이션", "조명 수명 점검", "판정 로그 샘플 검토"]),
    "컨베이어": (["벨트 사행 확인", "이상 소음 확인", "비상 정지 동작 시험"],
             ["벨트 장력 측정 및 조정", "베어링 그리스 보충", "전동기 전류 측정"]),
}


def _front(doc_id, title, owner, version="", effective="", status="유효"):
    lines = ["---", f"doc_id: {doc_id}", f"title: {title}", f"owner: {owner}"]
    if version:
        lines.append(f"version: {version}")
    if effective:
        lines.append(f"effective: {effective}")
    lines += [f"status: {status}", "---", ""]
    return "\n".join(lines)


def _won(n):
    return f"{n // 10_000:,}만 원"


def write_all(b, out: Path, defect_rates, factory_rates, ranking) -> int:
    docs: dict[str, str] = {}
    docs.update(_policies())
    docs.update(_glossaries())
    docs.update(_manuals())
    docs.update(_reports(b, defect_rates, ranking))
    docs.update(_notices())
    for rel, text in docs.items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return len(docs)


def _policies():
    v2 = QUALITY_METRIC_V2_FROM.isoformat()
    a2 = APPROVAL_V2_FROM.isoformat()
    return {
        "policies/quality_metric_v1.md": _front("POL-QA-001", "설비 불량률 산정 기준", "품질관리부", "1.0",
                                                "2026-01-01 ~ 2026-08-31", "폐지") + f"""# 설비 불량률 산정 기준 (v1.0)

> 이 기준은 {v2}부로 v2.0으로 대체되어 폐지되었습니다.

## 1. 목적
설비별 품질 수준을 같은 기준으로 비교하기 위해 불량률 산정 방법을 정한다.

## 2. 산식
설비 불량률 = 해당 기간 불합격 판정 검사 건수 / 해당 기간 전체 검사 건수

- 검사 결과는 품질관리시스템(QMS)의 검사 기록을 기준으로 한다.
- 검사 기록은 생산 LOT 번호로 MES 생산 실적과 연결하여 설비를 판별한다.
- 재검사도 하나의 검사로 집계한다.

## 3. 순위 산정
월간 검사 건수가 {MIN_INSPECTIONS_FOR_RANKING}건 미만인 설비는 순위 산정에서 제외한다.
""",
        "policies/quality_metric_v2.md": _front("POL-QA-001", "설비 불량률 산정 기준", "품질관리부", "2.0",
                                                f"{v2} ~") + f"""# 설비 불량률 산정 기준 (v2.0)

## 1. 목적
설비별 품질 수준을 같은 기준으로 비교하기 위해 공식 불량률 산정 방법을 정한다.
이 기준으로 산정한 값을 "공식 불량률"이라 하며, 경영 보고와 설비 평가에는 공식 불량률만 사용한다.

## 2. 산식
공식 불량률 = 유효한 최초 검사 중 불합격 건수 / 유효한 최초 검사 건수

- **재검사 제외**: 같은 LOT을 다시 검사한 기록은 분자와 분모 모두에서 제외한다.
- **무효 검사 제외**: 측정기 교정 기한 만료 등으로 무효 처리된 검사는 제외한다.
- 검사 기록은 생산 LOT 번호로 MES 생산 실적과 연결하여 설비를 판별한다.

## 3. 순위 산정
월간 유효 최초 검사 건수가 {MIN_INSPECTIONS_FOR_RANKING}건 미만인 설비는 순위 산정에서 제외한다.

## 4. 개정 이력
| 버전 | 시행일 | 내용 |
|---|---|---|
| 1.0 | 2026-01-01 | 제정. 재검사 포함 산정 |
| 2.0 | {v2} | 재검사·무효 검사 제외. 재검사 반복 시 불량률이 부풀려지는 문제 개선 |

## 5. 참고
생산 현장에서 자체 집계하는 "현장 불량률"(생산 수량 대비 현장 집계 불량 수량)은 공정 관리용 참고 지표이며 공식 불량률이 아니다.
""",
        "policies/maintenance_approval_v1.md": _front("POL-MT-002", "설비 정비 승인 규정", "설비관리팀", "1.0",
                                                      "2026-01-01 ~ 2026-09-30", "폐지") + f"""# 설비 정비 승인 규정 (v1.0)

> 이 규정은 {a2}부로 v2.0으로 대체되어 폐지되었습니다.

## 1. 승인 기준
예상 비용이 {_won(APPROVAL_THRESHOLD_V1)} 이상인 정비는 작업 전에 공장장의 승인을 받아야 한다.

## 2. 긴급 정비 예외
라인 정지를 동반한 긴급 정비는 작업 후 24시간 이내에 사후 승인을 받을 수 있다.

## 3. 요청 권한
정비 요청은 해당 공장 설비관리팀 직원과 공장장만 등록할 수 있다.
""",
        "policies/maintenance_approval_v2.md": _front("POL-MT-002", "설비 정비 승인 규정", "설비관리팀", "2.0",
                                                      f"{a2} ~") + f"""# 설비 정비 승인 규정 (v2.0)

## 1. 승인 기준
예상 비용이 **{_won(APPROVAL_THRESHOLD_V2)} 이상**인 정비는 작업 전에 공장장의 승인을 받아야 한다.

## 2. 긴급 정비 예외
라인 정지를 동반한 긴급 정비는 작업 후 24시간 이내에 사후 승인을 받을 수 있다.

## 3. 중복 요청 금지
같은 설비에 처리 중(OPEN 또는 APPROVED)인 정비 요청이 있으면 새 요청을 등록하지 않고 기존 요청에 내용을 추가한다.

## 4. 요청 권한
정비 요청은 해당 공장 설비관리팀 직원(엔지니어, 팀장)과 공장장만 등록할 수 있다.

## 5. 개정 이력
| 버전 | 시행일 | 내용 |
|---|---|---|
| 1.0 | 2026-01-01 | 제정. 승인 기준 {_won(APPROVAL_THRESHOLD_V1)} |
| 2.0 | {a2} | 승인 기준을 {_won(APPROVAL_THRESHOLD_V2)}으로 하향, 중복 요청 금지 조항 추가 |
""",
        "policies/equipment_id_management.md": _front("POL-PE-001", "설비 식별자 관리 기준", "생산기술부", "1.0",
                                                      "2026-01-01 ~") + """# 설비 식별자 관리 기준

## 1. 식별자 종류
| 시스템 | 식별자 | 형식 | 예 |
|---|---|---|---|
| MES | 설비 ID | E-{라인}{순번 2자리} | E-101 |
| ERP | 자산번호 | EQ-{6자리} | EQ-000101 |

- 생산과 품질 업무는 MES 설비 ID를 쓴다.
- 정비(CMMS)와 자산 관리는 ERP 자산번호를 쓴다.
- MES 설비 정보의 ERP 자산번호 항목으로 두 식별자를 연결한다.

## 2. 설비 교체
설비를 교체하면 MES 설비 ID는 유지하고 ERP 자산번호는 새로 발급한다.
교체 내역은 ERP 자산 비고란과 설비 교체 공지에 기록한다.
MES의 ERP 자산번호 항목은 생산기술부가 교체 후 갱신한다.

## 3. 공장 코드
ERP는 F100(평택), F200(구미), F300(창원)을, MES는 PT, GM, CW를 쓴다.
""",
    }


def _glossaries():
    return {
        "glossary/production_glossary.md": _front("GLS-PRD-001", "생산 용어집", "생산기술부", "1.2") + """# 생산 용어집

| 용어 | 정의 |
|---|---|
| LOT | 같은 설비에서 같은 제품을 연속 생산한 단위. MES가 LOT 번호를 발급한다 |
| 생산 수량 | LOT의 완성 수량 |
| 불량률 | 현장에서 집계한 불량 수량 / 생산 수량. 교대조 종료 시 작업자가 입력한다 |
| 가동률 | 계획 가동 시간 대비 실제 가동 시간 |
| 설비 | MES에 등록된 생산 설비. 설비 ID(E-xxx)로 구분한다 |
| 교대조 | A조 06~14시, B조 14~22시, C조 22~06시 |
""",
        "glossary/quality_glossary.md": _front("GLS-QA-001", "품질 용어집", "품질관리부", "2.0") + """# 품질 용어집

| 용어 | 정의 |
|---|---|
| 검사 | LOT에서 표본을 추출해 합격(PASS)·불합격(FAIL)을 판정하는 활동 |
| 최초 검사 | LOT에 대한 첫 번째 검사 |
| 재검사 | 불합격 LOT을 수리·선별한 뒤 다시 검사하는 것 |
| 무효 검사 | 측정기 교정 만료 등 검사 조건 미충족으로 결과를 인정하지 않는 검사 |
| 불량률 | 공식 불량률을 말한다. 산정 기준(POL-QA-001)을 따른다 |
| 불량 코드 | D01 치수불량, D02 외관불량, D03 기능불량, D04 용접불량, D05 도장불량, D06 이물질 |
""",
    }


def _manuals():
    docs = {}
    for etype, (_, defects, model) in EQUIPMENT_TYPES.items():
        daily, pm = TYPE_CHECKS[etype]
        parts = "\n".join(f"| {p} | {PART_NAME[p]} |" for p in TYPE_COMPONENTS[etype])
        defect_list = ", ".join(f"{c} {DEFECT_NAME[c]}" for c in defects)
        docs[f"manuals/{etype}.md"] = _front(f"MAN-{model}", f"{etype} 운전·점검 매뉴얼", "설비관리팀", "3.1") + f"""# {etype} 운전·점검 매뉴얼

적용 모델: {model}-A, {model}-B, {model}-C

## 1. 일상 점검 (매 교대 시작 전)
""" + "\n".join(f"- {c}" for c in daily) + f"""

## 2. 정기 점검 (예방정비, {PM_INTERVAL_DAYS}일 주기)
마지막 예방정비 완료일로부터 {PM_INTERVAL_DAYS}일 이내에 아래 항목을 점검한다.
""" + "\n".join(f"{i}. {c}" for i, c in enumerate(pm, 1)) + f"""

점검 결과는 설비보전시스템(CMMS)에 예방정비(PM) 작업으로 등록한다.

## 3. 구성 부품
| 부품번호 | 부품명 |
|---|---|
{parts}

## 4. 주요 불량 유형
이 설비에서 주로 발생하는 불량: {defect_list}

## 5. 이상 징후와 조치
- 불량이 연속으로 발생하면 즉시 생산을 멈추고 설비관리팀에 정비를 요청한다.
- 예방정비 주기를 넘긴 설비는 불량 발생 가능성이 높아지므로 우선 점검한다.
"""
    return docs


def _factory_rate(b, month, definition):
    lot_eq = {r["lot_no"]: r["equipment_id"] for r in b.tables["mes.production_event"]}
    fac = {e["equipment_id"]: e["factory"] for e in b.equipment}
    total, fail = defaultdict(int), defaultdict(int)
    for r in b.tables["qms.inspection"]:
        if (int(r["inspected_at"][:4]), int(r["inspected_at"][5:7])) != month:
            continue
        if definition == "quality_v2" and (r["is_reinspection"] or not r["is_valid"]):
            continue
        f = fac[lot_eq[r["lot_no"]]]
        total[f] += 1
        fail[f] += r["result"] == "FAIL"
    return {f: (fail[f] / total[f], total[f]) for f in sorted(total)}


def _reports(b, defect_rates, ranking):
    docs = {}
    for y, m in REPORT_MONTHS:
        definition = "quality_v2" if (y, m) >= (QUALITY_METRIC_V2_FROM.year, QUALITY_METRIC_V2_FROM.month) else "quality_v1"
        label = "v2.0 (재검사·무효 검사 제외)" if definition == "quality_v2" else "v1.0 (재검사 포함)"
        fr = _factory_rate(b, (y, m), definition)
        top = ranking(defect_rates(b.tables, (y, m), definition), 5)
        rows_f = "\n".join(f"| {FACTORY_NAME[f]} | {v[1]:,} | {v[0] * 100:.1f}% |" for f, v in fr.items())
        rows_t = "\n".join(f"| {i} | {r['equipment_id']} | {r['base']} | {r['rate'] * 100:.1f}% |"
                           for i, r in enumerate(top, 1))
        docs[f"reports/quality_monthly_{y}-{m:02d}.md"] = _front(
            f"RPT-QA-{y}{m:02d}", f"{y}년 {m}월 품질 월간 보고", "품질관리부") + f"""# {y}년 {m}월 품질 월간 보고

산정 기준: 설비 불량률 산정 기준 {label}

## 공장별 불량률
| 공장 | 검사 건수 | 불량률 |
|---|---|---|
{rows_f}

## 불량률 상위 설비
| 순위 | 설비 | 검사 건수 | 불량률 |
|---|---|---|---|
{rows_t}
"""
        prod = ranking(defect_rates(b.tables, (y, m), "production"), 5)
        made = defaultdict(int)
        fac = {e["equipment_id"]: e["factory"] for e in b.equipment}
        for r in b.tables["mes.production_event"]:
            if (int(r["started_at"][:4]), int(r["started_at"][5:7])) == (y, m):
                made[fac[r["equipment_id"]]] += r["qty_produced"]
        rows_p = "\n".join(f"| {FACTORY_NAME[f]} | {made[f]:,} |" for f in sorted(made))
        rows_d = "\n".join(f"| {i} | {r['equipment_id']} | {r['rate'] * 100:.1f}% |"
                           for i, r in enumerate(prod, 1))
        docs[f"reports/production_monthly_{y}-{m:02d}.md"] = _front(
            f"RPT-PRD-{y}{m:02d}", f"{y}년 {m}월 생산 실적 보고", "생산기술부") + f"""# {y}년 {m}월 생산 실적 보고

## 공장별 생산 수량
| 공장 | 생산 수량 |
|---|---|
{rows_p}

## 불량률 상위 설비 (현장 집계 기준)
| 순위 | 설비 | 불량률 |
|---|---|---|
{rows_d}
"""
    return docs


def _notices():
    r = REPLACED_EQUIPMENT
    return {
        "notices/equipment_replacement_E-305.md": _front("NTC-PE-2607", f"{r['equipment_id']} 설비 교체 공지",
                                                         "생산기술부") + f"""# {r['equipment_id']} 설비 교체 공지

- 대상: 평택공장 하우징 용접라인(L-03) 용접로봇 {r['equipment_id']}
- 교체일: {r['replaced_on']}
- 사유: 노후화에 따른 신규 설비 교체
- 자산번호: 구 {r['old_asset']} → 신규 {r['new_asset']}
- MES 설비 ID는 {r['equipment_id']}로 유지합니다.
- 교체 이후 정비 이력은 신규 자산번호로 조회하십시오.
""",
    }
