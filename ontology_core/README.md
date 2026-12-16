# ontology_core

경량 Ontology Core (PART 6). MVO 단계별 정의를 YAML로 두고 코드처럼 검증·버전 관리합니다.

| 위치 | 단계 | 장 | 상태 |
|---|---|---|---|
| `concepts/` | MVO-1 개념 | 29장 | 28개 |
| `relationships/` | MVO-2 관계 | 29장 | 24개 |
| `mappings/` | MVO-3 매핑 | 30장 | 준비 중 |
| `metrics/`, `rules/` | MVO-4 지표·규칙 | 31장 | 준비 중 |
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

```bash
python -m ontology_core.validate                     # 검증 (오류 시 종료 코드 1)
python -m ontology_core.validate --export-schema     # model.py를 고친 뒤 스키마 다시 생성
python -m ontology_core.diff mvo-v0.1.0 mvo-v0.2.0   # 버전 비교
python -m pytest tests/test_ontology_core.py -q
```

버전 규칙: 개념·관계 삭제, 상위 개념 변경, 관계의 방향·개수 변경은 MAJOR / 추가, 이름 변경, 동의어 삭제는 MINOR /
정의·근거 수정과 동의어 추가는 PATCH.
