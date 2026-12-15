import os
import json
from confluent_kafka import Consumer, Producer
from cpp_mysql_engine import evaluate_transaction_acid

BOOTSTRAP = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")

def run_stream_worker():
    consumer = Consumer({
        "bootstrap.servers": BOOTSTRAP,
        "group.id": "sentinel-risk-engine-group",
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False
    })
    producer = Producer({"bootstrap.servers": BOOTSTRAP, "acks": "all"})
    consumer.subscribe(["payment.initiated"])

    print(f"[KAFKA WORKER] Listening on partitioned topic 'payment.initiated' ({BOOTSTRAP})...")
    while True:
        msg = consumer.poll(timeout=0.5)
        if msg is None or msg.error():
            continue

        event = json.loads(msg.value().decode("utf-8"))
        verdict = evaluate_transaction_acid(
            event_id=event["event_id"],
            merchant_id=event["merchant_id"],
            amount_inr=float(event["amount_inr"])
        )

        producer.produce(
            topic="risk.verdicts",
            key=event["merchant_id"].encode("utf-8"),
            value=json.dumps({"event_id": event["event_id"], "verdict": verdict}).encode("utf-8")
        )
        producer.flush()
        consumer.commit(asynchronous=False)

if __name__ == "__main__":
    run_stream_worker()
