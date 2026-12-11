---
name: equipment-identity
description: MES 설비 ID(E-101 형식)와 ERP 자산번호(EQ-000101 형식), MES 공장 코드(PT·GM·CW)와 ERP 공장 코드(F100·F200·F300)를 서로 변환한다. 설비의 정비 이력·부품·비용을 조회할 때, 설비 ID와 자산번호를 오가는 조인이 필요할 때, 정비 요청 대상 자산을 정할 때 사용한다.
metadata:
  owner: 생산기술부
  rules: R-10
  version: "1.0"
---
# 설비 식별자 해석

## 규칙 (R-10 설비 식별자 관리 기준)

- 설비의 기준 식별자는 MES 설비 ID(E-xxx)다. 정비(CMMS)와 자산 관리(ERP)는 ERP 자산번호(EQ-xxxxxx)를 쓴다.
- 설비를 교체하면 ERP 자산번호가 새로 발급된다. 대응 관계는 ERP 자산 비고(erp.asset.remark)와 설비 교체 공지가 기준이다.
- mes.equipment.erp_asset_no는 비어 있거나 교체 전 값으로 남아 있을 수 있다. 이 컬럼으로 바로 조인하지 않는다.

## 절차

1. 설비 ID와 자산번호를 바꿔야 하면 스크립트를 실행한다.
   - 하나 또는 여러 개: run_skill_script("equipment-identity", "resolve.py", ["E-305", "EQ-000207"])
   - 라인 전체: run_skill_script("equipment-identity", "resolve.py", ["--line", "L-10"])
2. 새 작업(정비 요청 등)에는 출력의 "현재 자산번호"를 쓴다.
3. 과거 이력(정비, 부품, 비용)을 조회할 때는 "과거 자산번호"까지 모두 포함한다. 교체 전후 이력이 서로 다른 자산번호에 나뉘어 있다.

## 공장 코드 대응

| ERP 공장 코드 | MES 공장 코드 | 공장 |
|---|---|---|
| F100 | PT | 평택공장 |
| F200 | GM | 구미공장 |
| F300 | CW | 창원공장 |
