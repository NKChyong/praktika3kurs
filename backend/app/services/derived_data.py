from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import EvaluationRun, ForecastRecord


def invalidate_derived_data(db: Session, point_id: int) -> None:
    """Remove calculations that depend on the point's attendance history."""
    db.execute(delete(ForecastRecord).where(ForecastRecord.point_id == point_id))
    db.execute(delete(EvaluationRun).where(EvaluationRun.point_id == point_id))
