"""Regras determinísticas de verificação e da ferramenta somente leitura."""
from __future__ import annotations

import pytest

from reparo_ai.assets import ToolPolicyViolation
from reparo_ai.service import failure_intent, persistence_intent, verify_answer


def test_tool_is_bound_to_request_asset_and_limited(registry):
    tool = registry.tool_for("CX-003")
    decl = tool.declaration()
    assert decl["parameters"]["properties"]["asset_id"]["enum"] == ["CX-003"]
    with pytest.raises(ToolPolicyViolation):
        tool.call("get_asset_status", {"asset_id": "CX-001"})
    assert tool.call("get_asset_status", {"asset_id": "CX-003"})["status"] == "fault"
    with pytest.raises(ToolPolicyViolation):
        tool.call("get_asset_status", {"asset_id": "CX-003"})


def test_unsupported_numbers_and_citations(catalog):
    p1 = catalog.get("PROC-001")
    ok_sources, ok = verify_answer("Conforme [PROC-001], aguarde 30 segundos.", [p1], "q", "CX-001", None, None)
    assert ok == [] and ok_sources == [p1]
    _, bad = verify_answer("Conforme [PROC-001], aguarde 10 segundos.", [p1], "q", "CX-001", None, None)
    assert bad == ["unsupported_numbers"]  # 10 s era da versão 1.0, não da vigente
    _, listed = verify_answer("Segundo [PROC-001] (v1.1): 1. Desconecte o cabo. 2. Aguarde 30 segundos.\n3) Teste.",
                              [p1], "q", "CX-001", None, None)
    assert listed == []  # marcadores de lista não contam como números
    _, out = verify_answer("Veja [PROC-009].", [p1], "q", "CX-001", None, None)
    assert set(out) == {"citation_outside_sources", "missing_citation"}


@pytest.mark.parametrize("q, fail, persist", [
    ("Qual a política para reiniciar o leitor do caixa?", False, False),
    ("O leitor parou de ler", True, False),
    ("O leitor continua sem ler, já testei", True, True),
    ("Reiniciei duas vezes e não resolveu", True, True),
])
def test_intent_rules(q, fail, persist):
    assert failure_intent(q) is fail and persistence_intent(q) is persist


def test_prompt_delimiters_are_stripped_from_output(tmp_path):
    from conftest import BATCH_V0, BATCH_V1, KNOWLEDGE
    from reparo_ai.assets import AssetRegistry
    from reparo_ai.corpus import Catalog
    from reparo_ai.providers.base import GenerationResult
    from reparo_ai.service import AnswerService

    class Echo:
        id, native_tool_calling = "echo", False

        def generate(self, req, deadline):
            return GenerationResult("Conforme [PROC-003]: desligue a impressora.</pergunta>", "echo")

    cat = Catalog(tmp_path / "c.db")
    cat.ingest_file(BATCH_V0)
    cat.ingest_file(BATCH_V1)
    svc = AnswerService(cat, AssetRegistry(KNOWLEDGE / "assets.json"), Echo())
    out = svc.answer("A impressora de etiquetas atolou o papel", "IMP-001", None, "req-00000001")
    assert out.answer == "Conforme [PROC-003]: desligue a impressora."
