"""Structured-extraction schema (what the local LLM must return for each text chunk).

Optional values are modelled as empty strings / 0 rather than null, because constrained-decoding
backends handle plain types more reliably than anyOf-with-null.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CATEGORIES = ("diagnostics", "maintenance", "repair", "mods", "reference")
# Most facts one extraction may return. The 9B sometimes loops, repeating one fact until the reply hits
# max_output_tokens and the JSON is cut off (chunks 947, 977 and 1015, 2026-10-25). Sent as `maxItems`, a server that
# enforces the schema (LM Studio does) must close the list instead. The most real facts seen in one chunk was 27.
MAX_FACTS = 30
Category = Literal["diagnostics", "maintenance", "repair", "mods", "reference"]
FactKind = Literal["procedure", "diagnosis", "spec", "experience", "opinion", ""]


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Part(_M):
    name: str
    part_number: str = ""
    notes: str = ""
    evidence: str = ""


class SpecMapping(_M):
    component: str
    measure: str
    variant: str


class Spec(_M):
    item: str
    value: str
    unit: str = ""
    safety_critical: bool = False
    evidence: str = ""
    mapping: SpecMapping | None = None


class Dtc(_M):
    code: str
    description: str = ""
    causes: list[str] = Field(default_factory=list)
    tests: list[str] = Field(default_factory=list)
    fix: str = ""


class Outcome(_M):
    status: Literal["worked", "failed", "unknown"]
    duration: str = ""


class Fact(_M):
    category: Category
    topic: str
    title: str = Field(description="Short specific headline (5-12 words) naming what this fact is or does; never empty")
    summary: str = Field(default="", description="One or two sentences, own words: what the job is and when to do it")
    years: list[int] = Field(default_factory=list)
    year_ranges: list[str] = Field(default_factory=list)   # set by grounding.sort_applicability, never by the model
    trims: list[str] = Field(default_factory=list)
    engines: list[str] = Field(default_factory=list)
    drivetrain: list[str] = Field(default_factory=list)
    shared_platform: list[Literal["Frontier", "Titan"]] = Field(default_factory=list)
    difficulty: int = 0
    est_time: str = ""
    symptoms: list[str] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list, description="Every step the text gives, in order, one action each, short imperative sentences in your own words")
    tools: list[str] = Field(default_factory=list)
    parts: list[Part] = Field(default_factory=list)
    specs: list[Spec] = Field(default_factory=list)
    tips: list[str] = Field(default_factory=list)
    mistakes: list[str] = Field(default_factory=list)
    dtcs: list[Dtc] = Field(default_factory=list)
    diagram_links: list[str] = Field(default_factory=list)
    kind: FactKind = ""
    conditions: list[str] = Field(default_factory=list)
    outcome: Outcome | None = None
    posts: list[int] = Field(default_factory=list)
    extraction_version: int = 1

    @model_validator(mode="before")
    @classmethod
    def _fallback_title(cls, data: Any) -> Any:
        # Some local models omit the required title even when prompted; derive one from topic so a single
        # omission does not fail the whole chunk. Nothing downstream relies on the exact wording of title.
        if isinstance(data, dict):
            t = data.get("title")
            if not (isinstance(t, str) and t.strip()):
                topic = data.get("topic")
                data["title"] = topic.strip() if isinstance(topic, str) and topic.strip() else "General"
        return data

    @field_validator("difficulty", mode="before")
    @classmethod
    def _clamp_difficulty(cls, v: Any) -> int:
        try:
            n = int(v)
        except (TypeError, ValueError):
            return 0
        return max(0, min(5, n))

    @field_validator("years", mode="before")
    @classmethod
    def _years(cls, v: Any) -> list[int]:
        out: list[int] = []
        for item in v or []:
            try:
                n = int(item)
            except (TypeError, ValueError):
                continue
            if 1990 <= n <= 2030 and n not in out:
                out.append(n)
        return sorted(out)


class Extraction(_M):
    relevant: bool = True
    facts: list[Fact] = Field(default_factory=list)


def remove_blank_items(data: Any) -> Any:
    """Clean model responses without shifting stored claim indices when old facts are loaded."""
    if isinstance(data, dict):
        return {key: remove_blank_items(value) for key, value in data.items()}
    if isinstance(data, list):
        return [remove_blank_items(value) for value in data if not isinstance(value, str) or value.strip()]
    return data


def inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Resolve $ref/$defs so grammar-based backends (llama.cpp, Ollama) get a flat schema."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].rsplit("/", 1)[-1]
                return walk(defs[name])
            return {k: ({name: walk(prop) for name, prop in v.items()} if k == "properties" else walk(v))
                    for k, v in node.items() if k not in ("$defs", "title", "default")}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


def extraction_schema(version: int = 1, titles: list[str] | None = None) -> dict[str, Any]:
    """The reply schema. With `titles`, a v2 record can only be filed under one of them or "none of these"."""
    schema = inline_refs(Extraction.model_json_schema())
    facts = schema["properties"]["facts"]
    facts["maxItems"] = MAX_FACTS
    item = facts["items"]
    item["properties"].pop("extraction_version")
    item["properties"].pop("year_ranges")
    if version == 1:
        for field in ("kind", "posts", "conditions", "outcome"):
            item["properties"].pop(field)
        return schema
    item["properties"].pop("title")
    item["properties"]["kind"]["enum"].remove("")
    # constrained decoding writes fields in this order, so a record is described before a page is chosen for it
    first = ("posts", "kind", "summary", "topic", "category")
    item["properties"] = {name: item["properties"][name] for name in (*first, *(p for p in item["properties"] if p not in first))}
    item["required"] = list(first)
    if titles:
        item["properties"]["topic"]["enum"] = [*titles, "none of these"]
    return schema
