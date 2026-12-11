# data_generator

```bash
python -m datasets.manufacturing.data_generator.generate --scale 0.1 --seed 20261130
```

- `model.py`: 고정 마스터 데이터, 정책 변경 시점, 의도적으로 심는 상황(PLANTED)
- `generate.py`: 일 단위 시뮬레이션(정비 → 생산 → 검사), 정책 위반 사례, 정답 계산과 검증
- `documents.py`: 규정, 용어집, 매뉴얼, 월간 보고서, 공지

생성기는 의도한 상황(공식 불량률 1위 E-305 등)이 실제로 만들어졌는지 검증하고, 실패하면 오류로 끝납니다.
