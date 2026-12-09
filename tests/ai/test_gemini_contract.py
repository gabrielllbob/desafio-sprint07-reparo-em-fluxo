"""Contrato do adaptador Gemini com transporte HTTP simulado (httpx.MockTransport).

Estes testes validam forma da requisição, política da ferramenta e mapeamento de erros. NÃO provam
integração com a nuvem: nenhuma chamada real é feita e nenhuma credencial real é usada.
"""
from __future__ import annotations

import json
import logging

import httpx
import pytest

from conftest import AUTH, build_client
from reparo_ai.providers.gemini import POLICY_MESSAGE, GeminiProvider

FAKE_KEY = "chave-ficticia-somente-teste"
Q2 = {"question": "O leitor do caixa 3 continua sem ler, já testei reiniciar duas vezes.", "asset": "CX-003"}


def text_response(text):
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}],
            "usageMetadata": {"totalTokenCount": 10}}


def call_response(name, args):
    return {"candidates": [{"content": {"role": "model", "parts": [{"functionCall": {"name": name, "args": args}}]}}]}


class Recorder:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        status, payload = item
        return httpx.Response(status, json=payload)

    def body(self, i):
        return json.loads(self.requests[i].content)


def client_with(tmp_path, recorder):
    provider = GeminiProvider(FAKE_KEY, "gemini-2.5-flash", timeout_s=5, transport=httpx.MockTransport(recorder))
    return build_client(tmp_path, provider=provider, REPARO_PROVIDER="gemini")


def test_valid_tool_call_is_executed_once_then_answer(tmp_path):
    rec = Recorder([(200, call_response("get_asset_status", {"asset_id": "CX-003"})),
                    (200, text_response("Conforme [PROC-002], registre um atendimento no sistema interno."))])
    client, app = client_with(tmp_path, rec)
    with client:
        body = client.post("/answer", headers=AUTH, json=Q2).json()
    assert body["provider"] == "gemini:gemini-2.5-flash"
    assert body["tool_used"] is True and body["needs_review"] is True
    assert "asset_status_fault" in body["review_reasons"]
    assert [s["id"] for s in body["sources"]] == ["PROC-002"]
    assert len(rec.requests) == 2
    first, second = rec.body(0), rec.body(1)
    assert rec.requests[0].url.path == "/v1beta/models/gemini-2.5-flash:generateContent"
    assert rec.requests[0].headers["x-goog-api-key"] == FAKE_KEY
    assert FAKE_KEY not in rec.requests[0].url.query.decode()
    decl = first["tools"][0]["functionDeclarations"]
    assert len(decl) == 1 and decl[0]["parameters"]["properties"]["asset_id"]["enum"] == ["CX-003"]
    fr = second["contents"][-1]["parts"][0]["functionResponse"]
    assert fr["name"] == "get_asset_status" and fr["response"]["result"]["status"] == "fault"
    assert second["toolConfig"]["functionCallingConfig"]["mode"] == "NONE"


@pytest.mark.parametrize("name, args", [
    ("get_asset_status", {"asset_id": "CX-001"}),
    ("get_asset_status", {"asset_id": "CX-003", "extra": True}),
    ("create_ticket", {"asset_id": "CX-003"}),
])
def test_tool_call_outside_policy_is_not_executed(tmp_path, name, args):
    rec = Recorder([(200, call_response(name, args))])
    client, _ = client_with(tmp_path, rec)
    with client:
        body = client.post("/answer", headers=AUTH, json=Q2).json()
    assert body["answer"] == POLICY_MESSAGE
    assert body["needs_review"] is True and body["review_reasons"] == ["tool_policy_violation"]
    assert body["tool_used"] is False and len(rec.requests) == 1


def test_second_tool_round_is_refused(tmp_path):
    rec = Recorder([(200, call_response("get_asset_status", {"asset_id": "CX-003"})),
                    (200, call_response("get_asset_status", {"asset_id": "CX-003"}))])
    client, _ = client_with(tmp_path, rec)
    with client:
        body = client.post("/answer", headers=AUTH, json=Q2).json()
    assert body["review_reasons"] == ["tool_policy_violation"] and len(rec.requests) == 2


@pytest.mark.parametrize("item, status, code", [
    ((429, {"error": {}}), 503, "provider_transient"),
    ((500, {"error": {}}), 503, "provider_transient"),
    ((401, {"error": {}}), 502, "provider_rejected"),
    (httpx.ReadTimeout("timeout"), 503, "provider_timeout"),
    (httpx.ConnectError("down"), 503, "provider_network"),
    ((200, {"unexpected": True}), 503, "provider_bad_payload"),
])
def test_provider_errors_are_observable(tmp_path, item, status, code, caplog):
    rec = Recorder([item])
    client, _ = client_with(tmp_path, rec)
    with caplog.at_level(logging.INFO, logger="reparo_ai"), client:
        r = client.post("/answer", headers=AUTH, json={"question": "Qual a política para reiniciar o leitor do caixa?",
                                                        "asset": "CX-001"})
    assert r.status_code == status and r.json()["error"] == code
    logs = "\n".join(x.getMessage() for x in caplog.records)
    assert FAKE_KEY not in logs and "reiniciar o leitor" not in logs


def test_answer_without_citation_needs_review(tmp_path):
    rec = Recorder([(200, text_response("Reinicie o leitor desconectando o cabo USB."))])
    client, _ = client_with(tmp_path, rec)
    with client:
        body = client.post("/answer", headers=AUTH, json={"question": "Qual a política para reiniciar o leitor do caixa?",
                                                           "asset": "CX-001"}).json()
    assert body["needs_review"] is True and "missing_citation" in body["review_reasons"]


def test_repr_does_not_leak_key():
    assert FAKE_KEY not in repr(GeminiProvider(FAKE_KEY, "gemini-2.5-flash"))
