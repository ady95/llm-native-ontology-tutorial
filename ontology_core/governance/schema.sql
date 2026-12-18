-- 36장 거버넌스 기록. python -m ontology_core.governance --apply 로 만든다.
-- 원천 테이블(erp, mes, qms, cmms)과 의미 계층(sem)은 건드리지 않고 ops 스키마에만 쓴다.
CREATE SCHEMA IF NOT EXISTS ops;

-- 감사 기록: 행동을 실행할 때마다 한 줄. 기록한 것(done)뿐 아니라 막힌 것(blocked)과 입력 오류(invalid)도 남긴다.
CREATE TABLE IF NOT EXISTS ops.action_log (
    log_id           bigserial PRIMARY KEY,
    idem_key         text UNIQUE,                  -- 멱등 키. 같은 키는 한 번만 실행한다
    session          text,                         -- 대화·작업 단위 (에이전트 실행 하나)
    action           text NOT NULL,                -- 행동 ID
    function         text NOT NULL,                -- 등록부의 함수 이름
    fingerprint      text NOT NULL,                -- 함수 지문 (행동·규칙·흐름 정의의 해시)
    ontology_version text NOT NULL,
    actor            text NOT NULL,                -- 실행자 (실행 환경이 채운다)
    executed_at      timestamp NOT NULL,           -- 업무 시각
    recorded_at      timestamptz NOT NULL DEFAULT now(),
    target_key       text,                         -- 만든·바꾼 기록의 키
    params           jsonb NOT NULL,
    status           text NOT NULL CHECK (status IN ('done', 'blocked', 'invalid')),
    criteria         jsonb NOT NULL,               -- 검증 응답 모양 (전제, 규칙별 결과, 입력별 결과, 알림)
    rule_versions    jsonb NOT NULL,               -- 판정한 규칙과 버전
    before           jsonb,
    after            jsonb,
    response         text NOT NULL,                -- 실행자(에이전트)에게 돌려준 글
    request_text     text                          -- 사람이 한 요청 (에이전트 실행이면 질문)
);
CREATE INDEX IF NOT EXISTS action_log_target ON ops.action_log (target_key);
CREATE INDEX IF NOT EXISTS action_log_session ON ops.action_log (session);

-- 감사 기록은 덧붙이기만 한다. 고치거나 지우려 하면 오류다. (실습 초기화는 --reset의 TRUNCATE로만)
CREATE OR REPLACE FUNCTION ops.append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '감사 기록(ops.action_log)은 고치거나 지울 수 없습니다';
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS action_log_append_only ON ops.action_log;
CREATE TRIGGER action_log_append_only BEFORE UPDATE OR DELETE ON ops.action_log
    FOR EACH ROW EXECUTE FUNCTION ops.append_only();

-- 할 일: 흐름 정의의 tasks. 알리는 규칙(R-04)이 걸리면 열고, 정해진 행동이 닫는다.
CREATE TABLE IF NOT EXISTS ops.task (
    task_id     bigserial PRIMARY KEY,
    workflow    text NOT NULL,
    task        text NOT NULL,
    rule        text NOT NULL,
    target_key  text NOT NULL,
    assignee    text,
    status      text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSED')),
    opened_log  bigint NOT NULL REFERENCES ops.action_log,
    closed_log  bigint REFERENCES ops.action_log,
    opened_at   timestamp NOT NULL,
    closed_at   timestamp
);
-- 같은 기록에 같은 할 일은 하나만 열려 있다
CREATE UNIQUE INDEX IF NOT EXISTS task_open_once ON ops.task (task, target_key) WHERE status = 'OPEN';
