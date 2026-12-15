CREATE DATABASE IF NOT EXISTS risk_engine_db;
USE risk_engine_db;

DROP TABLE IF EXISTS entity_edges;
DROP TABLE IF EXISTS risk_ledger;
DROP TABLE IF EXISTS merchants;

CREATE TABLE merchants (
    merchant_id VARCHAR(32) PRIMARY KEY,
    business_name VARCHAR(128) NOT NULL,
    category_policy VARCHAR(32) NOT NULL DEFAULT 'STANDARD',
    verified_average_ticket_size DECIMAL(14,2) NOT NULL,
    historical_standard_deviation DECIMAL(14,2) NOT NULL,
    baseline_transactions_per_minute DECIMAL(8,2) NOT NULL,
    rolling_settlement_cap_inr DECIMAL(14,2) NOT NULL,
    merchant_discount_rate DECIMAL(6,4) NOT NULL DEFAULT 0.0200,
    available_nodal_balance_inr DECIMAL(16,2) NOT NULL DEFAULT 5000000.00,
    quarantined_escrow_balance_inr DECIMAL(16,2) NOT NULL DEFAULT 0.00,
    ewma_current_baseline DECIMAL(14,2) NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

CREATE TABLE risk_ledger (
    ledger_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL,
    merchant_id VARCHAR(32) NOT NULL,
    beneficiary_hash VARCHAR(64) NOT NULL,
    current_transaction_amount DECIMAL(14,2) NOT NULL,
    drift_ratio DECIMAL(10,4) NOT NULL,
    deviation_score DECIMAL(10,4) NOT NULL,
    new_baseline DECIMAL(14,2) NOT NULL,
    ml_fraud_probability DECIMAL(8,4) NOT NULL,
    final_risk_score DECIMAL(8,4) NOT NULL,
    policy_cutoff_used DECIMAL(8,2) NOT NULL,
    settlement_state VARCHAR(32) NOT NULL,
    payload_sha256 CHAR(64) NOT NULL,
    prev_audit_hash CHAR(64) NOT NULL,
    current_audit_hash CHAR(64) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_event_id (event_id),
    INDEX idx_merchant_state (merchant_id, settlement_state)
);

CREATE TABLE entity_edges (
    edge_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    source_entity VARCHAR(64) NOT NULL,
    target_entity VARCHAR(64) NOT NULL,
    risk_hint DECIMAL(8,2) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_entities (source_entity, target_entity)
);

INSERT INTO merchants (
    merchant_id, business_name, category_policy, verified_average_ticket_size,
    historical_standard_deviation, baseline_transactions_per_minute,
    rolling_settlement_cap_inr, merchant_discount_rate, ewma_current_baseline
) VALUES
    ('MERCH_BLR_001', 'Koramangala Electronics Pvt Ltd', 'STANDARD', 18000.00, 4200.00, 0.60, 450000.00, 0.0200, 18000.00),
    ('MERCH_BLR_002', 'Indiranagar Cloud Kitchens', 'STANDARD', 1200.00, 350.00, 3.50, 120000.00, 0.0180, 1200.00),
    ('MERCH_MUM_003', 'Andheri Festive Apparel', 'FESTIVE_RETAIL', 8500.00, 2800.00, 1.40, 600000.00, 0.0220, 8500.00),
    ('MERCH_DEL_004', 'Connaught Travel & Forex', 'HIGH_RISK', 45000.00, 12000.00, 0.30, 900000.00, 0.0250, 45000.00),
    ('MERCH_HYD_005', 'Gachibowli SaaS Billing', 'STANDARD', 24000.00, 5000.00, 0.80, 750000.00, 0.0200, 24000.00),
    ('MERCH_CHN_006', 'T-Nagar Gold & Bullion', 'HIGH_RISK', 65000.00, 15000.00, 0.25, 1200000.00, 0.0240, 65000.00),
    ('MERCH_PUN_007', 'Hinjewadi EdTech Portal', 'STANDARD', 14500.00, 3200.00, 1.10, 500000.00, 0.0190, 14500.00),
    ('MERCH_KOL_008', 'Salt Lake Logistics Hub', 'FESTIVE_RETAIL', 32000.00, 7500.00, 0.70, 800000.00, 0.0210, 32000.00);
