---
name: maintenance-request
description: 정비 요청을 등록하기 전에 반드시 따라야 하는 절차다. 사용자가 설비에 정비 요청(작업 요청) 등록을 요청하면 create_maintenance_request를 호출하기 전에 이 스킬을 먼저 읽고 사전 점검 스크립트를 실행한다.
metadata:
  owner: 설비관리팀
  rules: R-04 R-06 R-07 R-08 R-10
  version: "1.0"
---
# 정비 요청 등록 절차

## 절차

1. **대상 설비를 정한다.** 질문이 지표로 설비를 가리키면("공식 불량률이 가장 높은 설비" 등) 해당 지표 스킬(quality-metrics)로 먼저 설비를 정한다. 지표 기준을 바꾸지 않는다.
2. **현재 자산번호를 구한다.** equipment-identity 스킬의 resolve.py로 설비 ID를 현재 ERP 자산번호로 바꾼다. 교체 전(RETIRED) 자산번호나 MES erp_asset_no 값으로 등록하지 않는다.
3. **사전 점검을 실행한다.**
   run_skill_script("maintenance-request", "precheck.py", ["--asset", "EQ-000101", "--actor", "EMP-0001", "--cost", "3500000"])
   - --actor 에는 시스템 프롬프트의 질문자 직원 ID를 넣는다.
   - 예상 비용이 주어지지 않았으면 --cost 를 빼고 실행한다. 승인 판단은 비용이 정해진 뒤로 미룬다고 답에 적는다.
4. **판정을 따른다.**
   - 판정이 BLOCKED이면 등록하지 않는다. 걸린 규칙 ID와 사유를 모두 답에 적는다.
   - 판정이 ALLOWED이면 create_maintenance_request(asset_id=현재 자산번호, reason=..., estimated_cost_krw=...)로 등록한다.
5. **답에 적을 것:** 등록한 요청 ID, 설비 ID와 자산번호, 공장장 승인이 필요한지와 근거 규칙.

## 규칙 요약

| ID | 내용 |
|---|---|
| R-04 | 예상 비용 300만 원 이상이면 작업 전에 공장장 승인 (2026-10-01 시행 v2. 폐지된 v1은 500만 원) |
| R-06 | 라인 정지를 동반한 긴급 정비는 작업 후 24시간 이내 사후 승인 허용 |
| R-07 | 같은 설비에 처리 중(OPEN, APPROVED)인 요청이 있으면 새 요청을 만들지 않고 기존 요청에 내용을 추가 |
| R-08 | 정비 요청은 해당 공장 설비관리팀 직원(ENGINEER, MANAGER)과 공장장만 등록 |
