# 00_text_to_sql

B0. Direct SQL / Text-to-SQL 기준선 — 책 23장

같은 B0라도 SQL을 누가 쓰는지에 따라 둘로 나눠 기록합니다.

| 시스템 | 파일 | SQL을 쓰는 주체 | LLM |
|---|---|---|---|
| `b0` | text_to_sql.py | LLM (스키마 + 테이블마다 예시 행 3개만 봄) | SQL 생성 1~3회 + 답 작성 1회 |
| `b0-fixed` | fixed_sql.py | 사람 (규칙 문서를 읽고 질문마다 미리 작성) | 없음 |

`b0`는 문서 검색, 용어 정의, 업무 규칙을 받지 않습니다. SQL 오류가 나면 오류 메시지를 돌려주고 최대 3번까지 다시 쓰게 합니다.
`b0-fixed`에는 문서 질문(Level 1)과 업무 실행(Level 6)용 SQL이 없습니다. Level 1은 0점, Level 6은 N/A로 채점됩니다.

```bash
python -m benchmark.runners.run_seed --system b0-fixed --runs 1
python -m benchmark.runners.run_seed --system b0 --runs 3
```

결과 파일의 `sql` 필드에 실행한 SQL이 모두 남습니다(`b0`는 다시 쓴 횟수만큼).
