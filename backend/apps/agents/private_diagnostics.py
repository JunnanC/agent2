"""Opt-in private AI evidence files, never an API or ordinary application log."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from django.conf import settings


def record_private_ai_diagnostic(kind: str, evidence: dict[str, Any]) -> None:
    # Operators must explicitly provide a directory with restricted OS access.
    # Disabled by default; no model input, candidate or credential goes to logs.
    directory = getattr(settings, "PRIVATE_AI_DIAGNOSTICS_DIR", "")
    if not directory:
        return
    try:
        target = Path(directory) / f"{kind}-{uuid4().hex}.json"
        payload = json.dumps(
            {"recorded_at": datetime.now(UTC).isoformat(), **evidence},
            ensure_ascii=False, default=str,
        ).encode("utf-8")
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
    except (OSError, TypeError, ValueError):
        # Diagnostic storage must never turn a rejection into exposed output,
        # or change the result of a business request.
        return


def provider_failure_category(error: Exception) -> str:
    """Classify typed evidence only; never parse/log exception text or credentials."""
    from openai import (
        APIConnectionError,
        APITimeoutError,
        AuthenticationError,
        NotFoundError,
        PermissionDeniedError,
    )
    from pydantic import ValidationError

    from .rubric_agent import RubricAgentConfigurationError

    if isinstance(error, RubricAgentConfigurationError):
        return "CONFIGURATION_MISSING"
    if isinstance(error, AuthenticationError):
        return "PROVIDER_AUTHENTICATION"
    if isinstance(error, PermissionDeniedError):
        return "PROVIDER_PERMISSION"
    if isinstance(error, NotFoundError):
        return "PROVIDER_ROUTE_NOT_FOUND"
    if isinstance(error, APITimeoutError):
        return "PROVIDER_TIMEOUT"
    if isinstance(error, APIConnectionError):
        return "PROVIDER_CONNECTION"
    if isinstance(error, (ValidationError, ValueError)):
        return "MODEL_RESPONSE_INVALID"
    return "MODEL_CALL_OR_RESPONSE_FAILED"
