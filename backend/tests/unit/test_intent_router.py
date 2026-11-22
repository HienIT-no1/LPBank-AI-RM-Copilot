"""
Unit tests for Copilot Semantic Intent Router.
"""
from backend.app.modules.copilot.intent_router import intent_router, UserIntent


def test_intent_router_spending_and_usage():
    queries = [
        "Vũ Quang Phong chủ yếu sử dụng cái gì",
        "Khách hàng này hay tiêu tiền vào đâu thế?",
        "Kênh thanh toán chủ yếu là gì",
        "Thói quen chi tiêu 180 ngày qua"
    ]
    for q in queries:
        intent, score = intent_router.classify_intent(q)
        assert intent == UserIntent.USAGE_AND_SPENDING
        assert score > 0.4


def test_intent_router_recommendations():
    queries = [
        "Đề xuất NBO cho khách hàng là gì?",
        "Gợi ý sản phẩm tiếp theo",
        "Nên bán gói gì cho khách hàng này?"
    ]
    for q in queries:
        intent, score = intent_router.classify_intent(q)
        assert intent == UserIntent.RECOMMENDATION_NBO
        assert score > 0.4


def test_intent_router_reasoning():
    queries = [
        "Vì sao lại tư vấn mở thẻ tín dụng Cashback cho ông này?",
        "Tại sao khách hàng này phù hợp để mở thẻ?",
        "Căn cứ số liệu nào để đề xuất?"
    ]
    for q in queries:
        intent, score = intent_router.classify_intent(q)
        assert intent == UserIntent.REASONING
        assert score > 0.4


def test_intent_router_churn_risk():
    queries = [
        "Có tín hiệu churn không?",
        "Khách hàng có nguy cơ rời bỏ không?",
        "Chi tiêu có bị giảm sút không?"
    ]
    for q in queries:
        intent, score = intent_router.classify_intent(q)
        assert intent == UserIntent.CHURN_RISK
        assert score > 0.4


def test_intent_router_greeting_fallback():
    intent, score = intent_router.classify_intent("Xin chào bạn")
    assert intent == UserIntent.GENERAL_GREETING

