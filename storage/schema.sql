CREATE DATABASE IF NOT EXISTS risk_engine_db;
USE risk_engine_db;

CREATE TABLE IF NOT EXISTS merchants (
    merchant_id VARCHAR(64) PRIMARY KEY,
    business_name VARCHAR(128) NOT NULL,
    merchant_category ENUM('STANDARD', 'FESTIVE_RETAIL', 'HIGH_RISK') DEFAULT 'STANDARD',
    declared_avg_ticket_inr DECIMAL(12, 2) NOT NULL DEFAULT 1000.00,
    kyc_status ENUM('SETTLEMENT_ACTIVE', 'SETTLEMENT_FROZEN_HOLD') DEFAULT 'SETTLEMENT_FROZEN_HOLD',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS risk_ledger (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL,
    merchant_id VARCHAR(64) NOT NULL,
    amount_inr DECIMAL(12, 2) NOT NULL,
    payload_hash CHAR(64) NOT NULL,
    lock_status ENUM('IN_PROGRESS', 'COMPLETED') NOT NULL DEFAULT 'IN_PROGRESS',
    action VARCHAR(48),
    reason_code VARCHAR(64),
    prev_hash CHAR(64),
    entry_hash CHAR(64),
    response_json JSON,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_event_id (event_id),
    INDEX idx_merchant_time (merchant_id, created_at)
);

CREATE TABLE IF NOT EXISTS entity_edges (
    edge_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    attribute_type ENUM('PAN', 'BANK', 'IP') NOT NULL,
    attribute_hash CHAR(64) NOT NULL,
    merchant_id VARCHAR(64) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_attr_merchant (attribute_hash, merchant_id),
    INDEX idx_attr_hash (attribute_hash)
);
