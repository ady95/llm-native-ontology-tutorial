# functions

Function Registry (35장)

함수 등록부는 별도 정의 파일 없이 개념·매핑·지표·규칙·행동 정의에서 만듭니다. 코드는 `../registry.py`입니다.

```bash
python -m ontology_core.registry --list                  # 함수 이름, 종류(조회/행동), 입력, 버전, 지문, 소유 부서
python -m ontology_core.registry --list --profile b9-apply
```

정의에 없는 계산을 함수로 등록해야 할 때 이 폴더에 정의 파일을 둘 수 있게 남겨 둡니다. 35장 실습에서는 쓰지 않습니다.
