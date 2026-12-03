"""
Screen 4 — RM Copilot Conversational Chat.
"""
import sys
import time
from pathlib import Path

# Ensure project root is in sys.path
for parent in Path(__file__).resolve().parents:
    if (parent / "frontend").is_dir() and (parent / "backend").is_dir():
        if str(parent) not in sys.path:
            sys.path.insert(0, str(parent))
        break

import streamlit as st
from frontend.components.ui_styles import apply_custom_styles
from frontend.components.customer_selector import render_sidebar
from frontend.services.api_client import api_client

st.set_page_config(page_title="RM Copilot Chat — LPBank", page_icon="💬", layout="wide")
apply_custom_styles()
selected_customer_id = render_sidebar()

st.title("💬 RM Copilot Chat")
st.caption("Trợ lý đối thoại thông minh — Phân tích hành vi chi tiêu, giải thích NBO, soạn kịch bản Zalo & xử lý từ chối")

if not selected_customer_id:
    st.warning("Vui lòng chọn khách hàng ở menu bên trái.")
    st.stop()

profile = api_client.get_customer_profile(selected_customer_id)
copilot_status = api_client.get_copilot_status() or {}
cust_name = profile.get("customer_name") if profile else selected_customer_id

llm_active = bool(copilot_status.get("llm_configured")) or bool(st.session_state.get("gemini_api_key"))
active_model = copilot_status.get("model") or "gemini-3.5-flash"
engine_label = f"Google Gemini ({active_model})" if llm_active else "Expert Rule Engine (Offline)"
engine_color = "#10B981" if llm_active else "#F59E0B"

# Header Customer Context & Reset button
chat_key = f"messages_{selected_customer_id}"
hdr_col, btn_col = st.columns([5, 1])
with hdr_col:
    st.markdown(f"""
    <div style="background-color: #F8FAFC; border: 1px solid #E2E8F0; padding: 12px 18px; border-radius: 8px; margin-bottom: 12px;">
        <strong>Đang tư vấn cho:</strong> {cust_name} (<code>{selected_customer_id}</code>) &nbsp;|&nbsp;
        <strong>Phân khúc:</strong> <b>{profile.get('customer_segment') if profile else 'N/A'}</b> &nbsp;|&nbsp;
        <strong>AI Engine:</strong> <span style="color: {engine_color}; font-weight: 600;">{engine_label}</span>
    </div>
    """, unsafe_allow_html=True)
with btn_col:
    if st.button("🗑️ Xóa chat", use_container_width=True, help="Bắt đầu cuộc hội thoại mới"):
        st.session_state.pop(chat_key, None)
        st.rerun()

# Quick sample prompt buttons (2 rows x 3 columns covering all RM workflows)
st.markdown("##### 💡 Câu hỏi gợi ý nhanh:")
r1_c1, r1_c2, r1_c3 = st.columns(3)
r2_c1, r2_c2, r2_c3 = st.columns(3)

prefill_prompt = None
with r1_c1:
    if st.button("🛍️ Chủ yếu sử dụng cái gì?", use_container_width=True):
        prefill_prompt = f"{cust_name} chủ yếu sử dụng cái gì?"
with r1_c2:
    if st.button("🎯 Đề xuất NBO là gì?", use_container_width=True):
        prefill_prompt = "Tôi nên tư vấn sản phẩm gì (Next Best Offer) cho khách hàng này và vì sao?"
with r1_c3:
    if st.button("💳 Vì sao nên mở thẻ?", use_container_width=True):
        prefill_prompt = "Vì sao khách hàng này phù hợp để mở thẻ tín dụng Cashback?"
with r2_c1:
    if st.button("⚠️ Có tín hiệu churn không?", use_container_width=True):
        prefill_prompt = "Khách hàng này có tín hiệu rủi ro rời bỏ hay giảm chi tiêu không?"
with r2_c2:
    if st.button("📩 Soạn tin nhắn Zalo", use_container_width=True):
        prefill_prompt = "Soạn giúp tôi tin nhắn Zalo và kịch bản gọi điện tư vấn cho khách hàng này."
with r2_c3:
    if st.button("🛡️ Xử lý từ chối phí cao", use_container_width=True):
        prefill_prompt = "Nếu khách hàng chê phí thường niên cao thì tôi nên xử lý từ chối như thế nào?"

# Session state chat messages
if chat_key not in st.session_state:
    st.session_state[chat_key] = [
        {
            "role": "assistant",
            "content": (
                f"Xin chào! Tôi là Trợ lý AI RM Copilot của LPBank. Tôi đã sẵn sàng hỗ trợ bạn tư vấn cho khách hàng **{cust_name}**.\n\n"
                f"Bạn có thể hỏi về *thói quen sử dụng*, *đề xuất NBO*, *kịch bản Zalo*, *xử lý từ chối* hoặc *so sánh danh mục*."
            ),
        }
    ]


# Display conversation history
for msg in st.session_state[chat_key]:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# Chat input
user_query = st.chat_input("Nhập câu hỏi của bạn cho RM Copilot...")
if prefill_prompt:
    user_query = prefill_prompt

if user_query:
    st.session_state[chat_key].append({"role": "user", "content": user_query})
    with st.chat_message("user"):
        st.markdown(user_query)

    with st.chat_message("assistant"):
        with st.spinner("AI đang phân tích ý định & tra cứu dữ liệu khách hàng..."):
            history_payload = [
                {"role": m["role"], "content": m["content"]}
                for m in st.session_state[chat_key][:-1]
            ]
            api_key = st.session_state.get("gemini_api_key")
            response = api_client.chat_copilot(
                customer_id=selected_customer_id,
                message=user_query,
                history=history_payload,
                gemini_api_key=api_key,
            )

        if response:
            reply_text = response.get("reply", "Không có câu trả lời.")

            # Smooth word-chunk streaming effect for better conversational UX
            def _stream_reply():
                for chunk in reply_text.split(" "):
                    yield chunk + " "
                    time.sleep(0.008)

            st.write_stream(_stream_reply())

            st.session_state[chat_key].append({
                "role": "assistant",
                "content": reply_text,
            })
        else:
            err_msg = "Không thể kết nối đến Backend Copilot Service. Hãy kiểm tra xem server FastAPI đang chạy."
            st.error(err_msg)
            st.session_state[chat_key].append({"role": "assistant", "content": err_msg})
