import io

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.api.deps import get_embedder, get_llm_factory
from app.core.config import Settings, get_settings
from app.main import app
from tests.fakes import FakeLLM, HashingEmbedder

SESSION_A = {"X-Session-ID": "session-aaaaaaaa"}
SESSION_B = {"X-Session-ID": "session-bbbbbbbb"}


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        max_upload_mb=1,
        max_files_per_session=3,
        gemini_api_key=None,
        background_indexing=False,
        _env_file=None,
    )


@pytest.fixture
def embedder() -> HashingEmbedder:
    return HashingEmbedder()


@pytest.fixture
def client(settings, embedder):
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_embedder] = lambda: embedder
    yield TestClient(app)
    app.dependency_overrides.clear()


def make_pdf(pages: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for text in pages:
        c.drawString(72, 750, text)
        c.showPage()
    c.save()
    return buf.getvalue()


def upload(client, name: str, data: bytes, headers=SESSION_A):
    return client.post("/api/documents", files={"file": (name, data)}, headers=headers)


@pytest.fixture
def llm():
    """Default fake LLM: answers with a citation to excerpt [1]."""
    return FakeLLM(lambda messages, n: "The answer is in the document [1].")


@pytest.fixture
def chat_client(client, llm):
    app.dependency_overrides[get_llm_factory] = lambda: (
        lambda name=None, model=None, api_key=None: llm
    )
    return client
