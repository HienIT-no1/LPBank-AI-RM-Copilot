"""
Semantic Intent Router for LPBank RM Copilot.
Uses TF-IDF and Cosine Similarity vector matching on domain anchor patterns.
Provides lightweight, zero-latency, deterministic intent classification.
"""
from enum import Enum
from typing import Tuple, Dict, List
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


class UserIntent(str, Enum):
    USAGE_AND_SPENDING = "USAGE_AND_SPENDING"      # Khách hàng chủ yếu dùng gì, tiêu tiền vào đâu, kênh thanh toán
    RECOMMENDATION_NBO = "RECOMMENDATION_NBO"      # Đề xuất sản phẩm NBO, nên bán gì, kịch bản
    REASONING = "REASONING"                        # Vì sao, tại sao, căn cứ số liệu đề xuất
    CHURN_RISK = "CHURN_RISK"                      # Nguy cơ rời bỏ, cảnh báo rụt giảm chi tiêu
    CUSTOMER_PROFILE = "CUSTOMER_PROFILE"          # Thông tin KYC, nghề nghiệp, sản phẩm đang có
    GENERAL_GREETING = "GENERAL_GREETING"          # Chào hỏi, hướng dẫn chung


# Curated banking intent anchor corpus
INTENT_ANCHORS: Dict[UserIntent, List[str]] = {
    UserIntent.USAGE_AND_SPENDING: [
        "chủ yếu sử dụng cái gì",
        "sử dụng cái gì là chủ yếu",
        "khách hàng dùng gì nhiều nhất",
        "tiêu tiền vào đâu",
        "tiêu tiền vào những việc gì",
        "thói quen chi tiêu ra sao",
        "kênh thanh toán chủ yếu là gì",
        "quét mã qr hay rút tiền atm",
        "hay mua sắm ở đâu",
        "thường dùng cái gì",
        "dùng các dịch vụ gì của ngân hàng",
        "danh mục chi tiêu chính",
        "đang sử dụng kênh nào",
        "tập trung chi tiêu vào đâu",
        "chi tiêu 180 ngày qua",
        "xu hướng tiêu dùng",
        "sử dụng dịch vụ gì",
        "thói quen thanh toán",
        "hay chi tiêu cái gì",
        "khách hàng này chủ yếu sử dụng gì",
        "tóm tắt chi tiêu 180d",
        "dùng tiền làm gì"
    ],
    UserIntent.RECOMMENDATION_NBO: [
        "gợi ý sản phẩm nbo",
        "đề xuất nbo là gì",
        "tư vấn mở thẻ tín dụng hay gói vay",
        "nên bán gì cho khách hàng này",
        "sản phẩm tiếp theo phù hợp",
        "chiến dịch ưu đãi nên áp dụng",
        "khuyến nghị sản phẩm",
        "đề xuất sản phẩm",
        "nbo cho khách hàng",
        "nên tiếp cận sản phẩm nào",
        "gợi ý cross sell upsell"
    ],
    UserIntent.REASONING: [
        "vì sao nên đề xuất sản phẩm này",
        "tại sao lại chọn thẻ cashback",
        "căn cứ số liệu nào",
        "lý do gợi ý mở thẻ",
        "tại sao khách hàng này phù hợp",
        "giải thích lý do",
        "dựa vào đâu để tư vấn",
        "vì sao nên mở thẻ",
        "vì sao lại tư vấn mở thẻ tín dụng",
        "tại sao khách hàng này phù hợp để mở thẻ",
        "lý do đề xuất",
        "tại sao nên mua"
    ],
    UserIntent.CHURN_RISK: [
        "nguy cơ rời bỏ khách hàng",
        "tín hiệu churn risk",
        "có tín hiệu churn không",
        "chi tiêu có giảm sút không",
        "cảnh báo rủi ro mất khách",
        "khách hàng có nguy cơ rời mạng không",
        "rủi ro churn",
        "khách hàng có nguy cơ rời bỏ không",
        "tín hiệu cảnh báo"
    ],
    UserIntent.CUSTOMER_PROFILE: [
        "thông tin khách hàng",
        "hồ sơ cif",
        "nghề nghiệp và thu nhập",
        "đang có mấy thẻ mấy tài khoản",
        "sản phẩm đang nắm giữ",
        "khách hàng này ở đâu làm gì",
        "thông tin kyc",
        "phân khúc khách hàng",
        "đang dùng những tài khoản nào",
        "họ tên ngày sinh chi nhánh"
    ],
    UserIntent.GENERAL_GREETING: [
        "xin chào",
        "chào bạn",
        "hello",
        "bạn là ai",
        "bạn có thể giúp gì cho tôi",
        "hướng dẫn sử dụng trợ lý",
        "trợ giúp",
        "tổng quan về bạn",
        "bắt đầu"
    ]
}


class IntentRouter:
    """Lightweight vector-based semantic intent classifier for RM queries."""

    def __init__(self):
        self._corpus: List[str] = []
        self._labels: List[UserIntent] = []

        for intent, anchors in INTENT_ANCHORS.items():
            for text in anchors:
                self._corpus.append(text.lower().strip())
                self._labels.append(intent)

        # Train TF-IDF vectorizer on unigram and bigram banking keywords
        self._vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
        self._anchor_matrix = self._vectorizer.fit_transform(self._corpus)

    def classify_intent(self, query: str, threshold: float = 0.15) -> Tuple[UserIntent, float]:
        """
        Classifies incoming query string into a UserIntent and returns (intent, confidence_score).
        Falls back to GENERAL_GREETING if confidence is below threshold.
        """
        clean_query = (query or "").lower().strip()
        if not clean_query:
            return UserIntent.GENERAL_GREETING, 0.0

        # Vectorize incoming query
        query_vec = self._vectorizer.transform([clean_query])
        similarities = cosine_similarity(query_vec, self._anchor_matrix)[0]

        best_idx = int(np.argmax(similarities))
        best_score = float(similarities[best_idx])

        if best_score < threshold:
            return UserIntent.GENERAL_GREETING, best_score

        return self._labels[best_idx], best_score


# Singleton Router instance
intent_router = IntentRouter()

