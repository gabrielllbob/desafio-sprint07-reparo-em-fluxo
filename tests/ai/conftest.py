"""Fixtures dos testes do serviço de IA. Nenhum teste chama rede externa."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[2]
AI_DIR = PROJECT / "ai"
KNOWLEDGE = PROJECT / "knowledge"
BATCH_V0 = KNOWLEDGE / "batches" / "catalogo-2026.12.0.json"
BATCH_V1 = KNOWLEDGE / "batches" / "catalogo-2026.12.1.json"
INVALID_DIR = KNOWLEDGE / "batches" / "invalidos"
TOKEN = "teste-token-interno-0123456789"

if str(AI_DIR) not in sys.path:
    sys.path.insert(0, str(AI_DIR))

from reparo_ai.settings import load_settings  # noqa: E402


def make_settings(tmp_path: Path, **env):
    base = {
        "REPARO_INTERNAL_TOKEN": TOKEN,
        "REPARO_AI_DB": str(tmp_path / "ai.db"),
        "REPARO_ASSETS": str(KNOWLEDGE / "assets.json"),
        "REPARO_PROVIDER": "test-double",
        "REPARO_ALLOW_TEST_DOUBLE": "1",
    }
    base.update({k: str(v) for k, v in env.items()})
    return load_settings(base)


@pytest.fixture
def catalog(tmp_path):
    from reparo_ai.corpus import Catalog

    cat = Catalog(tmp_path / "ai.db")
    cat.ingest_file(BATCH_V0)
    cat.ingest_file(BATCH_V1)
    return cat


@pytest.fixture
def registry():
    from reparo_ai.assets import AssetRegistry

    return AssetRegistry(KNOWLEDGE / "assets.json")


def build_client(tmp_path, provider=None, ingest=True, **env):
    from fastapi.testclient import TestClient

    from reparo_ai.corpus import Catalog
    from reparo_ai.main import create_app

    settings = make_settings(tmp_path, **env)
    if ingest:
        cat = Catalog(settings.db_path)
        cat.ingest_file(BATCH_V0)
        cat.ingest_file(BATCH_V1)
    app = create_app(settings, provider=provider, load_in_background=False)
    return TestClient(app), app


AUTH = {"X-Internal-Token": TOKEN}
