"""
AI RM Copilot Agent Orchestrator.
Coordinates Tool Execution and interacts with Gemini LLM.
"""
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

from backend.app.infrastructure.llm.gemini_client import gemini_client
from backend.app.modules.copilot.tools.customer_tools import get_customer_profile_tool
from backend.app.modules.copilot.tools.spending_tools import (
    analyze_customer_spending_tool,
    get_customer_insights_tool,
    get_portfolio_highlights_tool,
)
from backend.app.modules.copilot.tools.recommendation_tools import get_recommendations_tool
from backend.app.modules.copilot.schemas import ToolExecutionTrace, ChatMessage, CopilotChatResponse
from backend.app.modules.copilot.intent_router import intent_router, UserIntent

SYSTEM_PROMPT = """Bạn là LPBank RM Copilot — Trợ lý AI hỗ trợ Cán bộ Quản lý Quan hệ Khách hàng (RM) Ngân hàng LPBank.

NGUYÊN TẮC CỐT LÕI (BẮT BUỘC TUÂN THỦ):
1. HỎI GÌ ĐÁP NẤY — ĐÚNG TRỌNG TÂM: Chỉ trả lời ĐÚNG nội dung câu hỏi của RM, ngắn gọn, súc tích và đi thẳng vào vấn đề.
2. KHÔNG LAN MAN / LẠC ĐỀ: Tuyệt đối KHÔNG tự ý chèn thêm đề xuất sản phẩm (NBO), chiến lược cross-sell, nhắc thu hồi nợ hay kịch bản bán hàng khi RM không hỏi về chúng.
3. DỮ LIỆU XÁC THỰC: Chỉ sử dụng số liệu trong VERIFIED BANKING DATA CONTEXT. Tuyệt đối không tự bịa số liệu hoặc sản phẩm ngoài danh mục LPBank.
4. PHONG CÁCH: Chuyên nghiệp, rõ ràng bằng gạch đầu dòng ngắn gọn, dễ đọc nhanh cho RM.
"""


class RMCopilotAgent:
    def __init__(self, db: Session, api_key: Optional[str] = None):
        self.db = db
        if api_key:
            gemini_client.update_api_key(api_key)

    def run(
        self,
        customer_id: str,
        user_message: str,
        conversation_history: List[ChatMessage]
    ) -> CopilotChatResponse:
        tools_executed: List[ToolExecutionTrace] = []

        # 1. Deterministically execute tools to gather complete Ground Truth for customer
        # Tool: get_customer_profile
        cust_profile = get_customer_profile_tool(self.db, customer_id)
        tools_executed.append(ToolExecutionTrace(
            tool_name="get_customer_profile",
            arguments={"customer_id": customer_id}
        ))

        # Tool: analyze_customer_spending
        spending_summary = analyze_customer_spending_tool(self.db, customer_id)
        tools_executed.append(ToolExecutionTrace(
            tool_name="analyze_customer_spending",
            arguments={"customer_id": customer_id}
        ))

        # Tool: get_customer_insights
        insights = get_customer_insights_tool(self.db, customer_id)
        tools_executed.append(ToolExecutionTrace(
            tool_name="get_customer_insights",
            arguments={"customer_id": customer_id}
        ))

        # Tool: get_recommendations
        recs = get_recommendations_tool(self.db, customer_id)
        tools_executed.append(ToolExecutionTrace(
            tool_name="get_recommendations",
            arguments={"customer_id": customer_id}
        ))

        # 2. Semantic Intent Classification
        detected_intent, intent_confidence = intent_router.classify_intent(user_message)

        context_data = {
            "customer": cust_profile,
            "spending_analysis": spending_summary,
            "insights": insights,
            "offers": recs.get("offers", []),
            "detected_intent": detected_intent.value,
            "intent_confidence": round(intent_confidence, 3)
        }

        # Execute portfolio benchmark tool when RM asks portfolio-level / comparative questions
        if detected_intent == UserIntent.PORTFOLIO_QUERY:
            portfolio_highlights = get_portfolio_highlights_tool(self.db)
            tools_executed.append(ToolExecutionTrace(
                tool_name="get_portfolio_highlights",
                arguments={"scope": "all_portfolio"}
            ))
            context_data["portfolio_highlights"] = portfolio_highlights

        # Format message history
        messages_payload = [
            {"role": m.role, "content": m.content}
            for m in conversation_history
        ]
        messages_payload.append({"role": "user", "content": user_message})

        # Generate response using Gemini Client (or deterministic expert fallback)
        reply, engine_used = gemini_client.generate_chat_response_with_meta(
            messages=messages_payload,
            system_instruction=SYSTEM_PROMPT,
            context_data=context_data
        )

        return CopilotChatResponse(
            customer_id=customer_id,
            reply=reply,
            tools_executed=tools_executed,
            engine_used=engine_used,
            detected_intent=detected_intent.value,
            intent_confidence=round(intent_confidence, 3),
        )

