"""Adaptador REST real para a API Gemini (generateContent) com chamada de função restrita.

Estado: adaptador DISPONÍVEL, não exercitado contra a nuvem neste repositório. Só é usado quando
REPARO_PROVIDER=gemini e GEMINI_API_KEY estiver definido pelo usuário; sem chave, o serviço fica
"degraded" e /answer responde 503 provider_not_configured — nunca cai para outro provedor.

Política da ferramenta:
- uma única função declarada, `get_asset_status`, cujo único argumento é um enum com o equipamento
  do atendimento; o servidor revalida nome e argumentos antes de executar (somente leitura);
- no máximo 1 rodada de ferramenta e 2 requisições HTTP por atendimento, cada uma com timeout;
- argumentos fora da política não são executados: a resposta é descartada e marcada para revisão.
A chave vai apenas no cabeçalho x-goog-api-key e nunca é registrada em log.
"""
from __future__ import annotations

import time

import httpx

from ..assets import ToolPolicyViolation
from ..prompting import SYSTEM_PROMPT, user_message
from .base import GenerationRequest, GenerationResult, ProviderRejected, ProviderUnavailable

BASE_URL = "https://generativelanguage.googleapis.com"
TRANSIENT_STATUS = {408, 429, 500, 502, 503, 504}
POLICY_MESSAGE = "Resposta do provedor descartada: chamada de ferramenta fora da política. Encaminhado para revisão."


class GeminiProvider:
    native_tool_calling = True

    def __init__(self, api_key: str | None, model: str, timeout_s: float = 20.0,
                 transport: httpx.BaseTransport | None = None):
        self._api_key = api_key
        self.model = model
        self.timeout_s = timeout_s
        self.id = f"gemini:{model}"
        self._client = httpx.Client(base_url=BASE_URL, transport=transport, timeout=httpx.Timeout(timeout_s))
        self.http_calls = 0

    def __repr__(self) -> str:  # nunca expor a chave
        return f"GeminiProvider(model={self.model!r}, configured={bool(self._api_key)})"

    def load(self) -> None:
        return None

    def ready(self) -> tuple[bool, str]:
        if not self._api_key:
            return False, "provider_not_configured: GEMINI_API_KEY ausente"
        return True, "configured (não verificado até a primeira chamada)"

    def _post(self, body: dict, deadline: float) -> dict:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProviderUnavailable("provider_timeout", "prazo esgotado antes da chamada")
        self.http_calls += 1
        try:
            resp = self._client.post(
                f"/v1beta/models/{self.model}:generateContent",
                json=body,
                headers={"x-goog-api-key": self._api_key or "", "content-type": "application/json"},
                timeout=httpx.Timeout(min(self.timeout_s, remaining)),
            )
        except httpx.TimeoutException as exc:
            raise ProviderUnavailable("provider_timeout", type(exc).__name__) from None
        except httpx.TransportError as exc:
            raise ProviderUnavailable("provider_network", type(exc).__name__) from None
        if resp.status_code in TRANSIENT_STATUS:
            raise ProviderUnavailable("provider_transient", f"HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise ProviderRejected("provider_rejected", f"HTTP {resp.status_code}")
        try:
            return resp.json()
        except ValueError:
            raise ProviderUnavailable("provider_bad_payload", "JSON inválido") from None

    @staticmethod
    def _parts(payload: dict) -> tuple[dict, list[dict]]:
        try:
            content = payload["candidates"][0]["content"]
            return content, list(content.get("parts", []))
        except (KeyError, IndexError, TypeError):
            raise ProviderUnavailable("provider_bad_payload", "resposta sem candidates/content") from None

    def generate(self, req: GenerationRequest, deadline: float) -> GenerationResult:
        if not self._api_key:
            raise ProviderUnavailable("provider_not_configured", "GEMINI_API_KEY ausente")
        user = user_message(req.question, req.asset, req.passages, None, req.existing_ticket)
        contents = [{"role": "user", "parts": [{"text": user}]}]
        body = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT + " Consulte o status do equipamento "
                                             "somente se a pergunta relatar falha ou defeito."}]},
            "contents": contents,
            "tools": [{"functionDeclarations": [req.tool.declaration()]}],
            "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 512},
        }
        payload = self._post(body, deadline)
        content, parts = self._parts(payload)
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if calls:
            if len(calls) > 1:
                return GenerationResult(POLICY_MESSAGE, self.id, tool_policy_violation=True,
                                        stats={"http_calls": self.http_calls, "reason": "multiple_calls"})
            call = calls[0]
            try:
                result = req.tool.call(call.get("name", ""), call.get("args"))
            except ToolPolicyViolation as exc:
                return GenerationResult(POLICY_MESSAGE, self.id, tool_policy_violation=True,
                                        stats={"http_calls": self.http_calls, "reason": str(exc)})
            contents.append(content)  # devolve o turno do modelo como recebido
            contents.append({"role": "user", "parts": [{"functionResponse": {
                "name": call["name"], "response": {"result": result}}}]})
            body["toolConfig"] = {"functionCallingConfig": {"mode": "NONE"}}  # sem segunda rodada
            payload = self._post(body, deadline)
            content, parts = self._parts(payload)
            if any("functionCall" in p for p in parts):
                return GenerationResult(POLICY_MESSAGE, self.id, tool_policy_violation=True,
                                        stats={"http_calls": self.http_calls, "reason": "second_tool_round"})
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        if not text:
            raise ProviderUnavailable("provider_empty", "resposta sem texto")
        usage = payload.get("usageMetadata", {})
        return GenerationResult(text, self.id, stats={"http_calls": self.http_calls, "usage": usage})
