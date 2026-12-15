#include <vector>
#include <string>
#include <string_view>
#include <unordered_map>
#include <deque>
#include <memory>
#include <mutex>
#include <cstdint>
#include <cmath>
#include <chrono>
#include <algorithm>

class FraudRingUnionFind {
private:
    std::unordered_map<std::string, std::string> parent;
    std::unordered_map<std::string, int> ring_size;
    std::unordered_map<std::string, double> node_max_risk;
    std::mutex mtx;

    std::string find_unlocked(const std::string& node) {
        if (parent.find(node) == parent.end()) {
            parent[node] = node;
            ring_size[node] = 1;
            node_max_risk[node] = 0.0;
        }
        if (parent[node] != node) {
            parent[node] = find_unlocked(parent[node]);
        }
        return parent[node];
    }

public:
    int unite(const std::string& a, const std::string& b, double risk_hint = 0.0) {
        std::lock_guard<std::mutex> lock(mtx);
        std::string root_a = find_unlocked(a);
        std::string root_b = find_unlocked(b);
        double combined_risk = std::max({node_max_risk[root_a], node_max_risk[root_b], risk_hint});
        if (root_a != root_b) {
            if (ring_size[root_a] < ring_size[root_b]) std::swap(root_a, root_b);
            parent[root_b] = root_a;
            ring_size[root_a] += ring_size[root_b];
        }
        node_max_risk[root_a] = combined_risk;
        return ring_size[root_a];
    }

    int get_ring_size(const std::string& node) {
        std::lock_guard<std::mutex> lock(mtx);
        if (parent.find(node) == parent.end()) return 1;
        return ring_size[find_unlocked(node)];
    }

    double get_ring_max_risk(const std::string& node) {
        std::lock_guard<std::mutex> lock(mtx);
        if (parent.find(node) == parent.end()) return 0.0;
        return node_max_risk[find_unlocked(node)];
    }
};

class SlidingWindowLimiter {
private:
    int max_events;
    int64_t window_sec;
    std::unordered_map<std::string, std::deque<int64_t>> timestamps;
    std::mutex mtx;
public:
    SlidingWindowLimiter(int max_ev, int64_t win_sec) : max_events(max_ev), window_sec(win_sec) {}
    bool allow(const std::string& key, int64_t now_ts) {
        std::lock_guard<std::mutex> lock(mtx);
        auto& q = timestamps[key];
        while (!q.empty() && q.front() <= now_ts - window_sec) q.pop_front();
        if (static_cast<int>(q.size()) >= max_events) return false;
        q.push_back(now_ts);
        return true;
    }
};

class RiskPolicyStrategy {
public:
    virtual ~RiskPolicyStrategy() = default;
    virtual double max_drift_multiplier() const = 0;
    virtual double odd_hour_cap_inr() const = 0;
};

class HighRiskPolicy : public RiskPolicyStrategy {
public:
    double max_drift_multiplier() const override { return 3.0; }
    double odd_hour_cap_inr() const override { return 10000.0; }
};

class FestiveRetailPolicy : public RiskPolicyStrategy {
public:
    double max_drift_multiplier() const override { return 6.5; }
    double odd_hour_cap_inr() const override { return 50000.0; }
};

class StandardPolicy : public RiskPolicyStrategy {
public:
    double max_drift_multiplier() const override { return 5.0; }
    double odd_hour_cap_inr() const override { return 25000.0; }
};

static std::unique_ptr<RiskPolicyStrategy> resolve_policy(std::string_view category) {
    if (category == "HIGH_RISK") return std::make_unique<HighRiskPolicy>();
    if (category == "FESTIVE_RETAIL") return std::make_unique<FestiveRetailPolicy>();
    return std::make_unique<StandardPolicy>();
}

static FraudRingUnionFind global_uf;
static SlidingWindowLimiter global_limiter(5, 60);

