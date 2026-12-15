USE risk_engine_db;

-- 1. Nodal Escrow vs. Shadow Quarantine Summary per Merchant
SELECT
    k.merchant_id,
    k.business_name,
    k.category_policy,
    e.available_nodal_balance_inr,
    e.quarantined_escrow_balance_inr,
    e.ewma_current_baseline_inr
FROM svc_user_kyc k
JOIN svc_account_escrow e ON k.merchant_id = e.merchant_id;

-- 2. Inspect Quarantined Transactions, Saga Reversals & SHA-256 Audit Hashes
SELECT
    t.event_id,
    t.merchant_id,
    t.gross_inr_amount,
    t.net_merchant_settlement_inr,
    t.settlement_state,
    t.external_http_code,
    a.drift_ratio,
    a.fraud_ring_contagion_score,
    a.final_risk_score,
    LEFT(a.current_audit_hash, 16) AS audit_hash_prefix
FROM svc_txn_ledger t
JOIN svc_fraud_audit a ON t.event_id = a.event_id
ORDER BY t.txn_id DESC
LIMIT 25;

-- 3. Verify 6-Stage Sequential Maker -> Internal Checker -> External Attestor Sign-Off Chain
SELECT
    event_id,
    stage_number,
    stage_name,
    maker_principal,
    internal_checker_principal,
    external_attestor_principal,
    attestor_verdict,
    LEFT(chained_sha256_hash, 16) AS seal_prefix
FROM stage_signoff_chain
ORDER BY signoff_id DESC
LIMIT 30;

-- 4. Scoped Service Principal SLA & Joint Accountability Remediation Locks
SELECT
    principal_id,
    stage_number,
    role_type,
    external_attestor_rejections,
    post_settlement_faults,
    net_sla_score,
    accountability_status
FROM principal_sla_ledger
ORDER BY stage_number, role_type;
