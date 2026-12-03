"""
Gemini Client integration for LPBank AI RM Copilot.
Uses Google GenAI SDK with structured prompt execution, strict intent-scoped context,
multi-model resilience, and a deterministic banking fallback engine.
"""
import os
import json
import logging
from typing import Optional, Dict, Any, List, Tuple
from backend.app.config import settings

logger = logging.getLogger(__name__)

try:
    from google import genai
    from google.genai import types
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False

FALLBACK_GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]

INTENT_GUIDANCE: Dict[str, str] = {
    "USAGE_AND_SPENDING": (
        "- Chỉ trả lời đúng câu hỏi về việc khách hàng đang sử dụng gì / tiêu tiền vào đâu, gồm 3 mục ngắn gọn:\n"
        "  1. Sản phẩm & dịch vụ ngân hàng đang sử dụng (liệt kê `held_products`, số TK, thẻ, khoản vay).\n"
        "  2. Kênh giao dịch chính (lượt mở App/tháng, chuyển khoản online, thanh toán hóa đơn, tỷ lệ quét QR).\n"
        "  3. Danh mục & thương hiệu chi tiêu nhiều nhất 180 ngày.\n"
        "- CẤM tuyệt đối: KHÔNG thêm mục đề xuất NBO, cơ hội cross-sell, nhắc nợ quá hạn hay kịch bản bán hàng."
    ),
    "CUSTOMER_PROFILE": (
        "- Chỉ trả lời thông tin hồ sơ khách hàng (CIF, phân khúc, nghề nghiệp, tỉnh/chi nhánh, KYC, sản phẩm đang dùng và số dư BQ 90D).\n"
        "- CẤM: KHÔNG thêm đề xuất NBO, phân tích churn hay kịch bản bán hàng."
    ),
    "CHURN_RISK": (
        "- Chỉ trả lời đánh giá nguy cơ rời bỏ (`churn_risk_level`, `engagement_status`), biến động chi tiêu tháng gần nhất (`spending_growth_mom`) và các tín hiệu cảnh báo liên quan.\n"
        "- Trả lời ngắn gọn, đúng trọng tâm, KHÔNG lan sang chào bán sản phẩm mới."
    ),
    "RECOMMENDATION_NBO": (
        "- Chỉ trình bày các đề xuất NBO (`offers`), điểm ưu tiên, lý do ngắn gọn và lợi ích ước tính (`benefit_explanation`).\n"
        "- Không tự viết tin nhắn Zalo/kịch bản gọi trừ khi RM yêu cầu."
    ),
    "REASONING": (
        "- Chỉ giải thích rõ căn cứ số liệu vì sao khách hàng phù hợp với sản phẩm được đề xuất (dựa trên chi tiêu, số dư, tín hiệu)."
    ),
    "OUTREACH_SCRIPT": (
        "- Chỉ soạn ngay 02 mẫu sẵn sàng dùng (1 tin nhắn Zalo/SMS ngắn gọn + 1 kịch bản gọi 30 giây), không lặp lại báo cáo chi tiêu dài dòng."
    ),
    "OBJECTION_HANDLING": (
        "- Chỉ đưa ra cách xử lý từ chối cụ thể theo câu hỏi (3 bước ngắn gọn kèm số liệu lợi ích thực tế để thuyết phục)."
    ),
    "PORTFOLIO_QUERY": (
        "- Chỉ sử dụng `portfolio_highlights` để trả lời đúng câu hỏi so sánh/thống kê toàn danh mục bằng gạch đầu dòng hoặc bảng ngắn gọn."
    ),
    "GENERAL_GREETING": (
        "- Nếu RM chỉ chào hỏi, hãy chào ngắn gọn và nêu các chủ đề bạn hỗ trợ được.\n"
        "- Nếu RM hỏi một câu cụ thể (ví dụ hỏi về một thương hiệu, số dư, hoặc giao dịch cụ thể), hãy trả lời trực diện ĐÚNG câu hỏi đó bằng số liệu trong Context, không lan sang gợi ý NBO."
    ),
}


