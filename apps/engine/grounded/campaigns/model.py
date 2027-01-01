"""What a campaign, a post and a paid plan may contain. Everything saved passes through these checks."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator

from grounded.production.document import Brand, Id, Line, Short, Strict

from .presets import DATA

Currency = Literal["USD", "GBP", "EUR", "CAD", "AUD", "NZD", "ZAR", "NGN"]  # all have two decimal places
Money = Annotated[Decimal, Field(gt=0, le=1_000_000, decimal_places=2)]
Text = Annotated[str, StringConstraints(max_length=10_000)]
Url = Annotated[str, StringConstraints(max_length=2000)]
Need = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Tag = Annotated[str, StringConstraints(pattern=r"^#\w{1,100}$")]
Format = Literal["product_demo", "creator_style", "faceless_explainer", "animated_launch", "tutorial", "promotion", "testimonial"]


class Proof(Strict):
    say: Need
    source: Need
    label: Short = ""
    show: Annotated[str, StringConstraints(max_length=20)] = ""


class Testimonial(Strict):
    person: Need
    quote: Need
    permission_on: date
    allowed_use: Need
    evidence: Need


class LandingCheck(Strict):
    url: Url
    opens: bool
    matches: bool
    mobile: bool
    by: Need
    on: date


class Budget(Strict):
    currency: Currency = "USD"
    total: Annotated[Decimal, Field(ge=0, le=1_000_000, decimal_places=2)] = Decimal("0")


class Campaign(Strict):
    schema_: Literal[1] = Field(default=1, alias="schema")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    brand: Brand
    product: Short = ""
    goal: Literal["awareness", "traffic", "engagement", "leads", "sales"]
    format: Format = "animated_launch"
    audience: Short = ""
    pain: Line = ""
    promise: Line = ""
    offer: Short = ""
    offer_ends: date | None = None
    geography: list[Short] = Field(default_factory=list, max_length=60)
    platforms: list[str] = Field(min_length=1, max_length=20)
    budget: Budget = Field(default_factory=Budget)
    proof: list[Proof] = Field(default_factory=list, max_length=20)
    testimonials: list[Testimonial] = Field(default_factory=list, max_length=20)
    landing_page: Url = ""
    landing_check: LandingCheck | None = None
    cta: Annotated[str, StringConstraints(max_length=40)] = ""
    starts: date
    ends: date
    timezone: Annotated[str, StringConstraints(min_length=1, max_length=60)]
    asset_id: Id | None = None
    clip_id: Id | None = None

    @field_validator("platforms")
    @classmethod
    def known(cls, v: list[str]) -> list[str]:
        for p in v:
            if p not in DATA["presets"]:
                raise ValueError(f"{p} is not a platform preset")
        return list(dict.fromkeys(v))

    @model_validator(mode="after")
    def sensible(self) -> "Campaign":
        if self.ends < self.starts:
            raise ValueError("the campaign ends before it starts")
        if self.format == "promotion" and not self.offer:
            raise ValueError("a promotion needs an offer")
        return self


class Account(Strict):
    handle: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    connected_id: Annotated[str, StringConstraints(max_length=60)] | None = None


class When(Strict):
    local: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d$")]
    timezone: Annotated[str, StringConstraints(min_length=1, max_length=60)]
    which: Literal["earlier", "later"] | None = None


class Paid(Strict):
    """A plan to buy distribution. Nothing in this package can activate it."""
    currency: Currency
    daily_cap: Money | None = None
    lifetime_cap: Money | None = None
    starts: date
    ends: date
    audience: Need
    special_categories: list[Literal["HOUSING", "EMPLOYMENT", "CREDIT", "ISSUES_ELECTIONS_POLITICS"]] = Field(default_factory=list)

    @model_validator(mode="after")
    def one_cap(self) -> "Paid":
        if (self.daily_cap is None) == (self.lifetime_cap is None):
            raise ValueError("set a daily cap or a lifetime cap, not both")
        if self.ends < self.starts:
            raise ValueError("the paid dates end before they start")
        return self

    def exposure(self) -> Decimal:
        if self.lifetime_cap is not None:
            return self.lifetime_cap
        return (self.daily_cap or Decimal(0)) * ((self.ends - self.starts).days + 1)


class SignOff(Strict):
    by: Need
    note: Need


class Post(Strict):
    preset: str
    variant_id: Annotated[str, StringConstraints(max_length=40)] = ""
    export_id: Annotated[str, StringConstraints(max_length=60)] | None = None
    folder: Short = ""
    title: Short = ""
    caption: Text = ""
    hashtags: list[Tag] = Field(default_factory=list, max_length=60)
    alt_text: Annotated[str, StringConstraints(max_length=2000)] = ""
    link: Url = ""
    cover_at: float | None = Field(default=None, ge=0, le=3600)
    share_to_feed: bool = True
    account: Account = Field(default_factory=Account)
    when: When | None = None
    audience: Short = "Everyone who can see this account"
    paid: Paid | None = None
    reviews: dict[Literal["legal", "health", "security"], SignOff] = Field(default_factory=dict)

    @field_validator("preset")
    @classmethod
    def known(cls, v: str) -> str:
        if v not in DATA["presets"]:
            raise ValueError("choose a platform preset from the list")
        return v


def clean(model: type[Strict], raw: dict[str, Any]) -> dict[str, Any]:
    return model.model_validate(raw).model_dump(mode="json", by_alias=True)
