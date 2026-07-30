import json
from collections import defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import models, schemas, auth, ai_review
from app.database import get_db

router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.post("", response_model=schemas.ReviewOut, status_code=201)
def create_review(
    payload: schemas.ReviewCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    result = ai_review.review_code(payload.code, payload.language)

    review = models.Review(
        user_id=current_user.id,
        language=payload.language,
        code=payload.code,
        summary=result.summary,
        issues_json=json.dumps(result.issues),
        score=result.score,
        source=result.source,
    )
    db.add(review)
    db.commit()
    db.refresh(review)

    return _to_review_out(review)


@router.get("", response_model=list[schemas.ReviewOut])
def list_reviews(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    reviews = (
        db.query(models.Review)
        .filter(models.Review.user_id == current_user.id)
        .order_by(models.Review.created_at.desc())
        .all()
    )
    return [_to_review_out(r) for r in reviews]


@router.get("/stats", response_model=schemas.ReviewStats)
def review_stats(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    reviews = db.query(models.Review).filter(models.Review.user_id == current_user.id).all()

    by_category: dict[str, int] = defaultdict(int)
    by_severity: dict[str, int] = defaultdict(int)
    timeline = []

    for r in reviews:
        issues = json.loads(r.issues_json)
        for issue in issues:
            by_category[issue.get("category", "other")] += 1
            by_severity[issue.get("severity", "low")] += 1
        timeline.append({"date": r.created_at.date().isoformat(), "score": r.score})

    avg_score = round(sum(r.score for r in reviews) / len(reviews), 1) if reviews else 0.0

    return schemas.ReviewStats(
        total_reviews=len(reviews),
        average_score=avg_score,
        issues_by_category=dict(by_category),
        issues_by_severity=dict(by_severity),
        reviews_over_time=timeline,
    )


def _to_review_out(review: models.Review) -> schemas.ReviewOut:
    return schemas.ReviewOut(
        id=review.id,
        language=review.language,
        summary=review.summary,
        issues=json.loads(review.issues_json),
        score=review.score,
        source=review.source,
        created_at=review.created_at,
    )
