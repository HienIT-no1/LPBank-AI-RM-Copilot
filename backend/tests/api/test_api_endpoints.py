"""
API Integration tests for FastAPI endpoints.
"""
from fastapi.testclient import TestClient
from backend.app.main import app

client = TestClient(app)


def test_health_endpoint():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "healthy"


def test_list_customers():
    res = client.get("/api/v1/customers?limit=5")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list)
    assert len(data) > 0
    assert "customer_id" in data[0]


def test_portfolio_overview_endpoint():
    res = client.get("/api/v1/analysis/portfolio/overview")
    assert res.status_code == 200
    data = res.json()
    assert "total_customers" in data
    assert "total_spend" in data
    assert "time_trends" in data
    assert "ml_clusters" in data
    assert "cluster_summary" in data
    assert len(data["cluster_summary"]) > 0


def test_spending_analysis_endpoint():
    # Fetch first customer
    cust_res = client.get("/api/v1/customers?limit=1")
    cid = cust_res.json()[0]["customer_id"]

    res = client.get(f"/api/v1/analysis/spending/{cid}")
    assert res.status_code == 200
    data = res.json()
    assert "total_spend_180d" in data
    assert "categories" in data
    assert "monthly_trends" in data


def test_recommendations_endpoint():
    cust_res = client.get("/api/v1/customers?limit=1")
    cid = cust_res.json()[0]["customer_id"]

    res = client.get(f"/api/v1/recommendations/{cid}")
    assert res.status_code == 200
    data = res.json()
    assert "offers" in data
    assert "total_eligible_offers" in data


def test_copilot_chat_endpoint():
    cust_res = client.get("/api/v1/customers?limit=1")
    cid = cust_res.json()[0]["customer_id"]

    payload = {
        "customer_id": cid,
        "message": "Tóm tắt hành vi chi tiêu của khách hàng này",
        "conversation_history": []
    }
    res = client.post("/api/v1/copilot/chat", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert "reply" in data
    assert "engine_used" in data
    assert "detected_intent" in data
    assert len(data["tools_executed"]) > 0


def test_copilot_status_endpoint():
    res = client.get("/api/v1/copilot/status")
    assert res.status_code == 200
    data = res.json()
    assert "llm_configured" in data
    assert "model" in data


def test_consultation_log_endpoints():
    cust_res = client.get("/api/v1/customers?limit=1")
    cid = cust_res.json()[0]["customer_id"]

    payload = {
        "offer_id": "TEST_OFFER_1",
        "product_code": "CC_CASHBACK",
        "product_name": "Thẻ tín dụng Cashback",
        "channel": "ZALO_OA",
        "scheduled_date": "2026-12-05",
        "status": "SCHEDULED",
        "notes": "Automated test consultation log"
    }
    post_res = client.post(f"/api/v1/recommendations/{cid}/consultations", json=payload)
    assert post_res.status_code == 200
    created = post_res.json()
    assert created["customer_id"] == cid
    assert created["product_code"] == "CC_CASHBACK"

    get_res = client.get(f"/api/v1/recommendations/{cid}/consultations")
    assert get_res.status_code == 200
    logs = get_res.json()
    assert any(l["log_id"] == created["log_id"] for l in logs)

    # Cleanup test record so seeded DB remains tidy
    from backend.app.infrastructure.database.session import SessionLocal
    from backend.app.infrastructure.database.models import RmConsultationLog
    db = SessionLocal()
    try:
        db.query(RmConsultationLog).filter(RmConsultationLog.log_id == created["log_id"]).delete()
        db.commit()
    finally:
        db.close()

