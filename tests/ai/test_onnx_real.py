"""Inferência local real (opcional, lenta): REPARO_RUN_MODEL_TESTS=1 e pesos em ai/.models.

Prova que o caminho padrão executa o modelo ONNX de verdade; não mede qualidade (ver ai/eval).
"""
from __future__ import annotations

import os

import pytest

from conftest import AI_DIR, AUTH, build_client

MODEL_DIR = AI_DIR / ".models" / "qwen2.5-0.5b-instruct-onnx-q4"
pytestmark = pytest.mark.skipif(
    os.environ.get("REPARO_RUN_MODEL_TESTS") != "1" or not (MODEL_DIR / "model_q4.onnx").is_file(),
    reason="defina REPARO_RUN_MODEL_TESTS=1 e baixe os pesos (python -m reparo_ai.weights fetch)",
)


def test_real_onnx_answer_end_to_end(tmp_path):
    client, app = build_client(tmp_path, REPARO_PROVIDER="onnx", REPARO_ONNX_DIR=str(MODEL_DIR),
                               REPARO_GENERATION_TIMEOUT_S=300, REPARO_MAX_NEW_TOKENS=64)
    with client:
        health = client.get("/health").json()
        r = client.post("/answer", headers=AUTH,
                        json={"question": "Qual a política para reiniciar o leitor do caixa?", "asset": "CX-001"})
    assert health["status"] == "ok" and health["provider"].startswith("onnx-local:qwen2.5-0.5b")
    body = r.json()
    assert r.status_code == 200, body
    assert body["provider"] == health["provider"]
    prefix = "Segundo o procedimento [PROC-001] (v1.1): "
    assert body["answer"].startswith(prefix) and len(body["answer"]) > len(prefix) + 5
    assert body["sources"][0]["id"] == "PROC-001"


def test_generation_timeout_is_503(tmp_path):
    client, _ = build_client(tmp_path, REPARO_PROVIDER="onnx", REPARO_ONNX_DIR=str(MODEL_DIR),
                             REPARO_GENERATION_TIMEOUT_S=1)
    with client:
        r = client.post("/answer", headers=AUTH,
                        json={"question": "Qual a política para reiniciar o leitor do caixa?", "asset": "CX-001"})
    assert r.status_code == 503 and r.json()["error"] == "model_timeout"
