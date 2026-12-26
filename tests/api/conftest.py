import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.fixtures import generate


@pytest.fixture(scope="session")
def fixtures() -> Path:
    """Regenerate every fixture once per test session, so tests never depend on stale files."""
    generate.main()
    return generate.OUT


@pytest.fixture
def expected(fixtures):
    return lambda name: json.loads((fixtures / f"{name}.expected.json").read_text(encoding="utf-8"))


@pytest.fixture
def client():
    from app.main import app
    return TestClient(app, base_url="http://127.0.0.1")  # the guard only answers local host names
