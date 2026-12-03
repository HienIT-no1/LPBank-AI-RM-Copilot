"""
Screen 3 — Next Best Offer Recommendation.
"""
import sys
from datetime import date, timedelta
from pathlib import Path

# Ensure project root is in sys.path
for parent in Path(__file__).resolve().parents:
    if (parent / "frontend").is_dir() and (parent / "backend").is_dir():
        if str(parent) not in sys.path:
            sys.path.insert(0, str(parent))
        break

import pandas as pd
import streamlit as st
from frontend.components.ui_styles import apply_custom_styles
from frontend.components.customer_selector import render_sidebar
from frontend.services.api_client import api_client

st.set_page_config(page_title="Next Best Offer — LPBank RM Copilot", page_icon="🎯", layout="wide")
apply_custom_styles()
selected_customer_id = render_sidebar()

st.title("🎯 Next Best Offer (NBO) & Campaign Recommendations")
st.caption("Danh sách sản phẩm, thẻ, gói vay và chiến dịch tiếp thị được cá nhân hóa cho khách hàng")

if not selected_customer_id:
    st.warning("Vui lòng chọn khách hàng ở menu bên trái.")
    st.stop()

profile = api_client.get_customer_profile(selected_customer_id)
recs_data = api_client.get_recommendations(selected_customer_id)

if not profile or not recs_data:
    st.error("Không thể tải danh sách khuyến nghị cho khách hàng này.")
    st.stop()

offers = recs_data.get("offers", [])
primary = recs_data.get("primary_nbo")
cust_name = profile.get("customer_name", "Khách hàng")

# Header Customer summary
st.markdown(f"""
<div style="background-color: #F8FAFC; border: 1px solid #E2E8F0; padding: 14px 20px; border-radius: 8px; margin-bottom: 24px;">
    <strong>Khách hàng:</strong> {cust_name} &nbsp;|&nbsp;
    <strong>CIF:</strong> <code>{profile.get('customer_id')}</code> &nbsp;|&nbsp;
    <strong>Phân khúc:</strong> <b>{profile.get('customer_segment')}</b> &nbsp;|&nbsp;
    <strong>Số lượng đề xuất khả dụng:</strong> <span style="color: #E11D48; font-weight: 700;">{recs_data.get('total_eligible_offers', 0)} ưu đãi</span>
</div>
""", unsafe_allow_html=True)

# Highlight Primary NBO
if primary:
    est_benefit = primary.get("estimated_annual_benefit")
    benefit_badge = (
        f"<div style='background: #ECFDF5; border: 1px solid #A7F3D0; color: #065F46; padding: 8px 14px; border-radius: 6px; margin: 10px 0; font-size: 0.92rem;'>"
        f"💰 <strong>Mô phỏng Giá trị Lợi ích:</strong> {primary.get('benefit_explanation') or f'~{est_benefit:,.0f} VND/năm'}"
        f"</div>"
        if est_benefit else ""
    )

    st.markdown("### ⭐ Đề xuất Ưu tiên Số 1 (Primary Next Best Offer)")
    st.markdown(f"""
    <div class="nbo-card">
        <div style="display: flex; justify-content: space-between; align-items: center;">
            <div class="nbo-title">🎁 {primary.get('product_name')}</div>
            <div class="nbo-score">ĐIỂM ƯU TIÊN: {primary.get('score', 0):.0f} / 100</div>
        </div>
        <p style="margin: 8px 0; font-size: 0.95rem; color: #334155;">
            <strong>Chiến dịch liên kết:</strong> <span style="color: #9F1239; font-weight: 600;">{primary.get('campaign_name') or 'Ưu đãi mặc định'}</span>
        </p>
        <p style="margin: 4px 0 8px 0; font-size: 0.95rem; color: #475569;">
            <strong>Căn cứ đề xuất:</strong> {primary.get('reason')}
        </p>
        {benefit_badge}
        <div style="font-weight: 600; font-size: 0.9rem; color: #1E293B; margin-bottom: 4px;">Kịch bản tư vấn cho RM:</div>
    """, unsafe_allow_html=True)

    for tp in primary.get("talking_points", []):
        st.markdown(f"<div class='talking-point'>💡 {tp}</div>", unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)

st.markdown("---")

# All Ranked Recommendations
st.markdown("### 📋 Toàn bộ Danh sách Đề xuất & Đặt lịch Tác nghiệp RM")
active_form_key = f"active_schedule_offer_{selected_customer_id}"

