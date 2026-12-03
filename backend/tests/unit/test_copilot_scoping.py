"""
Unit tests verifying Copilot keeps context and fallback replies strictly scoped to user intent.
"""
from backend.app.infrastructure.llm.gemini_client import GeminiClient


def test_scope_context_strips_offers_for_usage_and_profile():
    full_ctx = {
        "customer": {"customer_id": "C1", "customer_name": "Test User", "held_products": ["CASA_STD"]},
        "spending_analysis": {"total_spend_180d": 1000000, "categories": [], "top_merchants": []},
        "insights": {"lifestyle_tags": ["Digital"], "signals": [{"signal_code": "S1"}], "churn_risk_level": "LOW"},
        "offers": [{"product_name": "Thẻ tín dụng Cashback", "score": 90}],
        "detected_intent": "USAGE_AND_SPENDING",
    }

    scoped_usage = GeminiClient._scope_context_for_intent(full_ctx)
    assert "offers" not in scoped_usage
    assert "insights" not in scoped_usage
    assert "spending_analysis" in scoped_usage

    full_ctx["detected_intent"] = "CUSTOMER_PROFILE"
    scoped_profile = GeminiClient._scope_context_for_intent(full_ctx)
    assert "offers" not in scoped_profile
    assert "spending_analysis" not in scoped_profile

    full_ctx["detected_intent"] = "RECOMMENDATION_NBO"
    scoped_nbo = GeminiClient._scope_context_for_intent(full_ctx)
    assert "offers" in scoped_nbo


def test_fallback_usage_reply_does_not_pitch_nbo():
    client = GeminiClient(api_key="")
    ctx = {
        "customer": {
            "customer_id": "CIF001",
            "customer_name": "Dương Bảo Thảo",
            "held_products": ["CASA_STD (ACTIVE)"],
            "accounts_count": 1,
            "cards_count": 0,
            "loans_count": 0,
            "app_login_count_mtd": 30,
            "online_transfer_count_mtd": 10,
            "bill_payment_count_mtd": 4,
        },
        "spending_analysis": {
            "total_spend_180d": 50000000,
            "avg_txn_amount": 2500000,
            "txn_count_180d": 20,
            "qr_payment_ratio": 0.25,
            "categories": [{"category": "FNB", "total_amount": 20000000, "transaction_count": 8, "percentage": 40.0}],
            "top_merchants": [{"merchant_name": "Shopee"}],
        },
        "insights": {"lifestyle_tags": ["Digital"], "signals": []},
        "offers": [{"product_name": "Thẻ tín dụng LPBank Cashback", "score": 90}],
        "detected_intent": "USAGE_AND_SPENDING",
    }
    reply = client._generate_fallback_response(
        messages=[{"role": "user", "content": "Dương Bảo Thảo chủ yếu sử dụng cái gì?"}],
        context_data=ctx,
    )
    assert "Next Best Offer" not in reply
    assert "Cơ hội hành động" not in reply
    assert "CASA_STD" in reply
    assert "FNB" in reply
