# ontology_core

경량 Ontology Core (PART 6). MVO 단계별 정의를 YAML로 두고 코드처럼 검증·버전 관리합니다.

| 위치 | 단계 | 장 | 상태 |
|---|---|---|---|
| `concepts/` | MVO-1 개념 | 29장 | 28개 |
| `relationships/` | MVO-2 관계 | 29장 | 24개 |
| `mappings/` | MVO-3 매핑 | 30장 | 개념 23개, 관계 24개, 코드 대응표 1개 |
| `metrics/`, `rules/` | MVO-4 지표·규칙 | 31장 | 지표 3개(버전 4개), 규칙 6개(버전 8개) |
| `actions/`, `functions/`, `governance/` | MVO-5 실행·정책 | 32장 | 준비 중 |

| 파일 | 내용 |
|---|---|
| `ontology.yaml` | 이름과 버전. 버전은 git 태그 `mvo-vX.Y.Z`로도 남깁니다 |
| `model.py` | Pydantic 모델. 정의 형식의 유일한 원본 |
| `schema/*.schema.json` | `model.py`에서 생성한 JSON Schema (편집기용) |
| `loader.py` | 작업 트리나 git 태그 시점의 정의를 읽어 `Ontology` 객체로 만듭니다 |
| `validate.py` | 형식·참조·이름 충돌·순환 검사와 스키마 최신 여부 확인 |
| `diff.py` | 두 버전의 변경을 MAJOR·MINOR·PATCH로 분류하고 버전 올림을 검사 |
| `lookup.py` | 정의를 글로 바꿉니다. 에이전트의 `lookup_ontology` 도구가 씁니다 |
| `semantic.py` | 매핑으로 의미 계층(`sem` 스키마 뷰)을 만들고, 데이터 위에서 검사하고, 식별자를 해석합니다 (30장) |
| `metric.py` | 지표 정의를 sem 뷰 위의 SQL로 바꿔 계산하고, 공식 보고서 수치와 대조합니다 (31장) |
| `rule.py` | 규칙 정의로 기록과 등록 전 요청을 판정하고, 규칙에 붙은 경계값 예제를 돌립니다 (31장) |

```bash
python -m ontology_core.validate                     # 검증 (오류 시 종료 코드 1)
python -m ontology_core.validate --export-schema     # model.py를 고친 뒤 스키마 다시 생성
python -m ontology_core.diff mvo-v0.1.0 mvo-v0.2.0   # 버전 비교
python -m ontology_core.semantic --apply             # sem 뷰 생성 (DB 필요)
python -m ontology_core.semantic --check             # 키 중복, 관계 개수, 끊긴 참조, 출처 대조
python -m ontology_core.metric OfficialDefectRate --period 2026-11 --by equipment --top 5
python -m ontology_core.metric --reconcile           # 지표 정의를 공식 보고서 수치와 대조
python -m ontology_core.rule MaintenanceOrder --since 2026-10-01
python -m ontology_core.rule --test                  # 규칙 경계값 예제
python -m pytest tests/test_ontology_core.py -q
```

버전 규칙: 개념·관계 삭제, 상위 개념 변경, 관계의 방향·개수 변경은 MAJOR / 추가, 이름 변경, 동의어 삭제는 MINOR /
정의·근거 수정과 동의어 추가는 PATCH.
매핑은 sem 뷰의 키·열 이름 변경과 열 삭제가 MAJOR, 결과가 달라지는 SQL·조건 변경과 매핑 추가가 MINOR, 규칙 설명 수정이 PATCH.
지표·규칙은 이미 낸 결과(지난 기간의 지표 값, 지난 기록의 판정)가 바뀌는 변경이 MAJOR, 규정 개정(새 버전 추가와 현재 버전 종료일 지정)이 MINOR,
설명·근거·예제 수정이 PATCH.
