"""Session isolation: every client sends an opaque X-Session-ID; all data is scoped to it."""

import re
from typing import Annotated

from fastapi import Header

from app.core.errors import ValidationFailed

SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def get_session_id(
    x_session_id: Annotated[str | None, Header(alias="X-Session-ID")] = None,
) -> str:
    if not x_session_id or not SESSION_ID_RE.fullmatch(x_session_id):
        raise ValidationFailed(
            "Missing or invalid X-Session-ID header (8-64 chars: letters, digits, _ or -)."
        )
    return x_session_id
