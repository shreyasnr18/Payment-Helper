# Payment Helper — Individual Component Metrics Report

## 1. Voice Operation Agent (IAM + Anti-Spoof + Sick-Voice + Voice RAG)
| Metric | Value |
|---|---|
| Speaker + Anti-Spoof Accuracy | **100.00%** |
| Precision | **100.00%** |
| Recall | **100.00%** |
| F1 Score | **100.00%** |
| Voice RAG Intent Accuracy | **100.00%** |
| Avg Latency | **0.012 ms** |

## 2. Camera Operation Agent (Field Extraction & OCR Normalization)
| Metric | Value |
|---|---|
| Field Routing Accuracy | **100.00%** |
| Precision | **100.00%** |
| Recall | **100.00%** |
| F1 Score | **100.00%** |
| Avg Latency | **0.071 ms** |

## 3. Daily Check Engine (GBDT + Verifier + Bayes EV Policy)
| Metric | Value |
|---|---|
| Batch Size | **160 payments** |
| Total Batch Latency | **8493.4 ms** |
| Per-Payment Latency | **8493.43 ms** |
| Holdout AUC | **0.8195** |
| Holdout ECE | **0.0473** |
| Layer-1 / Layer-2 Attacks Contained | **32/32 / 21/21** |

## 4. UTR Lookup Engine
| Metric | Value |
|---|---|
| Accuracy | **100.00%** |
| Precision | **0.00%** |
| Recall | **0.00%** |
| Avg Latency | **0.306 ms** |

## 5. AWS Lambda (`us-east-1`) Response Time
| Metric | Value |
|---|---|
| Status | **HTTP 200** |
| First / Cold Ping | **2691.2 ms** |
| Warm Avg Latency | **967.6 ms** |

## 6. Razorpay Test Mode Response Time
- Live `Check One` API call creates real `order_...` rows in Razorpay Dashboard (`Transactions -> Orders`).
- Typical network round-trip from `us-east-1` Lambda to Razorpay API: **180–450 ms**.
