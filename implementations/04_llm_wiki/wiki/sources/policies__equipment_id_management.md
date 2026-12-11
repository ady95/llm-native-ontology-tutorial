# 설비 식별자 관리 기준 원천 요약

요약: 설비 식별자 관리 기준은 MES와 ERP 식별자, 설비 교체 시 처리 및 공장 코드를 규정한다. (출처: policies/equipment_id_management.md)

## 내용
- 문서 ID는 POL-PE-001, 소유 부서는 생산기술부, 버전은 1.0, 시행일은 2026-01-01, 상태는 유효다. (출처: policies/equipment_id_management.md)
- MES 설비 ID는 E-{라인}{순번 2자리} 형식이며 예는 E-101이다. ERP 자산번호는 EQ-{6자리} 형식이며 예는 EQ-000101이다. (출처: policies/equipment_id_management.md)
- 생산과 품질 업무에는 MES 설비 ID를, 정비(CMMS)와 자산 관리에는 ERP 자산번호를 쓴다. 두 식별자는 MES 설비 정보의 ERP 자산번호 항목으로 연결한다. (출처: policies/equipment_id_management.md)
- 설비 교체 시 MES 설비 ID는 유지하고 ERP 자산번호는 새로 발급한다. 교체 내역은 ERP 자산 비고란과 설비 교체 공지에 기록하며, 생산기술부가 교체 후 MES의 ERP 자산번호 항목을 갱신한다. (출처: policies/equipment_id_management.md)
- ERP 공장 코드는 평택 F100, 구미 F200, 창원 F300이며 MES 공장 코드는 각각 PT, GM, CW다. (출처: policies/equipment_id_management.md)

## 관련 페이지
- [[concepts/설비-식별자-관리-기준.md]]
- [[concepts/MES-설비-ID.md]]
- [[concepts/ERP-자산번호.md]]
- [[concepts/공장-코드.md]]
- [[entities/생산기술부.md]]
