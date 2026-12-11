-- AI Manufacturing Corp. 공통 실습 데이터베이스 스키마
-- 시스템마다 스키마를 나눈다: erp(경영·자산), mes(생산), qms(품질), cmms(설비보전)
-- 시스템 간에는 외래 키를 두지 않는다. 실제 기업처럼 코드와 식별자로만 느슨하게 연결된다.

DROP SCHEMA IF EXISTS erp CASCADE;
DROP SCHEMA IF EXISTS mes CASCADE;
DROP SCHEMA IF EXISTS qms CASCADE;
DROP SCHEMA IF EXISTS cmms CASCADE;

CREATE SCHEMA erp;
CREATE SCHEMA mes;
CREATE SCHEMA qms;
CREATE SCHEMA cmms;

-- ===== ERP =====
CREATE TABLE erp.factory (
    factory_code  TEXT PRIMARY KEY,          -- 예: F100
    factory_name  TEXT NOT NULL,
    region        TEXT NOT NULL
);

CREATE TABLE erp.department (
    dept_code     TEXT PRIMARY KEY,
    dept_name     TEXT NOT NULL,             -- 생산팀, 품질관리부, 설비관리팀 ...
    factory_code  TEXT REFERENCES erp.factory  -- 본사 부서는 NULL
);

CREATE TABLE erp.employee (
    emp_id        TEXT PRIMARY KEY,
    emp_name      TEXT NOT NULL,
    dept_code     TEXT NOT NULL REFERENCES erp.department,
    role          TEXT NOT NULL              -- OPERATOR, ENGINEER, INSPECTOR, MANAGER, PLANT_MANAGER
);

CREATE TABLE erp.product (
    product_code  TEXT PRIMARY KEY,          -- 예: P-001
    product_name  TEXT NOT NULL,
    category      TEXT NOT NULL,
    unit_price    INTEGER NOT NULL
);

CREATE TABLE erp.asset (
    asset_id      TEXT PRIMARY KEY,          -- 예: EQ-000101 (ERP 자산번호)
    asset_name    TEXT NOT NULL,
    factory_code  TEXT NOT NULL REFERENCES erp.factory,
    cost_center   TEXT NOT NULL,
    acquired_on   DATE NOT NULL,
    status        TEXT NOT NULL,             -- ACTIVE, RETIRED
    remark        TEXT
);

-- ===== MES =====
CREATE TABLE mes.line (
    line_id       TEXT PRIMARY KEY,          -- 예: L-01
    line_name     TEXT NOT NULL,
    plant_code    TEXT NOT NULL              -- MES 공장 코드: PT, GM, CW (ERP와 다름)
);

CREATE TABLE mes.equipment (
    equipment_id   TEXT PRIMARY KEY,         -- 예: E-101 (MES 설비 ID)
    line_id        TEXT NOT NULL REFERENCES mes.line,
    equipment_type TEXT NOT NULL,
    model          TEXT NOT NULL,
    erp_asset_no   TEXT,                     -- ERP 자산번호. 누락되거나 갱신되지 않은 값이 있다
    installed_on   DATE NOT NULL
);

CREATE TABLE mes.production_event (
    event_id            TEXT PRIMARY KEY,
    lot_no              TEXT NOT NULL UNIQUE,
    equipment_id        TEXT NOT NULL REFERENCES mes.equipment,
    product_code        TEXT NOT NULL,       -- ERP 제품 코드
    shift               TEXT NOT NULL,       -- A, B, C
    started_at          TIMESTAMP NOT NULL,
    ended_at            TIMESTAMP NOT NULL,
    qty_produced        INTEGER NOT NULL,
    qty_defect_reported INTEGER NOT NULL     -- 생산 현장이 자체 집계한 불량 수량
);

-- ===== QMS =====
CREATE TABLE qms.defect_code (
    defect_code   TEXT PRIMARY KEY,
    defect_name   TEXT NOT NULL
);

CREATE TABLE qms.inspection (
    inspection_id        TEXT PRIMARY KEY,
    lot_no               TEXT NOT NULL,      -- MES lot_no로만 생산 이력과 연결된다
    inspected_at         TIMESTAMP NOT NULL,
    inspector_id         TEXT NOT NULL,
    sample_qty           INTEGER NOT NULL,
    result               TEXT NOT NULL,      -- PASS, FAIL
    is_reinspection      BOOLEAN NOT NULL,
    original_inspection_id TEXT REFERENCES qms.inspection,
    is_valid             BOOLEAN NOT NULL,   -- 측정기 교정 만료 등으로 무효 처리된 검사는 FALSE
    invalid_reason       TEXT
);

CREATE TABLE qms.defect (
    defect_id     TEXT PRIMARY KEY,
    inspection_id TEXT NOT NULL REFERENCES qms.inspection,
    defect_code   TEXT NOT NULL REFERENCES qms.defect_code,
    defect_qty    INTEGER NOT NULL
);

-- ===== CMMS =====
CREATE TABLE cmms.component (
    part_no       TEXT PRIMARY KEY,
    part_name     TEXT NOT NULL,
    spec          TEXT NOT NULL
);

CREATE TABLE cmms.equipment_component (
    asset_id      TEXT NOT NULL,             -- ERP 자산번호 기준
    part_no       TEXT NOT NULL REFERENCES cmms.component,
    PRIMARY KEY (asset_id, part_no)
);

CREATE TABLE cmms.maintenance_order (
    order_id          TEXT PRIMARY KEY,
    asset_id          TEXT NOT NULL,         -- ERP 자산번호 기준 (MES 설비 ID 아님)
    order_type        TEXT NOT NULL,         -- PM(예방), CM(사후)
    line_stopped      BOOLEAN NOT NULL,      -- 라인 정지를 동반한 긴급 정비 여부
    requested_by      TEXT NOT NULL,
    requested_at      TIMESTAMP NOT NULL,
    completed_at      TIMESTAMP,
    downtime_min      INTEGER NOT NULL,
    cost_krw          INTEGER NOT NULL,
    approved_by       TEXT,
    approved_at       TIMESTAMP,
    status            TEXT NOT NULL,         -- COMPLETED
    note              TEXT
);

CREATE TABLE cmms.maintenance_request (
    request_id        TEXT PRIMARY KEY,
    asset_id          TEXT NOT NULL,
    requested_by      TEXT NOT NULL,
    requested_at      TIMESTAMP NOT NULL,
    reason            TEXT NOT NULL,
    estimated_cost_krw INTEGER NOT NULL,
    status            TEXT NOT NULL          -- OPEN, APPROVED, REJECTED, DONE
);
