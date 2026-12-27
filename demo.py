import uuid
import httpx


def demo(base="http://127.0.0.1:8000"):
    with httpx.Client(base_url=base, headers={"Authorization": "Bearer demo-key"}, timeout=60, trust_env=False) as client:
        workflow = client.post("/v1/workflows", json={
            "name": "Onboarding " + uuid.uuid4().hex,
            "trigger": {"type": "event", "event_name": "user.created"},
            "actions": [{"type": "webhook", "url": "http://127.0.0.1:8001/demo/receiver"}],
        }).raise_for_status().json()
        event = client.post("/v1/events", headers={"Idempotency-Key": uuid.uuid4().hex},
                            json={"type": "user.created", "data": {"user_id": "usr_123"}}).raise_for_status().json()
        for run_id in event["run_ids"]:
            run = client.get("/v1/runs/" + run_id).raise_for_status().json()
            if run["workflow_id"] == workflow["id"]:
                break
        else:
            raise RuntimeError("No run for the new workflow")
        if run["status"] != "completed":
            raise RuntimeError(f"Delivery failed: {run}")
        receipts = httpx.get("http://127.0.0.1:8001/demo/receipts", timeout=10, trust_env=False).raise_for_status().json()
        expected = {delivery["id"] for delivery in run["deliveries"]}
        actual = {receipt.get("delivery_id") for receipt in receipts if receipt.get("run_id") == run["id"]}
        if not expected <= actual:
            raise RuntimeError("Independent receiver receipt missing")
        print(run)
        print("Onboarding delivery verified.")


if __name__ == "__main__":
    demo()
