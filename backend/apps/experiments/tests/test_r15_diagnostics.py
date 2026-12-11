"""Local diagnostics and privacy gates; no live provider/production assertions."""

import json
from typing import Any, cast
from unittest.mock import patch

import httpx
import pytest
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from openai import APIConnectionError, APITimeoutError, AuthenticationError, NotFoundError

from apps.agents.lab_agent import AnswerExplanation
from apps.agents.private_diagnostics import provider_failure_category
from apps.agents.rubric_agent import RubricAgentConfigurationError
from apps.core.errors import StateConflict
from apps.experiments.assessment_explanations import explain_question

from . import test_direct_experiment as fixtures


class R15ExplanationDiagnosticsTests(TestCase):
    setUp = fixtures.TestDirectExperiment.setUp
    _login = fixtures.TestDirectExperiment._login
    make_publication = fixtures.TestDirectExperiment.make_publication

    def test_gate_before_cache_and_model_then_new_call_and_cache_are_distinct(self) -> None:
        import tempfile
        from pathlib import Path

        publication = self.make_publication()
        task = publication.tasks.get()
        question = publication.chapter_snapshots.get().task_snapshots.get()
        cache.clear()
        with (
            tempfile.TemporaryDirectory() as directory,
            override_settings(PRIVATE_AI_DIAGNOSTICS_DIR=directory),
            patch("apps.experiments.assessment_explanations.structured_lab_response") as model,
        ):
            with pytest.raises(StateConflict):
                explain_question(task, question, kind="CHOICE")
            assert not list(Path(directory).iterdir())
            model.assert_not_called()
            task.publication.grades_published_at = timezone.now()
            model.return_value = AnswerExplanation(
                reason="released-only explanation", next_step="review"
            )
            first = explain_question(task, question, kind="CHOICE")
            second = explain_question(task, question, kind="CHOICE")
            assert first == second and model.call_count == 1
            records = [json.loads(p.read_text("utf-8")) for p in Path(directory).iterdir()]
            assert sorted(r["event"] for r in records) == [
                "CACHE_HIT",
                "CACHE_MISS",
                "MODEL_STARTED",
                "MODEL_SUCCEEDED",
            ]
            assert "released-only explanation" not in json.dumps(records)
            task.publication.grades_published_at = None
            with pytest.raises(StateConflict):
                explain_question(task, question, kind="CHOICE")
            assert model.call_count == 1
            assert len(list(Path(directory).iterdir())) == 4

    def test_explicit_provider_auth_evidence_is_private_and_never_prints_body(self) -> None:
        import tempfile
        from pathlib import Path

        publication = self.make_publication()
        task = publication.tasks.get()
        task.publication.grades_published_at = timezone.now()
        question = publication.chapter_snapshots.get().task_snapshots.get()
        cache.clear()
        request = httpx.Request("POST", "https://provider.example/chat/completions")
        error = AuthenticationError(
            "sensitive-test-sentinel",
            response=cast(Any, httpx.Response(401, request=request)),
            body={"detail": "sensitive-test-sentinel"},
        )
        with (
            tempfile.TemporaryDirectory() as directory,
            override_settings(PRIVATE_AI_DIAGNOSTICS_DIR=directory),
            patch(
                "apps.experiments.assessment_explanations.structured_lab_response",
                side_effect=error,
            ),
        ):
            with pytest.raises(StateConflict) as result:
                explain_question(task, question, kind="CHOICE")
            records = [json.loads(p.read_text("utf-8")) for p in Path(directory).iterdir()]
            assert any(r.get("failure_category") == "PROVIDER_AUTHENTICATION" for r in records)
            assert "sensitive-test-sentinel" not in json.dumps(records)
            assert "sensitive-test-sentinel" not in str(result.value)


def test_typed_failures_do_not_infer_credentials_from_timeout_or_response_failure() -> None:
    request = httpx.Request("POST", "https://provider.example/chat/completions")
    for error, expected in [
        (RubricAgentConfigurationError("missing"), "CONFIGURATION_MISSING"),
        (APITimeoutError(request=cast(Any, request)), "PROVIDER_TIMEOUT"),
        (APIConnectionError(request=cast(Any, request)), "PROVIDER_CONNECTION"),
        (
            NotFoundError(
                "not found", response=cast(Any, httpx.Response(404, request=request)), body={}
            ),
            "PROVIDER_ROUTE_NOT_FOUND",
        ),
        (ValueError("invalid schema"), "MODEL_RESPONSE_INVALID"),
        (RuntimeError("unknown"), "MODEL_CALL_OR_RESPONSE_FAILED"),
    ]:
        assert provider_failure_category(error) == expected
