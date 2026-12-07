"""Structured drafting for experiment authors and report reviewers."""

import json
from decimal import Decimal
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .rubric_agent import structured_chat_model


class DraftChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_type: Literal["SINGLE_CHOICE", "MULTIPLE_CHOICE"]
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(max_length=5000)
    options: list[str] = Field(min_length=2, max_length=6)
    correct_indices: list[int] = Field(min_length=1, max_length=6)
    explanation: str = Field(max_length=5000)

    @model_validator(mode="after")
    def validate_answers(self) -> Self:
        if any(not option.strip() for option in self.options):
            raise ValueError("Options must not be blank")
        if (
            len(set(self.correct_indices)) != len(self.correct_indices)
            or any(index < 0 or index >= len(self.options) for index in self.correct_indices)
        ):
            raise ValueError("Correct indices must be unique and refer to existing options")
        if (
            self.task_type == "SINGLE_CHOICE" and len(self.correct_indices) != 1
            or self.task_type == "MULTIPLE_CHOICE" and len(self.correct_indices) < 2
        ):
            raise ValueError("Correct answer count must match the question type")
        return self


class DraftCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input: str = Field(max_length=4096)
    output: str = Field(max_length=4096)


class DraftProgramming(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(max_length=5000)
    explanation: str = Field(max_length=5000)
    starter_code: str = Field(max_length=5000)
    samples: list[DraftCase] = Field(min_length=1, max_length=3)
    hidden_cases: list[DraftCase] = Field(min_length=1, max_length=5)


class LabDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    guidance: str = Field(max_length=16000)
    report_requirements: str = Field(max_length=10000)
    questions: list[DraftChoice] = Field(default_factory=list, max_length=50)
    programming_questions: list[DraftProgramming] = Field(default_factory=list, max_length=50)


class ExplanationFile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    path: str = Field(min_length=1, max_length=256)
    content: str = Field(min_length=1, max_length=12000)


class AnswerExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=1400)
    next_step: str = Field(min_length=1, max_length=700)
    solution_files: list[ExplanationFile] = Field(default_factory=list, max_length=8)


class ProgrammingAnswerExplanation(AnswerExplanation):
    solution_files: list[ExplanationFile] = Field(min_length=1, max_length=8)


class ReportComment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paragraph: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=1000)


class WordReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    score: Decimal = Field(ge=0, le=999.99, decimal_places=2)
    feedback: str = Field(max_length=1000)
    comments: list[ReportComment] = Field(max_length=50)


def structured_lab_response[T: BaseModel](
    schema: type[T],
    *,
    system: str,
    data: dict[str, Any],
) -> T:
    from langchain.agents import create_agent
    from langchain.agents.structured_output import ToolStrategy

    agent = create_agent(
        model=structured_chat_model(),
        tools=[],
        system_prompt=system,
        response_format=ToolStrategy(schema),
    )
    result = agent.invoke({
        "messages": [
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ]
    })
    return schema.model_validate(result["structured_response"])