class GeminiClient:
    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY") or settings.GEMINI_API_KEY
        self.model = model or os.getenv("GEMINI_MODEL") or settings.GEMINI_MODEL or "gemini-3.5-flash"
        self._client = None

        if GENAI_AVAILABLE and self.api_key:
            try:
                self._client = genai.Client(
                    api_key=self.api_key,
                    http_options=types.HttpOptions(timeout=15000),
                )
            except Exception as e:
                logger.warning(f"Failed to initialize GenAI client: {e}")

    @property
    def is_configured(self) -> bool:
        return self._client is not None

    def update_api_key(self, api_key: str) -> bool:
        """Update API key dynamically (e.g. from request override)."""
        if api_key and GENAI_AVAILABLE:
            self.api_key = api_key
            try:
                self._client = genai.Client(
                    api_key=api_key,
                    http_options=types.HttpOptions(timeout=15000),
                )
                return True
            except Exception as e:
                logger.error(f"Error setting API key: {e}")
        return False

    def _candidate_models(self) -> List[str]:
        candidates = [self.model] + FALLBACK_GEMINI_MODELS
        deduped: List[str] = []
        for m in candidates:
            if m and m not in deduped:
                deduped.append(m)
        return deduped

    @staticmethod
    def _scope_context_for_intent(context_data: Dict[str, Any]) -> Dict[str, Any]:
        """Strip irrelevant sections from LLM context so Gemini stays strictly on-topic."""
        intent = context_data.get("detected_intent")
        cust = context_data.get("customer", {})
        spend = context_data.get("spending_analysis", {})
        insights = context_data.get("insights", {})
        offers = context_data.get("offers", [])
        portfolio = context_data.get("portfolio_highlights")

        if intent == "USAGE_AND_SPENDING":
            return {
                "customer": cust,
                "spending_analysis": spend,
                "lifestyle_tags": insights.get("lifestyle_tags", []),
                "detected_intent": intent,
            }
        if intent == "CUSTOMER_PROFILE":
            return {
                "customer": cust,
                "detected_intent": intent,
            }
        if intent == "CHURN_RISK":
            return {
                "customer": {
                    "customer_id": cust.get("customer_id"),
                    "customer_name": cust.get("customer_name"),
                    "customer_segment": cust.get("customer_segment"),
                    "app_login_count_mtd": cust.get("app_login_count_mtd"),
                },
                "spending_growth_mom": spend.get("spending_growth_mom"),
                "monthly_trends": spend.get("monthly_trends", []),
                "insights": insights,
                "detected_intent": intent,
            }
        if intent == "PORTFOLIO_QUERY":
            return {
                "customer": {
                    "customer_id": cust.get("customer_id"),
                    "customer_name": cust.get("customer_name"),
                    "customer_segment": cust.get("customer_segment"),
                },
                "customer_total_spend_180d": spend.get("total_spend_180d"),
                "portfolio_highlights": portfolio,
                "detected_intent": intent,
            }
        if intent == "GENERAL_GREETING":
            return {
                "customer": cust,
                "spending_analysis": spend,
                "insights": {
                    "lifestyle_tags": insights.get("lifestyle_tags", []),
                    "engagement_status": insights.get("engagement_status"),
                    "churn_risk_level": insights.get("churn_risk_level"),
                },
                "detected_intent": intent,
            }
        # RECOMMENDATION_NBO, REASONING, OUTREACH_SCRIPT, OBJECTION_HANDLING
        scoped = {
            "customer": cust,
            "spending_analysis": spend,
            "insights": insights,
            "offers": offers,
            "detected_intent": intent,
        }
        return scoped

    def generate_chat_response(
        self,
        messages: List[Dict[str, str]],
        system_instruction: Optional[str] = None,
        context_data: Optional[Dict[str, Any]] = None
    ) -> str:
        reply, _ = self.generate_chat_response_with_meta(
            messages=messages,
            system_instruction=system_instruction,
            context_data=context_data,
        )
        return reply

    def generate_chat_response_with_meta(
        self,
        messages: List[Dict[str, str]],
        system_instruction: Optional[str] = None,
        context_data: Optional[Dict[str, Any]] = None
    ) -> Tuple[str, str]:
        """
        Generate chat response with strictly intent-scoped context and return (reply, engine_used).
        Tries configured Gemini model plus Flash fallbacks before using the local expert engine.
        """
        if self._client:
            prompt_parts = []
            if system_instruction:
                prompt_parts.append(f"SYSTEM INSTRUCTIONS:\n{system_instruction}\n")
            if context_data:
                scoped_context = self._scope_context_for_intent(context_data)
                prompt_parts.append(
                    f"VERIFIED BANKING DATA CONTEXT (GROUND TRUTH):\n"
                    f"{json.dumps(scoped_context, ensure_ascii=False, indent=2)}\n"
                )
                intent_val = context_data.get("detected_intent")
                if intent_val:
                    extra_rule = INTENT_GUIDANCE.get(
                        intent_val,
                        "- Trả lời trực diện, ngắn gọn và đúng trọng tâm câu hỏi của RM."
                    )
                    prompt_parts.append(
                        f"MỤC TIÊU PHẢN HỒI BẮT BUỘC (DETECTED USER INTENT): {intent_val}\n"
                        f"{extra_rule}\n"
                        f"- Chỉ trả lời đúng những gì RM hỏi, giữ độ dài vừa phải và không nói sang chủ đề khác.\n"
                    )

            history_str = "\n".join(
                [f"{m.get('role', 'user').upper()}: {m.get('content', '')}" for m in messages[-8:]]
            )
            prompt_parts.append(f"CONVERSATION:\n{history_str}\n\nASSISTANT:")
            full_prompt = "\n".join(prompt_parts)

            for model_name in self._candidate_models():
                try:
                    response = self._client.models.generate_content(
                        model=model_name,
                        contents=full_prompt,
                        config=types.GenerateContentConfig(temperature=0.2),
                    )
                    if response and response.text:
                        return response.text.strip(), f"gemini:{model_name}"
                except Exception as e:
                    logger.warning(f"Gemini model '{model_name}' failed: {e}")

        return self._generate_fallback_response(messages, context_data), "fallback"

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
        portfolio = context_data.get("portfolio_highlights", {}) if context_data else {}

        cust_name = cust.get("customer_name", "Khách hàng")
        cust_id = cust.get("customer_id", "N/A")
        segment = cust.get("customer_segment", "MASS")
        acc_cnt = cust.get("accounts_count", 0)
        card_cnt = cust.get("cards_count", 0)
        loan_cnt = cust.get("loans_count", 0)
        avg_bal = cust.get("avg_balance_90d", 0.0)
        salary_180d = cust.get("salary_income_180d", 0.0)
        app_logins = cust.get("app_login_count_mtd", 0)
        bill_pays = cust.get("bill_payment_count_mtd", 0)
        online_txns = cust.get("online_transfer_count_mtd", 0)
        held_products = ", ".join(cust.get("held_products", [])) or "Chưa ghi nhận mã sản phẩm"

        occ = cust.get("occupation_code", "Chưa cập nhật")
        occ_display = occ.replace("_", " ").title() if occ else "Chưa cập nhật"

        total_spend = spend.get("total_spend_180d", 0)
        formatted_spend = f"{total_spend:,.0f} VND" if total_spend else "Chưa có dữ liệu"
        avg_txn = spend.get("avg_txn_amount", 0)
        formatted_avg = f"{avg_txn:,.0f} VND" if avg_txn else "0 VND"
        txn_count = spend.get("txn_count_180d", 0)
        qr_ratio = spend.get("qr_payment_ratio", 0) * 100
        mom_growth = spend.get("spending_growth_mom", 0)

        top_cats = spend.get("categories", [])
        top_merchants = spend.get("top_merchants", [])
        merchants_filtered = [
            m.get("merchant_name") for m in top_merchants
            if m.get("merchant_name") and m.get("merchant_name") != "N/A"
        ]
        merchant_str = ", ".join(merchants_filtered[:4]) if merchants_filtered else "Các điểm bán lẻ & kênh trực tuyến"

        lifestyle = ", ".join(insights.get("lifestyle_tags", [])) or "Tiêu dùng tiêu chuẩn"
        signals = insights.get("signals", [])
        signal_descs = [
            f"• {s.get('signal_name', '')}: {s.get('signal_reason', '')}"
            for s in signals if isinstance(s, dict)
        ]
        signals_text = "\n".join(signal_descs) if signal_descs else "• Chưa ghi nhận bất thường."

        primary_offer = offers[0] if offers else {}
        primary_prod = primary_offer.get("product_name", "Thẻ tín dụng LPBank Cashback")
        primary_camp = primary_offer.get("campaign_name") or "Ưu đãi khách hàng thân thiết"
        est_benefit = primary_offer.get("estimated_annual_benefit")
        benefit_text = f"**~{est_benefit:,.0f} VND/năm**" if est_benefit else "ưu đãi hoàn tiền hấp dẫn"

        intent = context_data.get("detected_intent") if context_data else None
        if not intent:
            msg_lower = last_msg.lower()
            if any(w in msg_lower for w in ["zalo", "email", "tin nhắn", "kịch bản gọi"]):
                intent = "OUTREACH_SCRIPT"
            elif any(w in msg_lower for w in ["từ chối", "chê phí", "phí cao", "ngại nợ"]):
                intent = "OBJECTION_HANDLING"
            elif any(w in msg_lower for w in ["danh mục", "ai chi tiêu", "top khách"]):
                intent = "PORTFOLIO_QUERY"
            elif any(w in msg_lower for w in ["chủ yếu", "sử dụng gì", "dùng gì", "kênh nào", "tiêu tiền vào đâu", "thói quen"]):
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

        if intent == "USAGE_AND_SPENDING":
            cat_lines = [
                f"   - **{c.get('category')}**: {c.get('percentage', 0):.1f}% "
                f"({c.get('total_amount', 0):,.0f} VND — {c.get('transaction_count', 0)} giao dịch)"
                for c in top_cats[:4]
            ]
            cat_block = "\n".join(cat_lines) if cat_lines else "   - Chưa có dữ liệu chi tiêu."
            return "\n".join([
                f"### 📊 Sản phẩm & Thói quen Sử dụng của {cust_name} ({cust_id}):\n",
                "**1. Sản phẩm ngân hàng đang sử dụng:**",
                f"- `{held_products}` ({acc_cnt} TK thanh toán, {card_cnt} thẻ, {loan_cnt} khoản vay).\n",
                "**2. Kênh giao dịch chính (tháng gần nhất & 180 ngày):**",
                f"- **Mobile App:** **{app_logins} lượt đăng nhập/tháng**, **{online_txns} chuyển khoản online**, **{bill_pays} thanh toán hóa đơn**.",
                f"- **Thanh toán QR:** **{qr_ratio:.1f}%** tổng giao dịch | Tổng tần suất 180D: **{txn_count} giao dịch**.\n",
                "**3. Nhóm & Thương hiệu chi tiêu chủ yếu (180D):**",
                f"- **Tổng chi tiêu:** **{formatted_spend}** (Bình quân **{formatted_avg}**/giao dịch).",
                f"- **Top danh mục:**\n{cat_block}",
                f"- **Thương hiệu chính:** {merchant_str}."
            ])

        elif intent == "RECOMMENDATION_NBO":
            reply = [
                f"### 🎯 Đề xuất Next Best Offer (NBO) cho {cust_name} ({cust_id}):\n",
            ]
            if offers:
                for i, o in enumerate(offers[:3], 1):
                    reply.append(f"{i}. **{o.get('product_name', 'Sản phẩm')}** — Điểm ưu tiên: **{o.get('score', 0):.0f}/100**")
                    reply.append(f"   - **Chiến dịch đi kèm:** {o.get('campaign_name') or 'Ưu đãi mặc định'}")
                    reply.append(f"   - **Căn cứ:** {o.get('reason', 'Phù hợp với đặc thù giao dịch')}")
                    if o.get("benefit_explanation"):
                        reply.append(f"   - **Lợi ích ước tính:** {o['benefit_explanation']}")
            else:
                reply.append("- Hiện chưa có sản phẩm đề xuất bổ sung.")
            return "\n".join(reply)

        elif intent == "REASONING":
            top_cat_names = [f"{c.get('category')} ({c.get('percentage', 0):.1f}%)" for c in top_cats[:2]]
            cat_str = ", ".join(top_cat_names) if top_cat_names else "tiêu dùng cá nhân"
            return "\n".join([
                f"### 💡 Căn cứ đề xuất cho {cust_name} ({cust_id}):\n",
                f"1. **Chi tiêu thực tế 180D:** {txn_count} giao dịch, tổng chi **{formatted_spend}** (bình quân {formatted_avg}/giao dịch).",
                f"2. **Hành vi nổi bật:** Tập trung vào **{cat_str}** tại {merchant_str}.",
                f"3. **Năng lực tài chính & Digital:** Số dư BQ 90D **{avg_bal:,.0f} VND**, đăng nhập App **{app_logins} lần/tháng**.",
                f"4. **Tín hiệu hệ thống:**\n{signals_text}",
                f"5. **Điều kiện đủ:** Phân khúc **{segment}**, KYC **{cust.get('kyc_level', 'FULL')}**."
            ])

        elif intent == "CHURN_RISK":
            risk_level = insights.get("churn_risk_level", "LOW")
            eng_status = insights.get("engagement_status", "Active")
            return "\n".join([
                f"### ⚠️ Đánh giá Nguy cơ Rời bỏ (Churn Risk) — {cust_name} ({cust_id}):\n",
                f"- **Mức độ rủi ro:** **{risk_level}**",
                f"- **Trạng thái tương tác:** **{eng_status}**",
                f"- **Biến động chi tiêu tháng gần nhất (MoM):** **{mom_growth:+.1f}%**",
                f"- **Tín hiệu cảnh báo ghi nhận:**\n{signals_text}"
            ])

        elif intent == "CUSTOMER_PROFILE":
            return "\n".join([
                f"### 👤 Hồ sơ Khách hàng: {cust_name} ({cust_id}):\n",
                f"- **CIF:** `{cust_id}` | **Phân khúc:** **{segment}** | **KYC:** {cust.get('kyc_level', 'FULL')}",
                f"- **Nghề nghiệp:** {occ_display} | **Địa bàn:** {cust.get('province', 'Chưa rõ')} (CN `{cust.get('branch_code', 'N/A')}`)",
                f"- **Sản phẩm đang dùng:** `{held_products}` ({acc_cnt} TK, {card_cnt} thẻ, {loan_cnt} khoản vay)",
                f"- **Số dư BQ 90 ngày:** **{avg_bal:,.0f} VND** | **Lương qua TK 180D:** **{salary_180d:,.0f} VND**"
            ])

        elif intent == "OUTREACH_SCRIPT":
            return "\n".join([
                f"### 📩 Mẫu Tiếp cận Cá nhân hóa cho {cust_name} ({cust_id}):\n",
                "**Mẫu 1: Tin nhắn Zalo OA / SMS**",
                f"> *Chào anh/chị {cust_name}, em là chuyên viên QHKH LPBank. Nhận thấy anh/chị thường xuyên giao dịch online và mua sắm tại {merchant_str}, LPBank hiện dành riêng ưu đãi **{primary_prod}** ({primary_camp}) giúp tối ưu {benefit_text}. Anh/chị cho em xin 2 phút trao đổi chi tiết vào trưa nay nhé ạ!*\n",
                "**Mẫu 2: Kịch bản Gọi điện 30 giây**",
                f"- **Mở đầu:** *\"Em chào anh/chị {cust_name}, em gọi từ LPBank chi nhánh {cust.get('branch_code', '')} hỗ trợ riêng tài khoản của anh/chị ạ.\"*",
                f"- **Dẫn dắt:** *\"Qua ghi nhận anh/chị giao dịch rất đều qua App ({app_logins} lượt/tháng) với chi tiêu khoảng {formatted_spend}/6 tháng, đặc biệt tại {merchant_str}.\"*",
                f"- **Đề xuất:** *\"Em xin gửi anh/chị gói **{primary_prod}** mang lại lợi ích {benefit_text}. Anh/chị thấy khung giờ nào tiện để em hỗ trợ kích hoạt ạ?\"*"
            ])

        elif intent == "OBJECTION_HANDLING":
            return "\n".join([
                f"### 🛡️ Gợi ý Xử lý Từ chối cho {cust_name} ({cust_id}):\n",
                "**1. Nếu khách ngại phí thường niên cao:**",
                f"- *Phản hồi:* \"Với mức chi tiêu {formatted_spend}/180D tại {merchant_str}, tiền hoàn ước tính từ **{primary_prod}** đạt {benefit_text} — cao hơn nhiều so với phí thường niên.\"\n",
                "**2. Nếu khách ngại phát sinh nợ thẻ tín dụng:**",
                f"- *Phản hồi:* \"Anh/chị có thể bật trích nợ tự động 100% từ TK CASA (số dư BQ {avg_bal:,.0f} VND) để vừa hưởng ưu đãi vừa không lo quá hạn.\"\n",
                "**3. Nếu khách báo chưa có nhu cầu ngay:**",
                f"- *Phản hồi:* \"Em xin phép gửi thông tin ưu đãi **{primary_camp}** qua Zalo để anh/chị tham khảo khi cần ạ.\""
            ])

        elif intent == "PORTFOLIO_QUERY":
            total_p_cust = portfolio.get("total_customers", 0)
            avg_p_spend = portfolio.get("avg_spend_per_customer", 0.0)
            avg_p_qr = portfolio.get("avg_qr_ratio", 0.0) * 100
            top_spenders = portfolio.get("top_spenders", [])
            top_lines = [
                f"   {i}. **{t['customer_name']}** (`{t['customer_id']}` — {t['segment']}): **{t['total_spend']:,.0f} VND** | Cụm: *{t['cluster_name']}*"
                for i, t in enumerate(top_spenders[:5], 1)
            ]
            top_block = "\n".join(top_lines) if top_lines else "   - Chưa có dữ liệu xếp hạng."
            diff_pct = ((total_spend - avg_p_spend) / avg_p_spend * 100) if avg_p_spend > 0 else 0.0
            return "\n".join([
                "### 🌐 Thống kê Danh mục & So sánh:\n",
                f"- **Tổng danh mục:** **{total_p_cust} khách hàng** | Chi tiêu TB: **{avg_p_spend:,.0f} VND/180D** | Tỷ lệ QR TB: **{avg_p_qr:.1f}%**.",
                f"- **So với bình quân:** {cust_name} chi tiêu **{formatted_spend}** (**{diff_pct:+.1f}%**).\n",
                "**🏆 Top 5 Khách hàng Chi tiêu Cao nhất (180D):**",
                top_block
            ])

        else:
            return (
                f"Xin chào! Tôi là **LPBank RM Copilot**, đang hỗ trợ hồ sơ **{cust_name} ({cust_id})**.\n\n"
                f"Bạn hãy đặt câu hỏi cụ thể về *sản phẩm/kênh đang sử dụng*, *chi tiêu 180D*, *đề xuất NBO*, *tin nhắn Zalo*, *xử lý từ chối* hoặc *nguy cơ churn* — tôi sẽ trả lời đúng trọng tâm câu hỏi của bạn."
            )


# Singleton instance
gemini_client = GeminiClient()
