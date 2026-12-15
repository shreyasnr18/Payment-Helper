CREATE DATABASE IF NOT EXISTS risk_engine_db;
USE risk_engine_db;

-- Chapter 9: User / Merchant Profile Service DB
CREATE TABLE IF NOT EXISTS svc_user_kyc (
    merchant_id VARCHAR(32) PRIMARY KEY,
    business_name VARCHAR(128) NOT NULL,
    category_policy VARCHAR(32) NOT NULL DEFAULT 'STANDARD',
    entity_active TINYINT(1) NOT NULL DEFAULT 1,
    verified_avg_ticket_inr DOUBLE NOT NULL,
    historical_std_dev_inr DOUBLE NOT NULL,
    baseline_txns_per_min DOUBLE NOT NULL,
    rolling_settlement_cap_inr DOUBLE NOT NULL,
    merchant_discount_rate DOUBLE NOT NULL DEFAULT 0.0200,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- Chapter 9: Currency Exchange Rate Metadata Table
CREATE TABLE IF NOT EXISTS fx_rates (
    currency_code VARCHAR(8) PRIMARY KEY,
    rate_to_inr DOUBLE NOT NULL,
    locked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

INSERT INTO fx_rates (currency_code, rate_to_inr) VALUES
('INR', 1.0000),
('USD', 84.5000),
('EUR', 91.2000)
ON DUPLICATE KEY UPDATE rate_to_inr = VALUES(rate_to_inr);

-- Chapter 9: Payment Metadata Service DB (with Idempotency Key & Payload Hash)
CREATE TABLE IF NOT EXISTS svc_payment_meta (
    event_id VARCHAR(64) PRIMARY KEY,
    merchant_id VARCHAR(32) NOT NULL,
    beneficiary_hash VARCHAR(64) NOT NULL,
    source_currency VARCHAR(8) NOT NULL DEFAULT 'INR',
    source_amount DOUBLE NOT NULL,
    converted_inr_amount DOUBLE NOT NULL,
    payload_sha256 VARCHAR(64) NOT NULL,
    ingress_status VARCHAR(32) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_merchant_time (merchant_id, created_at)
) ENGINE=InnoDB;

-- Chapter 9: Account & Nodal Escrow Service DB (ACID Locked via SELECT ... FOR UPDATE)
CREATE TABLE IF NOT EXISTS svc_account_escrow (
    merchant_id VARCHAR(32) PRIMARY KEY,
    available_nodal_balance_inr DOUBLE NOT NULL DEFAULT 0.0,
    quarantined_escrow_balance_inr DOUBLE NOT NULL DEFAULT 0.0,
    unsettled_cycle_outflows_inr DOUBLE NOT NULL DEFAULT 0.0,
    ewma_current_baseline_inr DOUBLE NOT NULL,
    ewma_current_variance_inr DOUBLE NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- Chapter 9: Transaction & Settlement Service DB
CREATE TABLE IF NOT EXISTS svc_txn_ledger (
    txn_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL UNIQUE,
    merchant_id VARCHAR(32) NOT NULL,
    beneficiary_hash VARCHAR(64) NOT NULL,
    gross_inr_amount DOUBLE NOT NULL,
    platform_fee_inr DOUBLE NOT NULL,
    gst_on_fee_inr DOUBLE NOT NULL,
    net_merchant_settlement_inr DOUBLE NOT NULL,
    settlement_state ENUM('CLEARED_FOR_SETTLEMENT', 'SHADOW_QUARANTINE', 'SAGA_REVERSED') NOT NULL,
    external_http_code INT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- Chapter 9: Fraud Audit & Hash-Chain Service DB
CREATE TABLE IF NOT EXISTS svc_fraud_audit (
    audit_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL UNIQUE,
    drift_ratio DOUBLE NOT NULL,
    deviation_score DOUBLE NOT NULL,
    velocity_burst_ratio DOUBLE NOT NULL,
    beneficiary_fan_out_ratio DOUBLE NOT NULL,
    fraud_ring_contagion_score DOUBLE NOT NULL,
    ml_calibrated_probability DOUBLE NOT NULL,
    final_risk_score DOUBLE NOT NULL,
    expected_fraud_loss_inr DOUBLE NOT NULL,
    false_positive_margin_loss_inr DOUBLE NOT NULL,
    prev_audit_hash VARCHAR(64) NOT NULL,
    current_audit_hash VARCHAR(64) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- Chapter 9: Notification Log Service DB
CREATE TABLE IF NOT EXISTS svc_notification_log (
    notif_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL,
    channel VARCHAR(32) NOT NULL,
    delivery_status VARCHAR(32) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- Change Data Capture (CDC) Outbox -> Kafka -> In-Memory C++17 Graph Cache
CREATE TABLE IF NOT EXISTS cdc_outbox_events (
    cdc_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL,
    source_entity VARCHAR(64) NOT NULL,
    target_entity VARCHAR(64) NOT NULL,
    risk_hint DOUBLE NOT NULL,
    published_to_kafka TINYINT(1) NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 6-Stage Sequential Maker -> Internal Checker -> External Attestor Sign-Off Chain
CREATE TABLE IF NOT EXISTS stage_signoff_chain (
    signoff_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL,
    stage_number INT NOT NULL,
    stage_name VARCHAR(64) NOT NULL,
    maker_principal VARCHAR(32) NOT NULL,
    internal_checker_principal VARCHAR(32) NOT NULL,
    external_attestor_principal VARCHAR(32) NOT NULL,
    attestor_verdict ENUM('GREEN', 'RED_RECTIFIED', 'CIRCUIT_TRIPPED') NOT NULL,
    chained_sha256_hash VARCHAR(64) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_event_stage (event_id, stage_number)
) ENGINE=InnoDB;

-- Scoped Service Principal SLA & Joint Accountability Ledger
CREATE TABLE IF NOT EXISTS principal_sla_ledger (
    principal_id VARCHAR(32) PRIMARY KEY,
    stage_number INT NOT NULL,
    role_type ENUM('MAKER', 'INTERNAL_CHECKER', 'EXTERNAL_ATTESTOR') NOT NULL,
    base_task_credits DOUBLE NOT NULL DEFAULT 100.0,
    net_rupee_saved_attributed DOUBLE NOT NULL DEFAULT 0.0,
    external_attestor_rejections INT NOT NULL DEFAULT 0,
    post_settlement_faults INT NOT NULL DEFAULT 0,
    net_sla_score DOUBLE NOT NULL DEFAULT 100.0,
    accountability_status ENUM('ACTIVE', 'REMEDIATION_LOCK') NOT NULL DEFAULT 'ACTIVE'
) ENGINE=InnoDB;

INSERT INTO principal_sla_ledger (principal_id, stage_number, role_type) VALUES
('SVC-INGRESS-HMAC', 1, 'MAKER'),
('CHK-INGRESS-LEAD', 1, 'INTERNAL_CHECKER'),
('ATT-INGRESS-OOB', 1, 'EXTERNAL_ATTESTOR'),
('SVC-COMP-ENTITY', 2, 'MAKER'),
('CHK-COMP-LEAD', 2, 'INTERNAL_CHECKER'),
('ATT-COMP-OOB', 2, 'EXTERNAL_ATTESTOR'),
('SVC-CORE-DRIFT', 3, 'MAKER'),
('CHK-CORE-DSU-LEAD', 3, 'INTERNAL_CHECKER'),
('ATT-CORE-OOB', 3, 'EXTERNAL_ATTESTOR'),
('SVC-ML-SUPERVISED', 4, 'MAKER'),
('CHK-ML-CALIBRATION', 4, 'INTERNAL_CHECKER'),
('ATT-ML-OOB', 4, 'EXTERNAL_ATTESTOR'),
('SVC-LEDGER-LOCK', 5, 'MAKER'),
('CHK-LEDGER-RECON', 5, 'INTERNAL_CHECKER'),
('ATT-LEDGER-OOB', 5, 'EXTERNAL_ATTESTOR'),
('SVC-GOV-IAM-GUARD', 6, 'MAKER'),
('CHK-GOV-PRINCIPAL', 6, 'INTERNAL_CHECKER'),
('ATT-GOV-OOB', 6, 'EXTERNAL_ATTESTOR')
ON DUPLICATE KEY UPDATE stage_number = VALUES(stage_number);

-- Mandatory Remediation Tickets When Post-Settlement Faults Occur
CREATE TABLE IF NOT EXISTS incident_remediation (
    ticket_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL,
    principal_id VARCHAR(32) NOT NULL,
    fault_reason VARCHAR(255) NOT NULL,
    ticket_status ENUM('OPEN_LOCKED', 'RECTIFIED_VERIFIED') NOT NULL DEFAULT 'OPEN_LOCKED',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;
