from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field

T = TypeVar("T")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class Money(BaseModel):
    """A financial value with explicit semantics; amount=None means UNKNOWN (never zero)."""
    amount: Decimal | None
    currency: str | None
    classification: str = "actual"
    note: str | None = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserOut(ORM):
    id: str
    email: str
    full_name: str
    role: str
    is_active: bool


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = ""
    role: str
    password: str = Field(min_length=10, max_length=256)


class PermissionIn(BaseModel):
    user_id: str
    access_level: str = Field(pattern="^(read|write|lead)$")
    financial_access: bool = True
    restricted_document_access: bool = False


class PermissionOut(ORM):
    id: str
    user_id: str
    account_id: str
    access_level: str
    financial_access: bool
    restricted_document_access: bool


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    legal_name: str | None = None
    industry: str | None = None
    sub_industry: str | None = None
    headquarters: str | None = None
    website: str | None = None
    reporting_currency: str = Field(default="USD", min_length=3, max_length=3)
    description: str = ""
    is_synthetic: bool = False


class AccountPatch(BaseModel):
    legal_name: str | None = None
    sub_industry: str | None = None
    headquarters: str | None = None
    website: str | None = None
    description: str | None = None
    status: str | None = None


class AccountOut(ORM):
    id: str
    name: str
    legal_name: str | None
    industry_id: str | None
    sub_industry: str | None
    headquarters: str | None
    website: str | None
    reporting_currency: str
    description: str
    is_synthetic: bool
    status: str
    created_at: datetime


class BusinessUnitIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    unit_type: str = Field(default="business_unit", pattern="^(business_unit|horizontal_function|segment|subsidiary)$")
    parent_id: str | None = None
    description: str = ""
    aliases: list[str] = []
    geography: str | None = None


class BusinessUnitOut(ORM):
    id: str
    account_id: str
    parent_id: str | None
    name: str
    unit_type: str
    description: str
    aliases: list
    geography: str | None
    origin: str
    classification: str
    review_status: str


class GenericOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    data: Any = None


class DateRange(BaseModel):
    start: date | None = None
    end: date | None = None
