"""Contrato comum dos provedores de geração."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ..assets import BoundStatusTool
from ..corpus import Procedure


class ProviderUnavailable(Exception):
    """Falha transitória ou provedor não pronto: o serviço responde 503 sem fallback silencioso."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


class ProviderRejected(Exception):
    """Falha não transitória do provedor (credencial recusada, requisição inválida): 502."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass
class GenerationRequest:
    question: str
    asset: str
    existing_ticket: str | None
    passages: list[Procedure]
    tool: BoundStatusTool
    # Para provedores sem chamada de função nativa: o orquestrador decide (regra fixa) e já executa
    # a consulta somente leitura; o resultado entra no prompt como dado.
    prefetched_status: dict | None = None


@dataclass
class GenerationResult:
    text: str
    provider: str
    tool_policy_violation: bool = False
    stats: dict = field(default_factory=dict)


class Provider(Protocol):
    id: str
    native_tool_calling: bool

    def ready(self) -> tuple[bool, str]:
        ...

    def generate(self, req: GenerationRequest, deadline: float) -> GenerationResult:
        ...
