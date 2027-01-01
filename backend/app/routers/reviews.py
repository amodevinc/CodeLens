import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException

from app import ai_review, auth, models, schemas
from app.changes import InvalidChange, normalize, parse_change
from app.database import Database
from app.repository import Coverage, Snapshot

router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.get("/example", response_model=schemas.ReviewExample)
@lru_cache(maxsize=1)
def example():
    code = Path(__file__).parents[1].joinpath("example.diff").read_text()
    result = ai_review.review_code(code, "diff", use_ai=False)
    return schemas.ReviewExample(code=code, language="diff", **vars(result))


@router.post("", response_model=schemas.ReviewCreated, status_code=201)
def create_review(
    payload: schemas.ReviewCreate,
    db: Database,
    current_user: auth.CurrentUser,
):
    code = normalize(payload.code)
    try:
        repository = (
            Snapshot.uploaded(payload.repository_files) if payload.repository_files is not None else None
        )
        use_ai = payload.use_ai and (repository is None or "use_ai" in payload.model_fields_set)
        result = ai_review.review_code(code, payload.language, use_ai, repository=repository)
    except InvalidChange as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    review = models.Review(
        user_id=current_user.id,
        language=payload.language,
        code=code,
        summary=result.summary,
        issues_json=json.dumps([issue.model_dump() for issue in result.issues]),
        score=result.score,
        source=result.source,
    )
    db.add(review)
    if result.context:
        db.flush()
        db.add(models.ReviewContext(review_id=review.id, coverage_json=result.context.model_dump_json()))
    db.commit()
    db.refresh(review)

    # Automatic mode without a configured provider is a normal local review.
    reason = result.fallback_reason
    if reason == "no_key" and "use_ai" not in payload.model_fields_set:
        reason = None
    return schemas.ReviewCreated(
        **_to_review_out(review).model_dump(), code=code, files=result.files, context=result.context,
        fallback_reason=reason,
    )


@router.get("", response_model=list[schemas.ReviewOut])
def list_reviews(
    db: Database,
    current_user: auth.CurrentUser,
):
    reviews = (
        db.query(models.Review)
        .filter(models.Review.user_id == current_user.id)
        .order_by(models.Review.created_at.desc(), models.Review.id.desc())
        .all()
    )
    return [_to_review_out(r, include_edits=False) for r in reviews]


@router.get("/stats", response_model=schemas.ReviewStats)
def review_stats(
    db: Database,
    current_user: auth.CurrentUser,
):
    reviews = (
        db.query(models.Review)
        .filter(models.Review.user_id == current_user.id)
        .order_by(models.Review.created_at, models.Review.id)
        .all()
    )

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


@router.get("/{review_id}", response_model=schemas.ReviewDetail)
def get_review(
    review_id: int,
    db: Database,
    current_user: auth.CurrentUser,
):
    review = db.query(models.Review).filter_by(id=review_id, user_id=current_user.id).first()
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found")
    code = normalize(review.code)
    try:
        files = parse_change(code, review.language)
    except InvalidChange:
        # Legacy reviews could contain blank or otherwise unconstrained text.
        files = []
    record = db.get(models.ReviewContext, review.id)
    coverage = Coverage.model_validate_json(record.coverage_json) if record else None
    return schemas.ReviewDetail(
        **_to_review_out(review).model_dump(), code=code, files=files, context=coverage
    )


def _to_review_out(review: models.Review, include_edits=True) -> schemas.ReviewOut:
    issues = json.loads(review.issues_json)
    if not include_edits:
        for issue in issues:
            issue.pop("replacement", None)
    return schemas.ReviewOut(
        id=review.id,
        language=review.language,
        summary=review.summary,
        issues=issues,
        score=review.score,
        source=review.source,
        created_at=review.created_at,
    )
