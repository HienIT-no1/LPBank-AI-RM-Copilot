"""
Tools for deterministic spending analysis and trends.
"""
from sqlalchemy.orm import Session
from backend.app.modules.spending_analysis.service import SpendingAnalysisService
from backend.app.modules.spending_analysis.eda import PortfolioEDAAnalytics
from backend.app.modules.customer.service import CustomerService
from backend.app.modules.customer_insight.service import CustomerInsightService


def analyze_customer_spending_tool(db: Session, customer_id: str) -> dict:
    """Calculates deterministic 180-day spending aggregates, trends, and category breakdown."""
    service = SpendingAnalysisService(db)
    summary = service.analyze_customer_spending(customer_id)
    return summary.model_dump()


def get_customer_insights_tool(db: Session, customer_id: str) -> dict:
    """Retrieves lifestyle tags, behavioral signals, and churn risk assessment."""
    service = CustomerInsightService(db)
    insights = service.get_customer_insights(customer_id)
    return insights.model_dump()


def get_portfolio_highlights_tool(db: Session) -> dict:
    """Retrieves portfolio-wide benchmarks, segment counts, and top spenders for comparison."""
    overview = PortfolioEDAAnalytics.get_portfolio_overview(db)
    customers = CustomerService(db).list_customers(limit=200)
    cust_map = {c.customer_id: {"name": c.customer_name, "segment": c.customer_segment} for c in customers}

    clusters = overview.get("ml_clusters", [])
    top_spenders = sorted(clusters, key=lambda x: x.get("total_spend", 0.0), reverse=True)[:5]
    top_spenders_enriched = [
        {
            "customer_id": row["customer_id"],
            "customer_name": cust_map.get(row["customer_id"], {}).get("name", row["customer_id"]),
            "segment": cust_map.get(row["customer_id"], {}).get("segment", "N/A"),
            "total_spend": row["total_spend"],
            "avg_balance": row["avg_balance"],
            "cluster_name": row["cluster_name"],
        }
        for row in top_spenders
    ]
    return {
        "total_customers": overview.get("total_customers", 0),
        "segments": overview.get("segments", {}),
        "total_spend": overview.get("total_spend", 0.0),
        "avg_spend_per_customer": overview.get("avg_spend_per_customer", 0.0),
        "avg_qr_ratio": overview.get("avg_qr_ratio", 0.0),
        "cluster_summary": overview.get("cluster_summary", []),
        "top_spenders": top_spenders_enriched,
    }

