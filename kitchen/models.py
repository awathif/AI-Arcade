from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class OutputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PantryReport(OutputModel):
    usable: list[str] = Field(default_factory=list, max_length=12)
    rejected: list[str] = Field(default_factory=list, max_length=100)


class Ingredient(OutputModel):
    name: str = Field(min_length=1, max_length=64)
    amount: str = Field(min_length=1, max_length=40)


class Recipe(OutputModel):
    title: str = Field(min_length=1, max_length=100)
    ingredients: list[Ingredient] = Field(min_length=1, max_length=20)
    steps: list[str] = Field(min_length=1, max_length=12)

    @field_validator("ingredients", mode="before")
    @classmethod
    def accept_legacy_names(cls, value):
        if isinstance(value, list):
            return [
                {"name": item, "amount": "As needed"} if isinstance(item, str) else item
                for item in value
            ]
        return value


class Nutrition(OutputModel):
    calories_per_serving: int = Field(ge=0, le=5000)
    tip: str = Field(min_length=1, max_length=300)
    allergy_notes: list[str] = Field(default_factory=list, max_length=20)


class Verdict(OutputModel):
    score: int = Field(ge=1, le=10, strict=True)
    comment: str = Field(min_length=1, max_length=300)
    improvement: str = Field(min_length=1, max_length=300)
