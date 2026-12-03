"""
Semantic Intent Router for LPBank RM Copilot.
Uses FeatureUnion TF-IDF (accented word n-grams + accent-stripped word/char n-grams)
and Cosine Similarity vector matching on domain anchor patterns.
Provides lightweight, zero-latency, deterministic intent classification.
"""
import unicodedata
from enum import Enum
from typing import Tuple, Dict, List
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.pipeline import FeatureUnion


class UserIntent(str, Enum):
    USAGE_AND_SPENDING = "USAGE_AND_SPENDING"      # Khách hàng chủ yếu dùng gì, tiêu tiền vào đâu, kênh thanh toán
    RECOMMENDATION_NBO = "RECOMMENDATION_NBO"      # Đề xuất sản phẩm NBO, nên bán gì
    REASONING = "REASONING"                        # Vì sao, tại sao, căn cứ số liệu đề xuất
    CHURN_RISK = "CHURN_RISK"                      # Nguy cơ rời bỏ, cảnh báo sụt giảm chi tiêu
    CUSTOMER_PROFILE = "CUSTOMER_PROFILE"          # Thông tin KYC, nghề nghiệp, sản phẩm/số dư đang có
    OUTREACH_SCRIPT = "OUTREACH_SCRIPT"            # Soạn tin nhắn Zalo, Email, kịch bản gọi điện tư vấn
    OBJECTION_HANDLING = "OBJECTION_HANDLING"      # Xử lý từ chối (khách chê phí cao, ngại nợ, chưa có nhu cầu)
    PORTFOLIO_QUERY = "PORTFOLIO_QUERY"            # Hỏi thống kê toàn danh mục, top khách hàng, so sánh phân khúc
    GENERAL_GREETING = "GENERAL_GREETING"          # Chào hỏi, hướng dẫn chung


def _normalize_no_accents(text: str) -> str:
    """Strip Vietnamese diacritics for typo/unaccented query robustness."""
    text = (text or "").lower().strip()
    text = text.replace("đ", "d")
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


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
        "dùng tiền làm gì",
        "xài gì nhiều nhất"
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
        "gợi ý cross sell upsell",
        "nên chào bán gói nào"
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
        "tại sao nên mua",
        "căn cứ số liệu nào để đề xuất"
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
        "tín hiệu cảnh báo",
        "có bị giảm chi tiêu không"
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
        "họ tên ngày sinh chi nhánh",
        "số dư bình quân và thu nhập lương"
    ],
    UserIntent.OUTREACH_SCRIPT: [
        "soạn tin nhắn zalo gửi khách hàng",
        "viết email tư vấn sản phẩm",
        "kịch bản gọi điện thoại telesale",
        "nói gì khi gọi cho khách",
        "mẫu tin nhắn chào bán thẻ",
        "soạn nội dung chăm sóc khách hàng",
        "gợi ý lời thoại tiếp cận",
        "viết tin nhắn mời mở thẻ"
    ],
    UserIntent.OBJECTION_HANDLING: [
        "khách chê phí thường niên cao thì sao",
        "khách hàng từ chối không có nhu cầu",
        "xử lý từ chối như thế nào",
        "khách sợ mở thẻ tín dụng bị nợ",
        "khách bảo đã có thẻ ngân hàng khác rồi",
        "làm sao thuyết phục khi khách do dự",
        "cách phản hồi khi khách ngại phí"
    ],
    UserIntent.PORTFOLIO_QUERY: [
        "trong danh mục ai chi tiêu nhiều nhất",
        "khách hàng nào chi tiêu cao nhất",
        "so sánh khách hàng này với toàn danh mục",
        "tổng quan danh mục khách hàng",
        "liệt kê top khách hàng tiêu dùng lớn",
        "nhóm khách hàng affluent có bao nhiêu người",
        "so sánh mức chi tiêu trung bình danh mục"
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
        self._corpus_raw: List[str] = []
        self._corpus_norm: List[str] = []
        self._labels: List[UserIntent] = []

        for intent, anchors in INTENT_ANCHORS.items():
            for text in anchors:
                clean = text.lower().strip()
                self._corpus_raw.append(clean)
                self._corpus_norm.append(_normalize_no_accents(clean))
                self._labels.append(intent)

        # Dual pipeline: exact accented n-grams + unaccented word/char n-grams
        self._vectorizer_raw = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
        self._matrix_raw = self._vectorizer_raw.fit_transform(self._corpus_raw)

        self._vectorizer_norm = FeatureUnion([
            ("word", TfidfVectorizer(ngram_range=(1, 2), min_df=1)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 4), min_df=1)),
        ])
        self._matrix_norm = self._vectorizer_norm.fit_transform(self._corpus_norm)

    def classify_intent(self, query: str, threshold: float = 0.18) -> Tuple[UserIntent, float]:
        """
        Classifies incoming query string into a UserIntent and returns (intent, confidence_score).
        Falls back to GENERAL_GREETING if confidence is below threshold.
        """
        clean_query = (query or "").lower().strip()
        if not clean_query:
            return UserIntent.GENERAL_GREETING, 0.0

        norm_query = _normalize_no_accents(clean_query)

        sim_raw = cosine_similarity(
            self._vectorizer_raw.transform([clean_query]), self._matrix_raw
        )[0]
        sim_norm = cosine_similarity(
            self._vectorizer_norm.transform([norm_query]), self._matrix_norm
        )[0]

        # Weighted blend preserves crisp scores for standard queries and tolerates missing accents
        similarities = (0.65 * sim_raw) + (0.35 * sim_norm)

        best_idx = int(np.argmax(similarities))
        best_score = float(similarities[best_idx])

        if best_score < threshold:
            return UserIntent.GENERAL_GREETING, best_score

        return self._labels[best_idx], best_score


# Singleton Router instance
intent_router = IntentRouter()
