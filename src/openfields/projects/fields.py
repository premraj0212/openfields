"""What a project extracts, and the JSON schema the model must follow."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

FieldType = Literal["text", "number", "date", "boolean", "list"]

_JSON_TYPES = {"text": "string", "number": "number", "date": "string", "boolean": "boolean"}


class FieldDef(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    type: FieldType = "text"
    description: str = Field(default="", max_length=1000)
    required: bool = False
    columns: list[FieldDef] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_columns(self) -> FieldDef:
        if self.type == "list":
            if not self.columns:
                raise ValueError("a list field needs at least one column")
            if any(c.type == "list" for c in self.columns):
                raise ValueError("a list cannot contain another list")
            unique_names(self.columns)
        elif self.columns:
            raise ValueError("only list fields can have columns")
        return self


def unique_names(fields: list[FieldDef]) -> list[FieldDef]:
    names = [f.name for f in fields]
    if len(names) != len(set(names)):
        raise ValueError("field names must be unique")
    return fields


def json_schema(fields: list[FieldDef], printed: bool = False) -> dict[str, Any]:
    """Schema of the result. With `printed`, numbers are strings: small models that must write a
    bare JSON number return null for "45,500", so they copy it and `parse_number` reads it."""

    def one(f: FieldDef) -> dict[str, Any]:
        if f.type == "list":
            return {"type": "array", "items": json_schema(f.columns, printed)}
        kind = "string" if printed and f.type == "number" else _JSON_TYPES[f.type]
        return {"type": [kind, "null"]}

    return {
        "type": "object",
        "properties": {f.name: one(f) for f in fields},
        "required": [f.name for f in fields],
        "additionalProperties": False,
    }


def empty_values(fields: list[FieldDef]) -> dict[str, Any]:
    return {f.name: [] if f.type == "list" else None for f in fields}