extern "C" {
    #ifdef _WIN32
    #define EXPORT __declspec(dllexport)
    #else
    #define EXPORT __attribute__((visibility("default")))
    #endif

    EXPORT int cpp_union_entities(const char* a, const char* b) {
        return global_uf.unite(a, b, 0.0);
    }
    EXPORT int cdc_ingest_graph_edge(const char* source_entity, const char* target_entity, double risk_hint) {
        return global_uf.unite(source_entity, target_entity, risk_hint);
    }
    EXPORT int cpp_get_ring_size(const char* entity_id) {
        return global_uf.get_ring_size(entity_id);
    }
    EXPORT double cpp_get_ring_max_risk(const char* entity_id) {
        return global_uf.get_ring_max_risk(entity_id);
    }
    EXPORT int cpp_check_velocity(const char* merchant_id, int64_t now_ts) {
        return global_limiter.allow(merchant_id, now_ts) ? 1 : 0;
    }
    EXPORT int cpp_evaluate_policy(const char* category, double amount, double avg_ticket, int ist_hour) {
        auto policy = resolve_policy(category);
        if ((amount / std::max(avg_ticket, 1.0)) > policy->max_drift_multiplier()) return 1;
        if (ist_hour >= 1 && ist_hour <= 4 && amount >= policy->odd_hour_cap_inr()) return 2;
        return 0;
    }
    EXPORT int cpp_scan_binary(const char* buf, size_t len) {
        std::string_view sv(buf, len);
        for (const auto& sig : {"photoshop", "canva", "gimp", "1 1 1 rg", "3 Tr"}) {
            if (sv.find(sig) != std::string_view::npos) return 1;
        }
        return 0;
    }

    // 1. Drift Ratio
    EXPORT double compute_drift_ratio(double current_transaction_amount, double verified_average_ticket_size) {
        if (verified_average_ticket_size <= 0.0) return 0.0;
        return current_transaction_amount / verified_average_ticket_size;
    }

    // 2. Deviation Score
    EXPORT double compute_deviation_score(double current_transaction_amount, double historical_average, double historical_standard_deviation) {
        if (historical_standard_deviation <= 1e-9) return 0.0;
        return (current_transaction_amount - historical_average) / historical_standard_deviation;
    }

    // 3. New Baseline
    EXPORT double compute_new_baseline(double current_transaction_amount, double previous_baseline) {
        return (0.20 * current_transaction_amount) + (0.80 * previous_baseline);
    }

    // 4. Updated Variance
    EXPORT double compute_updated_variance(double current_transaction_amount, double previous_baseline, double previous_variance) {
        double difference = current_transaction_amount - previous_baseline;
        return (0.20 * difference * difference) + (0.80 * previous_variance);
    }

    // 5. Velocity Burst Ratio
    EXPORT double compute_velocity_burst_ratio(double transactions_in_current_window, double current_window_minutes, double historical_baseline_transactions_per_minute) {
        if (current_window_minutes <= 0.0 || historical_baseline_transactions_per_minute <= 1e-9) return 0.0;
        return (transactions_in_current_window / current_window_minutes) / historical_baseline_transactions_per_minute;
    }

    // 6. Beneficiary Fan-Out Ratio
    EXPORT double compute_beneficiary_fan_out_ratio(double unique_beneficiary_accounts_in_window, double total_transactions_in_window) {
        if (total_transactions_in_window <= 0.0) return 0.0;
        return unique_beneficiary_accounts_in_window / total_transactions_in_window;
    }

    // 7. Fraud Ring Contagion Score
    EXPORT double compute_fraud_ring_contagion_score(double maximum_linked_account_risk, int connected_ring_size) {
        if (connected_ring_size <= 1) return 0.0;
        return maximum_linked_account_risk * (1.0 - (1.0 / static_cast<double>(connected_ring_size)));
    }

    // 8. Final Risk Score
    EXPORT double compute_final_risk_score(double chargeback_risk_score, double fraud_ring_contagion_score, double velocity_anomaly_score) {
        double raw_score = (0.40 * chargeback_risk_score) + (0.35 * fraud_ring_contagion_score) + (0.25 * velocity_anomaly_score);
        return std::clamp(raw_score, 0.0, 100.0);
    }

    // 9. Expected Fraud Loss
    EXPORT double compute_expected_fraud_loss(double calibrated_fraud_probability, double current_transaction_amount, double chargeback_penalty_fee) {
        return calibrated_fraud_probability * (current_transaction_amount + chargeback_penalty_fee);
    }

    // 10. False Positive Margin Loss
    EXPORT double compute_false_positive_margin_loss(double calibrated_fraud_probability, double current_transaction_amount, double merchant_discount_rate) {
        return (1.0 - calibrated_fraud_probability) * (current_transaction_amount * merchant_discount_rate);
    }

    // 11. Net Rupee Saved
    EXPORT double compute_net_rupee_saved(double total_fraud_volume_quarantined, double false_positive_volume_quarantined, double merchant_discount_rate) {
        return total_fraud_volume_quarantined - (false_positive_volume_quarantined * merchant_discount_rate);
    }

    // 12. Net Merchant Settlement Amount
    EXPORT double compute_net_merchant_settlement_amount(double source_currency_amount, double locked_exchange_rate, double merchant_discount_rate) {
        double converted_inr_amount = source_currency_amount * locked_exchange_rate;
        double platform_fee_amount = converted_inr_amount * merchant_discount_rate;
        double gst_on_fee = 0.18 * platform_fee_amount;
        return converted_inr_amount - platform_fee_amount - gst_on_fee;
    }

    // 13. Cumulative Escrow Exposure Ratio
    EXPORT double compute_cumulative_escrow_exposure_ratio(double total_unsettled_outflows_in_cycle, double current_transaction_amount, double verified_rolling_settlement_cap) {
        if (verified_rolling_settlement_cap <= 0.0) return 999.0;
        return (total_unsettled_outflows_in_cycle + current_transaction_amount) / verified_rolling_settlement_cap;
    }

    // 14. Principal Net SLA Score
    EXPORT double compute_principal_net_sla_score(double base_task_credits, double net_rupee_saved, int external_attestor_rejections, int post_settlement_faults) {
        return base_task_credits + (0.01 * net_rupee_saved) - (50.0 * static_cast<double>(external_attestor_rejections)) - (200.0 * static_cast<double>(post_settlement_faults));
    }

    // 6-Stage Maker -> Internal Checker -> External Out-of-Band Attestor Gate
    EXPORT int cpp_verify_six_stage_switch(int hmac_valid, int idempotency_status, int entity_active, double final_risk_score, double ml_calibrated_probability, double ml_latency_ms, double cumulative_escrow_exposure_ratio, double risk_cutoff_threshold) {
        if (hmac_valid != 1 || idempotency_status != 0) return -2;
        if (entity_active != 1) return 2;
        double implied_ml_score = ml_calibrated_probability * 100.0;
        if (std::abs(implied_ml_score - final_risk_score) > 45.0 && ml_latency_ms <= 2.0) return -1;
        if (ml_latency_ms > 2.0) return 2;
        if (final_risk_score >= risk_cutoff_threshold || cumulative_escrow_exposure_ratio > 1.0) return 2;
        return 1;
    }

    // High-Throughput Benchmark
    EXPORT int64_t cpp_benchmark_hot_path(int iterations) {
        auto start = std::chrono::high_resolution_clock::now();
        volatile double sink = 0.0;
        for (int i = 0; i < iterations; ++i) {
            double amt = 18000.0 + (i % 150000);
            double drift = compute_drift_ratio(amt, 18000.0);
            double dev = compute_deviation_score(amt, 18000.0, 4200.0);
            double base = compute_new_baseline(amt, 18000.0);
            double var = compute_updated_variance(amt, 18000.0, 17640000.0);
            double vel = compute_velocity_burst_ratio(6.0, 2.0, 0.5);
            double fan = compute_beneficiary_fan_out_ratio(4.0, 6.0);
            double ring = compute_fraud_ring_contagion_score(82.0, 4);
            double final_score = compute_final_risk_score(std::min(drift * 8.0, 100.0), ring, std::min(vel * 12.0, 100.0));
            double exp_loss = compute_expected_fraud_loss(0.75, amt, 1500.0);
            double fp_loss = compute_false_positive_margin_loss(0.75, amt, 0.02);
            double net_saved = compute_net_rupee_saved(amt, 0.0, 0.02);
            double net_settle = compute_net_merchant_settlement_amount(amt, 1.0, 0.02);
            double exposure = compute_cumulative_escrow_exposure_ratio(200000.0, amt, 500000.0);
            double sla = compute_principal_net_sla_score(100.0, net_saved, 0, 0);
            int decision = cpp_verify_six_stage_switch(1, 0, 1, final_score, 0.75, 0.85, exposure, 65.0);
            sink += (drift + dev + base + var + vel + fan + ring + final_score + exp_loss + fp_loss + net_saved + net_settle + exposure + sla + decision);
        }
        auto end = std::chrono::high_resolution_clock::now();
        return std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count();
    }
}