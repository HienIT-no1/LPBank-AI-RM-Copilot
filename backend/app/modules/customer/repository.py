"""
Repository for Customer data access.
"""
from typing import Optional, List
from sqlalchemy.orm import Session
from sqlalchemy import text
from backend.app.infrastructure.database.models import (
    CustomerMaster,
    AccountMaster,
    CardMaster,
    LoanMaster,
    CustomerFeature,
    CustomerProductHolding
)


class CustomerRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, customer_id: str) -> Optional[CustomerMaster]:
        return self.db.query(CustomerMaster).filter(CustomerMaster.customer_id == customer_id).first()

    def list_customers(self, limit: int = 50, segment: Optional[str] = None) -> List[CustomerMaster]:
        query = self.db.query(CustomerMaster)
        if segment:
            query = query.filter(CustomerMaster.customer_segment == segment)
        return query.limit(limit).all()

    def get_holding_counts(self, customer_id: str) -> dict:
        acc_count = self.db.query(AccountMaster).filter(AccountMaster.customer_id == customer_id).count()
        card_count = self.db.query(CardMaster).filter(CardMaster.customer_id == customer_id).count()
        loan_count = self.db.query(LoanMaster).filter(LoanMaster.customer_id == customer_id).count()
        return {
            "accounts_count": acc_count,
            "cards_count": card_count,
            "loans_count": loan_count
        }

    def get_activity_snapshot(self, customer_id: str) -> dict:
        feat = self.db.query(CustomerFeature).filter(CustomerFeature.customer_id == customer_id).first()
        holdings = self.db.query(CustomerProductHolding).filter(
            CustomerProductHolding.customer_id == customer_id
        ).all()
        held_products = [
            f"{h.product_code} ({h.status})" if h.status else str(h.product_code)
            for h in holdings if h.product_code
        ]
        return {
            "avg_balance_90d": float(feat.avg_balance_90d or 0.0) if feat else 0.0,
            "salary_income_180d": float(feat.salary_income_180d or 0.0) if feat else 0.0,
            "app_login_count_mtd": int(feat.app_login_count_mtd or 0) if feat else 0,
            "bill_payment_count_mtd": int(feat.bill_payment_count_mtd or 0) if feat else 0,
            "online_transfer_count_mtd": int(feat.online_transfer_count_mtd or 0) if feat else 0,
            "held_products": held_products,
        }

