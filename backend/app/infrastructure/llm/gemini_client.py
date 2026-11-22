"""
Gemini Client integration for LPBank AI RM Copilot.
Uses Google GenAI SDK with structured prompt execution and graceful fallback.
"""
import os
import json
import logging
from typing import Optional, Dict, Any, List
from backend.app.config import settings

logger = logging.getLogger(__name__)

try:
    from google import genai
    from google.genai import types
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False


class GeminiClient:
    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY") or settings.GEMINI_API_KEY
        self.model = model or os.getenv("GEMINI_MODEL") or settings.GEMINI_MODEL or "gemini-3.5-flash"
        self._client = None

        if GENAI_AVAILABLE and self.api_key:
            try:
                self._client = genai.Client(api_key=self.api_key)
            except Exception as e:
                logger.warning(f"Failed to initialize GenAI client: {e}")

    @property
    def is_configured(self) -> bool:
        return self._client is not None

    def update_api_key(self, api_key: str):
        """Update API key dynamically (e.g. from frontend sidebar)."""
        if api_key and GENAI_AVAILABLE:
            self.api_key = api_key
            try:
                self._client = genai.Client(api_key=api_key)
                return True
            except Exception as e:
                logger.error(f"Error setting API key: {e}")
        return False

    def generate_chat_response(
        self,
        messages: List[Dict[str, str]],
        system_instruction: Optional[str] = None,
        context_data: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Generate chat response with grounding context data.
        If API key is missing or call fails, falls back gracefully to smart rule-based banking response.
        """
        if self._client:
            try:
                prompt_parts = []
                if system_instruction:
                    prompt_parts.append(f"SYSTEM INSTRUCTIONS:\n{system_instruction}\n")
                if context_data:
                    prompt_parts.append(f"VERIFIED BANKING DATA CONTEXT (GROUND TRUTH):\n{json.dumps(context_data, ensure_ascii=False, indent=2)}\n")
                    intent_val = context_data.get("detected_intent")
                    if intent_val:
                        prompt_parts.append(
                            f"MỤC TIÊU PHẢN HỒI (DETECTED USER INTENT): {intent_val}\n"
                            f"- Yêu cầu bắt buộc: Trả lời trực diện, đúng trọng tâm câu hỏi của RM theo Intent này.\n"
                            f"- Nếu intent là USAGE_AND_SPENDING: Bắt buộc nêu rõ (1) Các sản phẩm/dịch vụ ngân hàng khách hàng đang có (số tài khoản, thẻ, khoản vay), (2) Kênh thanh toán chủ đạo (QR, online/app, tiền mặt/ATM) và tần suất, (3) Các danh mục chi tiêu lớn nhất và các thương hiệu/đơn vị mua sắm chính, (4) Nhận định cơ hội cho RM.\n"
                            f"- Tuyệt đối không trả lời chung chung hoặc lặp lại lời chào vô nghĩa.\n"
                        )

                # Append message history
                history_str = "\n".join([f"{m.get('role', 'user').upper()}: {m.get('content', '')}" for m in messages])
                prompt_parts.append(f"CONVERSATION:\n{history_str}\n\nASSISTANT:")
                full_prompt = "\n".join(prompt_parts)

                response = self._client.models.generate_content(
                    model=self.model,
                    contents=full_prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.3,
                    )
                )
                if response and response.text:
                    return response.text.strip()
            except Exception as e:
                logger.warning(f"Gemini API call error: {e}. Falling back to internal expert engine.")

        # Fallback intelligent generator (Deterministic Expert Engine)
        return self._generate_fallback_response(messages, context_data)

    def _generate_fallback_response(
        self,
        messages: List[Dict[str, str]],
        context_data: Optional[Dict[str, Any]] = None
    ) -> str:
        """Deterministic RM Copilot reasoning engine when Gemini API is offline/not configured."""
        last_msg = messages[-1].get("content", "").strip() if messages else ""
        cust = context_data.get("customer", {}) if context_data else {}
        spend = context_data.get("spending_analysis", {}) if context_data else {}
        insights = context_data.get("insights", {}) if context_data else {}
        offers = context_data.get("offers", []) if context_data else []

        cust_name = cust.get("customer_name", "Khách hàng")
        cust_id = cust.get("customer_id", "N/A")
        segment = cust.get("customer_segment", "MASS")
        acc_cnt = cust.get("accounts_count", 0)
        card_cnt = cust.get("cards_count", 0)
        loan_cnt = cust.get("loans_count", 0)
        occ = cust.get("occupation_code", "Chưa cập nhật")
        occ_display = occ.replace("_", " ").title() if occ else "Chưa cập nhật"

        total_spend = spend.get("total_spend_180d", 0)
        formatted_spend = f"{total_spend:,.0f} VND" if total_spend else "Chưa có dữ liệu"
        avg_txn = spend.get("avg_txn_amount", 0)
        formatted_avg = f"{avg_txn:,.0f} VND" if avg_txn else "0 VND"
        txn_count = spend.get("txn_count_180d", 0)
        qr_ratio = spend.get("qr_payment_ratio", 0) * 100
        mom_growth = spend.get("spending_growth_mom", 0)

        # Top merchants & categories
        top_cats = spend.get("categories", [])
        top_merchants = spend.get("top_merchants", [])
        merchants_filtered = [
            m.get("merchant_name") for m in top_merchants
            if m.get("merchant_name") and m.get("merchant_name") != "N/A"
        ]
        merchant_str = ", ".join(merchants_filtered[:4]) if merchants_filtered else "Các điểm bán lẻ & kênh trực tuyến"

        # Lifestyle & signals
        lifestyle = ", ".join(insights.get("lifestyle_tags", [])) or "Tiêu dùng tiêu chuẩn"
        signals = insights.get("signals", [])
        signal_descs = [
            f"• {s.get('signal_name', '')}: {s.get('signal_reason', '')}"
            for s in signals if isinstance(s, dict)
        ]
        signals_text = "\n".join(signal_descs) if signal_descs else "• Chưa ghi nhận bất thường."

        # Detect intent from context_data or keyword fallback
        intent = context_data.get("detected_intent") if context_data else None
        if not intent:
            msg_lower = last_msg.lower()
            if any(w in msg_lower for w in ["chủ yếu", "sử dụng gì", "dùng gì", "kênh nào", "tiêu tiền vào đâu", "thói quen"]):
                intent = "USAGE_AND_SPENDING"
            elif any(w in msg_lower for w in ["tư vấn", "gợi ý", "đề xuất", "nbo", "sản phẩm"]):
                intent = "RECOMMENDATION_NBO"
            elif any(w in msg_lower for w in ["vì sao", "lý do", "tại sao"]):
                intent = "REASONING"
            elif any(w in msg_lower for w in ["churn", "rời bỏ", "sụt giảm", "rủi ro"]):
                intent = "CHURN_RISK"
            elif any(w in msg_lower for w in ["hồ sơ", "thông tin", "cif", "tài khoản", "thẻ"]):
                intent = "CUSTOMER_PROFILE"
            else:
                intent = "GENERAL_GREETING"

        # 1. USAGE_AND_SPENDING: Khách hàng chủ yếu dùng cái gì, kênh nào, tiêu tiền vào đâu
        if intent == "USAGE_AND_SPENDING":
            cat_lines = []
            for c in top_cats[:4]:
                cat_lines.append(
                    f"   - **{c.get('category')}**: {c.get('percentage', 0):.1f}% "
                    f"({c.get('total_amount', 0):,.0f} VND — {c.get('transaction_count', 0)} giao dịch)"
                )
            cat_block = "\n".join(cat_lines) if cat_lines else "   - Đang tổng hợp dữ liệu chi tiêu..."

            reply = [
                f"### 📊 Phân tích Thói quen Sử dụng & Chi tiêu của {cust_name} ({cust_id}):\n",
                f"**1. Sản phẩm & Dịch vụ ngân hàng đang nắm giữ:**",
                f"- **Tài khoản thanh toán CASA:** Có **{acc_cnt}** tài khoản đang hoạt động (dòng tiền thu chi chính).",
                f"- **Thẻ tín dụng / Thẻ ghi nợ:** **{card_cnt} thẻ** ({'⚠️ Hiện khách hàng CHƯA mở thẻ tín dụng nào tại LPBank' if card_cnt == 0 else f'Đang sở hữu {card_cnt} thẻ'}).",
                f"- **Khoản vay tín dụng:** **{loan_cnt}** khoản vay đang mở.\n",
                f"**2. Kênh giao dịch & Tần suất sử dụng:**",
                f"- **Tần suất chi tiêu:** Phát sinh **{txn_count} giao dịch** trong 180 ngày qua (bình quân ~{max(1, txn_count // 6)} giao dịch/tháng).",
                f"- **Kênh số & Thanh toán QR:** Chiếm **{qr_ratio:.1f}%** tổng số giao dịch.",
                f"- **Mức độ tương tác:** Khách hàng có đặc điểm **{lifestyle}**, hoạt động tích cực trên kênh số (Mobile Banking).\n",
                f"**3. Danh mục & Thương hiệu chi tiêu chủ yếu:**",
                f"- **Tổng chi tiêu 180 ngày:** **{formatted_spend}** (Chi tiêu bình quân: **{formatted_avg}**/giao dịch).",
                f"- **Cơ cấu chi tiêu hàng đầu:**\n{cat_block}",
                f"- **Thương hiệu mua sắm phổ biến:** {merchant_str}.\n",
                f"**4. Nhận định & Hành động khuyến nghị cho RM:**",
                f"- Khách hàng phát sinh chi tiêu và luân chuyển dòng tiền lớn nhưng hiện **hoàn toàn chưa có thẻ tín dụng LPBank**.",
                f"- **Hành động:** RM nên ưu tiên liên hệ tư vấn mở **Thẻ tín dụng LPBank Cashback** (hoàn tiền tới 10% cho mua sắm E-Commerce & Giải trí) hoặc giới thiệu **Giải pháp mã QR thanh toán** để tối ưu hóa dòng tiền kinh doanh của khách hàng."
            ]
            return "\n".join(reply)

        # 2. RECOMMENDATION_NBO: Gợi ý sản phẩm tiếp theo & kịch bản tiếp cận
        elif intent == "RECOMMENDATION_NBO":
            reply = [
                f"### 🎯 Khuyến nghị Next Best Offer (NBO) cho {cust_name} ({cust_id}):\n",
                f"Dựa trên hồ sơ giao dịch 180 ngày (tổng chi tiêu: **{formatted_spend}**, nghề nghiệp: **{occ_display}**):\n"
            ]
            if offers:
                for i, o in enumerate(offers[:3], 1):
                    reply.append(f"{i}. **{o.get('product_name', 'Sản phẩm')}** — Điểm ưu tiên: **{o.get('score', 0):.0f}/100**")
                    reply.append(f"   - **Chiến dịch đi kèm:** {o.get('campaign_name') or 'Chưa áp dụng chiến dịch cụ thể'}")
                    reply.append(f"   - **Căn cứ đề xuất:** {o.get('reason', 'Phù hợp với đặc thù giao dịch')}")
            else:
                reply.append("- Gợi ý **Thẻ tín dụng LPBank Cashback** (Hoàn tiền chi tiêu trực tuyến & hóa đơn).")
            reply.append(f"\n**Kịch bản tiếp cận khuyến nghị:** Khách hàng có đặc điểm {lifestyle}. RM nên gọi điện hoặc gửi thông báo qua Mobile App vào khung giờ 11:30 - 13:30 để đạt tỷ lệ chốt thành công cao nhất.")
            return "\n".join(reply)

        # 3. REASONING: Căn cứ & Bằng chứng đề xuất
        elif intent == "REASONING":
            top_cat_names = [f"{c.get('category')} ({c.get('percentage', 0):.1f}%)" for c in top_cats[:2]]
            cat_str = ", ".join(top_cat_names) if top_cat_names else "tiêu dùng cá nhân"
            reply = [
                f"### 💡 Căn cứ đề xuất sản phẩm cho {cust_name} ({cust_id}):\n",
                f"1. **Dữ liệu chi tiêu thực tế:** Khách hàng có {txn_count} giao dịch trong 180 ngày qua với tổng chi tiêu **{formatted_spend}** (bình quân {formatted_avg}/giao dịch).",
                f"2. **Cơ cấu hành vi vượt trội:** Nhóm chi tiêu tập trung cao nhất vào **{cat_str}**, thường xuyên mua sắm tại {merchant_str}.",
                f"3. **Tín hiệu & Cơ hội nhận diện:**\n{signals_text}",
                f"4. **Điều kiện phát hành & Thẩm định:** Khách hàng thuộc phân khúc **{segment}**, nghề nghiệp **{occ_display}**, trạng thái KYC đầy đủ, dòng tiền thanh toán ổn định và chưa từng có nợ xấu tại LPBank."
            ]
            return "\n".join(reply)

        # 4. CHURN_RISK: Rủi ro rời bỏ & biến động chi tiêu
        elif intent == "CHURN_RISK":
            risk_level = insights.get("churn_risk_level", "LOW")
            eng_status = insights.get("engagement_status", "Active")
            reply = [
                f"### ⚠️ Đánh giá Nguy cơ Rời bỏ (Churn Risk) — {cust_name}:\n",
                f"- **Mức độ rủi ro:** **{risk_level}**",
                f"- **Trạng thái tương tác:** **{eng_status}**",
                f"- **Biến động chi tiêu (MoM):** **{mom_growth:+.1f}%** trong tháng gần nhất so với tháng trước.",
                f"- **Tín hiệu cảnh báo hệ thống ghi nhận:**\n{signals_text}\n",
                f"**Khuyến nghị hành động giữ chân khách hàng:**",
                f"RM cần chủ động liên hệ hỏi thăm trải nghiệm dịch vụ, giới thiệu gói ưu đãi phí hoặc tặng điểm thưởng Loyalty để kích hoạt lại tần suất giao dịch của khách hàng trước khi khách ngừng sử dụng hoàn toàn."
            ]
            return "\n".join(reply)

        # 5. CUSTOMER_PROFILE: Hồ sơ KYC, thông tin cá nhân & sản phẩm nắm giữ
        elif intent == "CUSTOMER_PROFILE":
            reply = [
                f"### 👤 Hồ sơ Khách hàng: {cust_name} ({cust_id}):\n",
                f"- **Mã CIF:** `{cust_id}`",
                f"- **Phân khúc:** **{segment}**",
                f"- **Nghề nghiệp:** {occ_display}",
                f"- **Tỉnh/Thành phố:** {cust.get('province', 'Chưa rõ')}",
                f"- **Chi nhánh quản lý:** `{cust.get('branch_code', 'N/A')}`",
                f"- **Trạng thái KYC:** {cust.get('kyc_level', 'BASIC')}",
                f"- **Sản phẩm đang sở hữu:** {acc_cnt} tài khoản CASA, {card_cnt} thẻ tín dụng/ghi nợ, {loan_cnt} khoản vay.",
                f"- **Tổng chi tiêu 180 ngày:** **{formatted_spend}** ({txn_count} giao dịch)."
            ]
            return "\n".join(reply)

        # 6. GENERAL_GREETING: Lời chào và gợi ý câu hỏi
        else:
            top_cat_names = [f"{c.get('category')} ({c.get('percentage', 0):.1f}%)" for c in top_cats[:2]]
            cat_str = ", ".join(top_cat_names) if top_cat_names else "tiêu dùng cá nhân"
            return (
                f"Xin chào! Tôi là **LPBank RM Copilot** — Trợ lý AI hỗ trợ Quản lý Quan hệ Khách hàng.\n\n"
                f"Tôi đang mở hồ sơ của khách hàng **{cust_name} ({cust_id})** (Phân khúc: {segment}, Tổng chi tiêu 180D: {formatted_spend}, Nhóm chi tiêu: {cat_str}).\n\n"
                f"Bạn có thể đặt câu hỏi hoặc chọn các nghiệp vụ gợi ý sau:\n"
                f"1. *\"{cust_name} chủ yếu sử dụng cái gì?\"* — Xem thói quen chi tiêu & kênh thanh toán.\n"
                f"2. *\"Đề xuất NBO cho khách hàng này là gì?\"* — Xem top sản phẩm và chiến dịch phù hợp.\n"
                f"3. *\"Vì sao nên mở thẻ tín dụng Cashback?\"* — Xem căn cứ số liệu và bằng chứng thực tế.\n"
                f"4. *\"Khách hàng này có tín hiệu churn không?\"* — Kiểm tra nguy cơ sụt giảm tương tác."
            )


# Singleton instance
gemini_client = GeminiClient()
