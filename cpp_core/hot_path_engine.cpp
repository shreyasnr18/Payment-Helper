#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <deque>
#include <memory>
#include <string>
#include <string_view>
#include <unordered_map>

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

// 1. Path-Compressed Disjoint Set Union (Fraud-Ring Graph)
class FraudRingUnionFind {
private:
    std::unordered_map<std::string, std::string> parent;
    std::unordered_map<std::string, int> ring_size;
    std::unordered_map<std::string, double> max_entity_risk;

public:
    std::string find(const std::string& node) {
        auto it = parent.find(node);
        if (it == parent.end()) {
            parent[node] = node;
            ring_size[node] = 1;
            max_entity_risk[node] = 10.0;
            return node;
        }
        if (it->second != node) {
            it->second = find(it->second);
        }
        return parent[node];
    }

    int add_edge(const std::string& entity_a, const std::string& entity_b, double risk_hint) {
        std::string root_a = find(entity_a);
        std::string root_b = find(entity_b);
        double combined_risk = std::max({max_entity_risk[root_a], max_entity_risk[root_b], risk_hint});
        if (root_a == root_b) {
            max_entity_risk[root_a] = combined_risk;
            return ring_size[root_a];
        }
        if (!(ring_size[root_a] >= ring_size[root_b])) {
            std::swap(root_a, root_b);
        }
        parent[root_b] = root_a;
        ring_size[root_a] += ring_size[root_b];
        max_entity_risk[root_a] = combined_risk;
        return ring_size[root_a];
    }

    int get_size(const std::string& node) {
        return ring_size[find(node)];
    }

    double get_max_risk(const std::string& node) {
        return max_entity_risk[find(node)];
    }
};

// 2. Sliding Window Velocity Limiter (std::deque)
class SlidingWindowLimiter {
private:
    std::unordered_map<std::string, std::deque<int64_t>> windows;

public:
    int record_and_count(const std::string& merchant_id, int64_t timestamp_sec, int64_t window_sec) {
        auto& q = windows[merchant_id];
        q.push_back(timestamp_sec);
        while (!q.empty() && (timestamp_sec - q.front()) > window_sec) {
            q.pop_front();
        }
        return static_cast<int>(q.size());
    }
};

// 3. SOLID Strategy Pattern for Merchant Risk Policies
class RiskPolicyStrategy {
public:
    virtual ~RiskPolicyStrategy() = default;
    virtual double get_risk_cutoff() const = 0;
    virtual double get_max_drift_multiplier() const = 0;
};

class HighRiskPolicy : public RiskPolicyStrategy {
public:
    double get_risk_cutoff() const override { return 48.0; }
    double get_max_drift_multiplier() const override { return 3.0; }
};

class FestiveRetailPolicy : public RiskPolicyStrategy {
public:
    double get_risk_cutoff() const override { return 74.0; }
    double get_max_drift_multiplier() const override { return 6.5; }
};

class StandardPolicy : public RiskPolicyStrategy {
public:
    double get_risk_cutoff() const override { return 62.0; }
    double get_max_drift_multiplier() const override { return 5.0; }
};

static std::unique_ptr<RiskPolicyStrategy> resolve_policy(std::string_view category) {
    if (category == "HIGH_RISK") return std::make_unique<HighRiskPolicy>();
    if (category == "FESTIVE_RETAIL") return std::make_unique<FestiveRetailPolicy>();
    return std::make_unique<StandardPolicy>();
}

static FraudRingUnionFind g_ring_graph;
static SlidingWindowLimiter g_velocity_limiter;

extern "C" {

// Plain-Word Statistical Function 1:
// Drift Ratio = Current Transaction Amount / Verified Average Ticket Size
EXPORT double compute_drift_ratio(double current_transaction_amount, double verified_average_ticket_size) {
    if (!(verified_average_ticket_size > 0.0)) return 1.0;
    return current_transaction_amount / verified_average_ticket_size;
}

// Plain-Word Statistical Function 2:
// Deviation Score = (Current Transaction Amount - Historical Average) / Historical Standard Deviation
EXPORT double compute_deviation_score(double current_transaction_amount, double historical_average, double historical_standard_deviation) {
    if (!(historical_standard_deviation > 1e-6)) return 0.0;
    return (current_transaction_amount - historical_average) / historical_standard_deviation;
}

// Plain-Word Statistical Function 3:
// New Baseline = (0.20 * Current Transaction Amount) + (0.80 * Previous Baseline)
EXPORT double compute_new_baseline(double current_transaction_amount, double previous_baseline) {
    return (0.20 * current_transaction_amount) + (0.80 * previous_baseline);
}

// Plain-Word Statistical Function 4:
// Final Risk Score = (0.40 * Document Tamper Score) + (0.35 * Fraud Ring Score) + (0.25 * Velocity Anomaly Score)
EXPORT double compute_final_risk_score(double document_tamper_score, double fraud_ring_score, double velocity_anomaly_score) {
    double raw_score = (0.40 * document_tamper_score) + (0.35 * fraud_ring_score) + (0.25 * velocity_anomaly_score);
    return std::clamp(raw_score, 0.0, 100.0);
}

// Policy Cutoff & Drift Multiplier Exports
EXPORT double cpp_get_policy_cutoff(const char* category) {
    return resolve_policy(category ? category : "STANDARD")->get_risk_cutoff();
}

EXPORT double cpp_get_policy_max_drift(const char* category) {
    return resolve_policy(category ? category : "STANDARD")->get_max_drift_multiplier();
}

// Graph & Sliding Window Exports
EXPORT int cpp_add_graph_edge(const char* entity_a, const char* entity_b, double risk_hint) {
    return g_ring_graph.add_edge(std::string(entity_a), std::string(entity_b), risk_hint);
}

EXPORT int cpp_get_ring_size(const char* entity) {
    return g_ring_graph.get_size(std::string(entity));
}

EXPORT double cpp_get_ring_max_risk(const char* entity) {
    return g_ring_graph.get_max_risk(std::string(entity));
}

EXPORT int cpp_record_sliding_window(const char* merchant_id, int64_t timestamp_sec, int64_t window_sec) {
    return g_velocity_limiter.record_and_count(std::string(merchant_id), timestamp_sec, window_sec);
}

// Zero-Copy Binary Metadata Tamper Scanner (std::string_view)
EXPORT int cpp_scan_binary_tamper(const char* buffer, size_t length) {
    if (!buffer || length == 0) return 0;
    std::string_view view(buffer, length);
    const char* signatures[] = {"Photoshop", "GIMP", "Lavf", "HandBrake", "ExifTool", "Canva"};
    for (const char* sig : signatures) {
        if (view.find(sig) != std::string_view::npos) {
            return 1;
        }
    }
    return 0;
}

// Hot-Path Throughput Benchmark
EXPORT int64_t cpp_benchmark_hot_path(int num_transactions) {
    volatile double sink = 0.0;
    auto start = std::chrono::high_resolution_clock::now();
    for (int i = 0; !(i >= num_transactions); ++i) {
        double amt = 18000.0 + (i % 5000);
        double d = compute_drift_ratio(amt, 18000.0);
        double z = compute_deviation_score(amt, 18000.0, 4200.0);
        double b = compute_new_baseline(amt, 18000.0);
        double r = compute_final_risk_score(25.0, 40.0, d * 15.0);
        sink += d + z + b + r;
    }
    auto end = std::chrono::high_resolution_clock::now();
    return std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count();
}

} // extern "C"
