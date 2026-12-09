"""Orquestração de uma resposta: recuperação → abstenção → ferramenta de leitura → geração → verificação.

Separação de responsabilidades:
- regras fixas (este módulo) decidem abstenção, contexto, consulta de status para provedores sem
  chamada de função nativa e o sinal `needs_review`;
- o modelo só redige o texto a partir das fontes; não tem ferramenta de escrita;
- registrar/encaminhar atendimento é decisão do gateway, a partir de `needs_review`.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field

from .assets import REVIEW_STATUSES, AssetRegistry
from .corpus import Catalog, Hit, Procedure
from .providers.base import GenerationRequest, Provider, ProviderUnavailable
from .textutil import fold, numbers

log = logging.getLogger("reparo_ai")

ABSTAIN_THRESHOLD = 0.5      # cobertura ponderada mínima do melhor procedimento
SECOND_PASSAGE_THRESHOLD = 0.6
ABSTENTION_PROVIDER = "retrieval-abstention"
ABSTENTION_ANSWER = (
    "Não encontrei procedimento aplicável no catálogo vigente para esta pergunta. "
    "Nenhuma orientação foi gerada; o atendimento deve seguir para revisão humana."
)

_FAILURE_RE = re.compile(
    r"\b(nao (le|ler|leu|liga|funciona|abre|imprime|comunica|volta)|parou|para de|continua|persist|falh|defeit|"
    r"erro|ja test|testei|reiniciei|travad|trava|quebr|sem comunicacao|disparand|atol|quente|acima|apagou|desligou)"
)
_PERSIST_RE = re.compile(
    r"\b(continua|persist|ja test|testei|reiniciei|de novo|novamente|mesmo (depois|apos)|nao resolveu|"
    r"nao adiantou|ainda (nao|sem)|(duas|tres|2|3) vezes)"
)
_PROC_RE = re.compile(r"PROC-\d{3}")
# Delimitadores do próprio prompt que o modelo às vezes ecoa; removidos do texto final.
_PROMPT_TAG_RE = re.compile(r"</?(?:pergunta|procedimento|status)\b[^>]*>", re.IGNORECASE)
# Marcadores de lista ("1. Desligue", "2) Abra") no início de linha ou após ":" / espaço.
_LIST_MARKER_RE = re.compile(r"(?:(?<=^)|(?<=[\s:]))\d{1,2}[.)]\s+(?=[A-ZÀ-Ý])", re.MULTILINE)


def failure_intent(question: str) -> bool:
    return bool(_FAILURE_RE.search(fold(question)))


def persistence_intent(question: str) -> bool:
    return bool(_PERSIST_RE.search(fold(question)))


@dataclass
class AnswerOutcome:
    answer: str
    sources: list[Procedure]
    provider: str
    needs_review: bool
    tool_used: bool
    review_reasons: list[str] = field(default_factory=list)
    diagnostics: dict = field(default_factory=dict)

    def public(self, request_id: str) -> dict:
        return {
            "answer": self.answer,
            "sources": [s.public() for s in self.sources],
            "provider": self.provider,
            "needs_review": self.needs_review,
            "tool_used": self.tool_used,
            "review_reasons": self.review_reasons,
            "request_id": request_id,
        }


def select_passages(hits: list[Hit], question: str, catalog_index: dict[str, Procedure]) -> list[Procedure]:
    top = hits[0].procedure
    if persistence_intent(question):
        # Falha relatada como persistente: se o procedimento principal remete a outro
        # ("siga o procedimento PROC-xxx"), o procedimento de destino passa a ser o principal.
        linked = [catalog_index[i] for i in _PROC_RE.findall(top.text) if i in catalog_index and i != top.id]
        if linked:
            return [linked[0], top]
    passages = [top]
    if len(hits) > 1 and hits[1].coverage >= SECOND_PASSAGE_THRESHOLD:
        passages.append(hits[1].procedure)
    return passages


def verify_answer(text: str, passages: list[Procedure], question: str, asset: str,
                  status: dict | None, ticket: str | None) -> tuple[list[Procedure], list[str]]:
    """Checagens determinísticas de fidelidade: citação válida e números sem suporte."""
    reasons: list[str] = []
    by_id = {p.id: p for p in passages}
    cited_ids = list(dict.fromkeys(_PROC_RE.findall(text)))
    cited = [by_id[i] for i in cited_ids if i in by_id]
    if any(i not in by_id for i in cited_ids):
        reasons.append("citation_outside_sources")
    if not cited:
        reasons.append("missing_citation")
    support = " ".join(
        [question, asset, ticket or "", json.dumps(status or {}, ensure_ascii=False)]
        + [f"{p.id} {p.version} {p.title} {p.text}" for p in passages]
    )
    unsupported = numbers(_PROC_RE.sub(" ", _LIST_MARKER_RE.sub(" ", text))) - numbers(_PROC_RE.sub(" ", support))
    if unsupported:
        reasons.append("unsupported_numbers")
    return (cited or passages), reasons


class AnswerService:
    def __init__(self, catalog: Catalog, registry: AssetRegistry, provider: Provider,
                 generation_timeout_s: float = 90.0, queue_timeout_s: float = 5.0):
        self.catalog = catalog
        self.registry = registry
        self.provider = provider
        self.generation_timeout_s = generation_timeout_s
        self.queue_timeout_s = queue_timeout_s
        self._slot = threading.Semaphore(1)  # uma geração por vez (CPU); excedente vira 503

    def answer(self, question: str, asset: str, existing_ticket: str | None, request_id: str) -> AnswerOutcome:
        t0 = time.monotonic()
        try:
            outcome = self._answer(question, asset, existing_ticket)
        except ProviderUnavailable as exc:
            self._log(request_id, question, t0, outcome="provider_unavailable", error=exc.code)
            raise
        except Exception as exc:
            self._log(request_id, question, t0, outcome="error", error=type(exc).__name__)
            raise
        self._log(request_id, question, t0, outcome="answered", needs_review=outcome.needs_review,
                  reasons=outcome.review_reasons, provider=outcome.provider, tool_used=outcome.tool_used,
                  sources=[f"{s.id}@{s.version}" for s in outcome.sources], gen=outcome.diagnostics.get("generation"))
        return outcome

    def _answer(self, question: str, asset: str, existing_ticket: str | None) -> AnswerOutcome:
        hits = self.catalog.search(question, asset)
        retrieval = [{"id": h.procedure.id, "coverage": h.coverage, "score": h.score} for h in hits[:3]]
        if not hits or hits[0].coverage < ABSTAIN_THRESHOLD:
            return AnswerOutcome(ABSTENTION_ANSWER, [], ABSTENTION_PROVIDER, True, False,
                                 ["no_applicable_procedure"], {"retrieval": retrieval})

        index = {p.id: p for p in self.catalog.current()}
        passages = select_passages(hits, question, index)
        tool = self.registry.tool_for(asset)
        prefetched = None
        if not self.provider.native_tool_calling and failure_intent(question):
            prefetched = tool.call("get_asset_status", {"asset_id": asset})  # leitura, argumento travado
        req = GenerationRequest(question, asset, existing_ticket, passages, tool, prefetched)

        if not self._slot.acquire(timeout=self.queue_timeout_s):
            raise ProviderUnavailable("busy", "gerador ocupado")
        try:
            deadline = time.monotonic() + self.generation_timeout_s
            result = self.provider.generate(req, deadline)
        finally:
            self._slot.release()

        result.text = _PROMPT_TAG_RE.sub("", result.text).strip()
        reasons: list[str] = []
        if result.tool_policy_violation:
            return AnswerOutcome(result.text, passages, result.provider, True, tool.used,
                                 ["tool_policy_violation"], {"retrieval": retrieval, "generation": result.stats})
        sources, check = verify_answer(result.text, passages, question, asset, tool.result, existing_ticket)
        reasons += check
        if tool.result is not None and tool.result.get("status") in REVIEW_STATUSES:
            reasons.append("asset_status_fault")
        if persistence_intent(question):
            reasons.append("persistent_failure_reported")
        if result.stats.get("stopped") == "max_new_tokens":
            reasons.append("generation_truncated")
        return AnswerOutcome(result.text, sources, result.provider, bool(reasons), tool.used, reasons,
                             {"retrieval": retrieval, "generation": result.stats})

    @staticmethod
    def _log(request_id: str, question: str, t0: float, **fields) -> None:
        # Diagnóstico operacional: nunca registra a pergunta, a resposta, o token ou a chave.
        record = {"event": "answer", "request_id": request_id, "question_chars": len(question),
                  "latency_ms": round((time.monotonic() - t0) * 1000)}
        record.update({k: v for k, v in fields.items() if v is not None})
        log.info(json.dumps(record, ensure_ascii=False))
