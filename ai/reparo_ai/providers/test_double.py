"""Test double determinístico — só para testes de contrato/E2E, nunca o padrão.

Exige REPARO_PROVIDER=test-double e REPARO_ALLOW_TEST_DOUBLE=1. Identifica-se como
`test-double:deterministic` em `provider` e prefixa o texto com "[test-double]". Não mede qualidade
de geração: apenas copia a primeira frase da fonte mais bem ranqueada.

`fail_first=N` faz as N primeiras gerações responderem 503 (falha transitória controlada) para
exercitar a retentativa limitada do gateway.
"""
from __future__ import annotations

import re
import threading

from .base import GenerationRequest, GenerationResult, ProviderUnavailable

_SENTENCE = re.compile(r"(?<=[.!?])\s+")


class DeterministicTestDouble:
    id = "test-double:deterministic"
    native_tool_calling = False

    def __init__(self, fail_first: int = 0):
        self._remaining_failures = fail_first
        self._lock = threading.Lock()
        self.calls = 0

    def load(self) -> None:
        return None

    def ready(self) -> tuple[bool, str]:
        return True, "test-double (sem modelo)"

    def generate(self, req: GenerationRequest, deadline: float) -> GenerationResult:
        with self._lock:
            self.calls += 1
            if self._remaining_failures > 0:
                self._remaining_failures -= 1
                raise ProviderUnavailable("injected_transient_failure", "falha injetada pelo test double")
        top = req.passages[0]
        first = _SENTENCE.split(top.text.strip())[0]
        text = f"[test-double] Conforme [{top.id}] (versão {top.version}): {first}"
        if req.prefetched_status is not None:
            text += f" Status atual de {req.asset}: {req.prefetched_status['status']}."
        if req.existing_ticket:
            text += f" Atendimento existente: {req.existing_ticket}."
        return GenerationResult(text, self.id, stats={"calls": self.calls})