if offers:
    for idx, offer in enumerate(offers, 1):
        with st.expander(f"#{idx} — {offer.get('product_name')} (Điểm số: {offer.get('score', 0):.0f})", expanded=(idx <= 2)):
            c1, c2 = st.columns([2, 1])
            with c1:
                st.write(f"**Loại ưu đãi:** `{offer.get('offer_type')}`")
                st.write(f"**Mã sản phẩm:** `{offer.get('product_code')}`")
                st.write(f"**Chiến dịch ưu đãi đi kèm:** {offer.get('campaign_name') or 'Không áp dụng'}")
                st.write(f"**Lý do đề xuất (Explainability):** {offer.get('reason')}")
                if offer.get("benefit_explanation"):
                    st.success(f"💰 {offer['benefit_explanation']}")
            with c2:
                st.write(f"**Kênh triển khai tối ưu:** `{offer.get('action_channel', 'RM_CALL')}`")
                if st.button(f"📞 Đăng ký lịch tư vấn #{idx}", key=f"btn_act_{selected_customer_id}_{idx}", use_container_width=True):
                    st.session_state[active_form_key] = idx

            st.markdown("**Điểm nhấn thuyết phục khách hàng (Talking Points):**")
            for p in offer.get("talking_points", []):
                st.markdown(f"- {p}")

            # Inline Interactive Outreach & Consultation Logger
            if st.session_state.get(active_form_key) == idx:
                st.markdown("---")
                st.markdown("#### 🗓️ Tạo Lịch hẹn & Ghi nhận Kịch bản Tiếp cận")
                default_script = (
                    f"Chào anh/chị {cust_name}, em là chuyên viên QHKH LPBank. "
                    f"Dựa trên lịch sử giao dịch gần đây, LPBank xin gửi anh/chị ưu đãi {offer.get('product_name')} "
                    f"({offer.get('campaign_name') or 'Ưu đãi đặc quyền'}). "
                    f"{offer.get('benefit_explanation') or ''} Em xin phép liên hệ hỗ trợ kích hoạt nhanh cho mình nhé!"
                ).strip()
                st.text_area(
                    "📩 Tin nhắn Zalo / Kịch bản gọi mẫu (Copy nhanh):",
                    value=default_script,
                    height=90,
                    key=f"script_preview_{selected_customer_id}_{idx}",
                )
                with st.form(key=f"consult_form_{selected_customer_id}_{idx}"):
                    f1, f2, f3 = st.columns(3)
                    with f1:
                        channel = st.selectbox(
                            "Kênh liên hệ",
                            ["RM_CALL", "ZALO_OA", "EMAIL", "BRANCH_MEETING"],
                            index=0,
                        )
                    with f2:
                        sched_date = st.date_input(
                            "Ngày dự kiến liên hệ",
                            value=date.today() + timedelta(days=1),
                        )
                    with f3:
                        status = st.selectbox(
                            "Trạng thái tác nghiệp",
                            ["SCHEDULED", "CONTACTED", "CONVERTED", "DECLINED"],
                            index=0,
                        )
                    notes = st.text_input(
                        "Ghi chú của RM",
                        placeholder="Ví dụ: Khách quan tâm gói hoàn tiền Shopee, hẹn gọi lại lúc 12h trưa...",
                    )
                    submitted = st.form_submit_button("✅ Lưu lịch tư vấn vào CRM", type="primary")
                    if submitted:
                        res = api_client.create_consultation(
                            selected_customer_id,
                            {
                                "offer_id": offer.get("offer_id"),
                                "product_code": offer.get("product_code"),
                                "product_name": offer.get("product_name"),
                                "channel": channel,
                                "scheduled_date": sched_date.strftime("%Y-%m-%d"),
                                "status": status,
                                "notes": notes or None,
                            },
                        )
                        if res:
                            st.success(f"Đã lưu lịch tư vấn `{res.get('log_id')}` cho {cust_name}!")
                            st.session_state[active_form_key] = None
                            st.rerun()
                        else:
                            st.error("Không thể lưu lịch tư vấn. Hãy kiểm tra Backend API.")
else:
    st.info("Chưa có ưu đãi nào phù hợp với khách hàng.")

# Consultation History Table
st.markdown("---")
st.markdown("### 📜 Lịch sử Tác nghiệp & Lịch hẹn RM (CRM Log)")
consultations = api_client.get_consultations(selected_customer_id)
if consultations:
    df_logs = pd.DataFrame(consultations)[
        ["log_id", "product_name", "channel", "scheduled_date", "status", "notes", "created_at"]
    ]
    df_logs.columns = ["Mã Log", "Sản phẩm tư vấn", "Kênh", "Ngày hẹn", "Trạng thái", "Ghi chú RM", "Thời điểm tạo"]
    st.dataframe(df_logs, use_container_width=True, hide_index=True)
else:
    st.caption("Chưa có lịch sử tác nghiệp nào cho khách hàng này. Hãy bấm **📞 Đăng ký lịch tư vấn** ở các đề xuất phía trên.")
