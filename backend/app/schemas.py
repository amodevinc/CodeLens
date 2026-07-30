from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field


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
    code: str = Field(min_length=1, max_length=20000)
    language: str = "python"


class Issue(BaseModel):
    category: str
    severity: str  # "low" | "medium" | "high"
    line: int | None = None
    message: str


class ReviewOut(BaseModel):
    id: int
    language: str
    summary: str
    issues: list[Issue]
    score: float
    source: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReviewStats(BaseModel):
    total_reviews: int
    average_score: float
    issues_by_category: dict[str, int]
    issues_by_severity: dict[str, int]
    reviews_over_time: list[dict]
