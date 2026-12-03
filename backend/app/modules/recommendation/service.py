"""
Public Service for Recommendation Module.
Ranks Next Best Offers (NBO) based on signals, catalog rules, and business priorities.
"""
from datetime import datetime
from typing import List, Optional, Tuple
import uuid
from sqlalchemy.orm import Session
from backend.app.infrastructure.database.models import NextBestOffer, CustomerSignal, CustomerFeature, RmConsultationLog
from backend.app.modules.customer_insight.service import CustomerInsightService
from backend.app.modules.recommendation.product_matcher import ProductMatcher
from backend.app.modules.recommendation.campaign_matcher import CampaignMatcher
from backend.app.modules.recommendation.schemas import (
    OfferItem,
    CustomerRecommendationResponse,
    ConsultationCreateRequest,
    ConsultationLogItem,
)


class RecommendationService:
    def __init__(self, db: Session):
        self.db = db
        self.insight_service = CustomerInsightService(db)
        self.product_matcher = ProductMatcher(db)
        self.campaign_matcher = CampaignMatcher(db)

    @staticmethod
    def _estimate_offer_benefit(
        product_code: Optional[str],
        feat: Optional[CustomerFeature],
    ) -> Tuple[Optional[float], Optional[str]]:
        """Deterministically estimate annual customer financial benefit from 180d features."""
        if not feat or not product_code:
            return None, None

        code = product_code.upper()
        ecom_180d = float(feat.ecommerce_spend_180d or 0.0)
        fnb_180d = float(feat.fnb_spend_180d or 0.0)
        util_180d = float(feat.utility_spend_180d or 0.0)
        travel_180d = float(feat.travel_spend_180d or 0.0)
        avg_bal = float(feat.avg_balance_90d or 0.0)

        if code in ("CC_CASHBACK", "CC_INSTALLMENT"):
            eligible_annual_spend = (ecom_180d + fnb_180d + util_180d + travel_180d) * 2
            rate = 0.05 if code == "CC_CASHBACK" else 0.03
            benefit = min(eligible_annual_spend * rate, 12_000_000.0)
            if benefit <= 0:
                benefit = float(feat.debit_amount_180d or 0.0) * 2 * 0.015
                benefit = min(benefit, 6_000_000.0)
            return round(benefit, -3), (
                f"Ước tính hoàn tiền ~{benefit:,.0f} VND/năm dựa trên chi tiêu E-Commerce, F&B, Hóa đơn quy đổi năm."
            )

        if code == "TD_ONLINE" and avg_bal > 0:
            deposit_base = avg_bal * 0.5
            bonus_interest = deposit_base * 0.048
            return round(bonus_interest, -3), (
                f"Ước tính sinh lời ~{bonus_interest:,.0f} VND/năm nếu trích 50% số dư nhàn rỗi ({deposit_base:,.0f} VND) gửi Tiết kiệm Online (~4.8%/năm)."
            )

        if code == "QR_MERCHANT_PACKAGE":
            monthly_flow = float(feat.credit_amount_180d or 0.0) / 6.0
            saved_fee = max(monthly_flow * 0.005 * 12, 1_800_000.0)
            return round(saved_fee, -3), (
                f"Ước tính tiết kiệm ~{saved_fee:,.0f} VND/năm phí giao dịch & quản lý dòng tiền qua QR Merchant."
            )

        return None, None

    def get_recommendations(self, customer_id: str) -> CustomerRecommendationResponse:
        # 1. First, check pre-calculated NBOs in database
        db_nbos = self.db.query(NextBestOffer).filter(
            NextBestOffer.customer_id == customer_id
        ).order_by(NextBestOffer.nbo_score.desc()).all()
        feat = self.db.query(CustomerFeature).filter(
            CustomerFeature.customer_id == customer_id
        ).first()

        offers: List[OfferItem] = []

        if db_nbos:
            for nbo in db_nbos:
                est_benefit, benefit_note = self._estimate_offer_benefit(nbo.recommended_product_code, feat)
                talking_points = [
                    f"Giới thiệu ưu đãi: {nbo.recommended_campaign_name or 'Đặc quyền LPBank'}",
                    f"Căn cứ: {nbo.nbo_reason or 'Phù hợp với nhu cầu thanh toán'}",
                    f"Kênh tiếp cận tối ưu: {nbo.action_channel or 'RM gọi điện tư vấn'}"
                ]
                if benefit_note:
                    talking_points.append(benefit_note)
                offers.append(OfferItem(
                    offer_id=nbo.nbo_id,
                    offer_type=nbo.offer_type or "PRODUCT",
                    product_code=nbo.recommended_product_code,
                    product_name=nbo.recommended_product_name or nbo.recommended_product_code or "Sản phẩm LPBank",
                    campaign_code=nbo.recommended_campaign_code,
                    campaign_name=nbo.recommended_campaign_name,
                    score=float(nbo.nbo_score or 80.0),
                    reason=nbo.nbo_reason or "Khách hàng thỏa mãn điều kiện theo phân tích giao dịch",
                    action_channel=nbo.action_channel or "RM_CALL",
                    talking_points=talking_points,
                    estimated_annual_benefit=est_benefit,
                    benefit_explanation=benefit_note,
                ))
        else:
            # Dynamic Rule-based Matching fallback
            insights = self.insight_service.get_customer_insights(customer_id)
            active_signal_codes = [s.signal_code for s in insights.signals]

            prod_matches = self.product_matcher.match_products(customer_id, active_signal_codes)
            camp_matches = self.campaign_matcher.match_campaigns(active_signal_codes)

            for i, p in enumerate(prod_matches):
                # match with related campaign if available
                camp = next((c for c in camp_matches if c["signal_code"] == p["signal_code"]), None)
                score = 85.0 - (i * 5)
                est_benefit, benefit_note = self._estimate_offer_benefit(p["product_code"], feat)
                talking_points = [
                    f"Nêu bật lợi ích: Tiết kiệm chi phí khi giao dịch với {p['product_name']}",
                    f"Chương trình khuyến mãi: {camp['campaign_name'] if camp else 'Ưu đãi thường niên'}",
                    "Đề xuất hạn mức hoặc gói linh hoạt phù hợp với thu nhập"
                ]
                if benefit_note:
                    talking_points.append(benefit_note)
                offers.append(OfferItem(
                    offer_id=f"DYN_OFFER_{i+1}",
                    offer_type="PRODUCT",
                    product_code=p["product_code"],
                    product_name=p["product_name"],
                    campaign_code=camp["campaign_code"] if camp else None,
                    campaign_name=camp["campaign_name"] if camp else "Ưu đãi khách hàng thân thiết",
                    score=score,
                    reason=p["reason"],
                    action_channel="RM_CALL",
                    talking_points=talking_points,
                    estimated_annual_benefit=est_benefit,
                    benefit_explanation=benefit_note,
                ))

        primary_nbo = offers[0] if offers else None

        return CustomerRecommendationResponse(
            customer_id=customer_id,
            primary_nbo=primary_nbo,
            offers=offers,
            total_eligible_offers=len(offers)
        )

    def create_consultation(self, customer_id: str, req: ConsultationCreateRequest) -> ConsultationLogItem:
        """Persist an RM consultation schedule or outreach feedback log."""
        RmConsultationLog.__table__.create(bind=self.db.get_bind(), checkfirst=True)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log = RmConsultationLog(
            log_id=f"LOG_{uuid.uuid4().hex[:10].upper()}",
            customer_id=customer_id,
            offer_id=req.offer_id,
            product_code=req.product_code,
            product_name=req.product_name,
            channel=req.channel,
            scheduled_date=req.scheduled_date,
            status=req.status,
            notes=req.notes,
            created_at=now_str,
        )
        self.db.add(log)
        self.db.commit()
        self.db.refresh(log)
        return ConsultationLogItem(
            log_id=log.log_id,
            customer_id=log.customer_id,
            offer_id=log.offer_id,
            product_code=log.product_code,
            product_name=log.product_name,
            channel=log.channel,
            scheduled_date=log.scheduled_date,
            status=log.status,
            notes=log.notes,
            created_at=log.created_at,
        )

    def list_consultations(self, customer_id: str) -> List[ConsultationLogItem]:
        """List consultation history logs for a customer."""
        RmConsultationLog.__table__.create(bind=self.db.get_bind(), checkfirst=True)
        logs = (
            self.db.query(RmConsultationLog)
            .filter(RmConsultationLog.customer_id == customer_id)
            .order_by(RmConsultationLog.created_at.desc())
            .all()
        )
        return [
            ConsultationLogItem(
                log_id=l.log_id,
                customer_id=l.customer_id,
                offer_id=l.offer_id,
                product_code=l.product_code,
                product_name=l.product_name,
                channel=l.channel,
                scheduled_date=l.scheduled_date,
                status=l.status,
                notes=l.notes,
                created_at=l.created_at,
            )
            for l in logs
        ]

