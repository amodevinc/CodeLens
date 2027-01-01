from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.changes import MAX_SIZE, File
from app.repository import Coverage


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)


class UserOut(BaseModel):
    id: int
    email: EmailStr
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ReviewCreate(BaseModel):
    code: str = Field(min_length=1, max_length=MAX_SIZE)
    language: str = Field(default="python", min_length=1, max_length=50)
    use_ai: bool = True
    repository_files: dict[str, str] | None = None


class Issue(BaseModel):
    category: str
    severity: str  # "low" | "medium" | "high"
    line: int | None = None
    message: str
    path: str | None = None
    position: int | None = None
    title: str | None = None
    suggestion: str | None = None
    replacement: str | None = None
    rule: str | None = None


class ReviewContent(BaseModel):
    language: str
    summary: str
    issues: list[Issue]
    score: float
    source: str


class ReviewOut(ReviewContent):
    id: int
    created_at: datetime


class ReviewExample(ReviewContent):
    code: str
    files: list[File]


class ReviewDetail(ReviewOut):
    context: Coverage | None = None
    code: str
    files: list[File]


class ReviewCreated(ReviewDetail):
    fallback_reason: str | None = Field(default=None, exclude_if=lambda reason: reason is None)


class ReviewStats(BaseModel):
    total_reviews: int
    average_score: float
    issues_by_category: dict[str, int]
    issues_by_severity: dict[str, int]
    reviews_over_time: list[dict]
