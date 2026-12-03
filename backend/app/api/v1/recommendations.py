"""
Recommendations API Router.
"""
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from backend.app.infrastructure.database.session import get_db
from backend.app.modules.recommendation.service import RecommendationService
from backend.app.modules.recommendation.schemas import (
    CustomerRecommendationResponse,
    ConsultationCreateRequest,
    ConsultationLogItem,
)
from backend.app.shared.exceptions import CustomerNotFoundException

router = APIRouter(prefix="/recommendations", tags=["Recommendations"])


@router.get("/{customer_id}", response_model=CustomerRecommendationResponse)
def get_recommendations(customer_id: str, db: Session = Depends(get_db)):
    service = RecommendationService(db)
    try:
        return service.get_recommendations(customer_id)
    except CustomerNotFoundException as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{customer_id}/consultations", response_model=ConsultationLogItem)
def create_consultation_log(
    customer_id: str,
    payload: ConsultationCreateRequest,
    db: Session = Depends(get_db),
):
    service = RecommendationService(db)
    return service.create_consultation(customer_id, payload)


@router.get("/{customer_id}/consultations", response_model=List[ConsultationLogItem])
def list_consultation_logs(customer_id: str, db: Session = Depends(get_db)):
    service = RecommendationService(db)
    return service.list_consultations(customer_id)

