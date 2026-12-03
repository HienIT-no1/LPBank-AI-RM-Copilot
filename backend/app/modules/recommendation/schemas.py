"""
Schemas for Recommendation Module.
"""
from typing import List, Optional
from pydantic import BaseModel


class OfferItem(BaseModel):
    offer_id: str
    offer_type: str  # PRODUCT, CAMPAIGN, LOYALTY
    product_code: Optional[str] = None
    product_name: str
    campaign_code: Optional[str] = None
    campaign_name: Optional[str] = None
    category: Optional[str] = None
    score: float
    reason: str
    action_channel: str = "RM_CALL"
    talking_points: List[str] = []
    estimated_annual_benefit: Optional[float] = None
    benefit_explanation: Optional[str] = None


class CustomerRecommendationResponse(BaseModel):
    customer_id: str
    primary_nbo: Optional[OfferItem] = None
    offers: List[OfferItem]
    total_eligible_offers: int


class ConsultationCreateRequest(BaseModel):
    offer_id: Optional[str] = None
    product_code: Optional[str] = None
    product_name: str
    channel: str = "RM_CALL"
    scheduled_date: str
    status: str = "SCHEDULED"
    notes: Optional[str] = None


class ConsultationLogItem(BaseModel):
    log_id: str
    customer_id: str
    offer_id: Optional[str] = None
    product_code: Optional[str] = None
    product_name: str
    channel: str
    scheduled_date: str
    status: str
    notes: Optional[str] = None
    created_at: str

