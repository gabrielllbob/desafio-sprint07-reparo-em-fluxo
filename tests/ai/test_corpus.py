"""Pipeline do catálogo: validação, ingestão versionada atômica, FTS5 e proveniência."""
from __future__ import annotations

import json

import pytest

from conftest import BATCH_V0, BATCH_V1, INVALID_DIR
from reparo_ai.corpus import Catalog, IngestRejected
from reparo_ai.service import ABSTAIN_THRESHOLD


def snapshot(cat: Catalog):
    return [(p.id, p.version, p.content_sha256) for p in cat.current()]


def test_ingest_v0_then_v1_updates_and_adds(tmp_path):
    cat = Catalog(tmp_path / "c.db")
    r0 = cat.ingest_file(BATCH_V0)
    assert r0.status == "imported" and len(r0.inserted) == 10
    assert cat.get("PROC-001").version == "1.0"
    r1 = cat.ingest_file(BATCH_V1)
    assert r1.inserted == ["PROC-011"] and r1.updated == ["PROC-001"]
    current = cat.get("PROC-001")
    assert current.version == "1.1" and current.batch_id == "catalogo-2026.12.1"
    assert "30 segundos" in current.text
    assert [h["version"] for h in cat.history("PROC-001")] == ["1.0", "1.1"]
    assert len(cat.current()) == 11


def test_reimport_same_file_is_idempotent(catalog):
    before = snapshot(catalog)
    report = catalog.ingest_file(BATCH_V1)
    assert report.status == "already_imported"
    assert snapshot(catalog) == before


@pytest.mark.parametrize(
    "name, fragment",
    [
        ("invalido-campo-ausente.json", "team"),
        ("invalido-id-duplicado.json", "duplicados"),
        ("invalido-regressao-versao.json", "menor que a vigente"),
        ("invalido-token-controle.json", "marcador"),
    ],
)
def test_invalid_batches_are_rejected_atomically(catalog, name, fragment):
    before = snapshot(catalog)
    with pytest.raises(IngestRejected) as exc:
        catalog.ingest_file(INVALID_DIR / name)
    assert any(fragment in e for e in exc.value.report.errors)
    # Nenhum item do lote entra, nem o PROC-012 válido que acompanha os inválidos.
    assert snapshot(catalog) == before
    assert catalog.get("PROC-012") is None
    assert catalog.attempts()[-1]["status"] == "rejected"


def test_same_version_with_different_content_is_conflict(catalog, tmp_path):
    data = json.loads(BATCH_V1.read_text(encoding="utf-8"))
    data["batch_id"] = "catalogo-2026.12.1-alterado"
    data["procedures"][0]["text"] += " Texto alterado sem subir a versão."
    path = tmp_path / "conflito.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(IngestRejected) as exc:
        catalog.ingest_file(path)
    assert "já existe com conteúdo diferente" in exc.value.report.errors[0]


def test_same_batch_id_with_different_bytes_is_rejected(catalog, tmp_path):
    data = json.loads(BATCH_V1.read_text(encoding="utf-8"))
    data["author"] = "outro autor"
    path = tmp_path / "mesmo-id.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(IngestRejected) as exc:
        catalog.ingest_file(path)
    assert "batch_id já importado" in exc.value.report.errors[0]


def test_malformed_json_rejected(tmp_path):
    cat = Catalog(tmp_path / "c.db")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(IngestRejected) as exc:
        cat.ingest_file(bad)
    assert exc.value.report.errors[0].startswith("JSON inválido")
    assert cat.current() == []


def test_query_before_and_after_new_procedure(tmp_path):
    cat = Catalog(tmp_path / "c.db")
    cat.ingest_file(BATCH_V0)
    q = "O portal antifurto da saída está disparando sem motivo"
    before = cat.search(q, "AFT-001")
    assert not before or before[0].coverage < ABSTAIN_THRESHOLD
    cat.ingest_file(BATCH_V1)
    after = cat.search(q, "AFT-001")
    assert after[0].procedure.id == "PROC-011" and after[0].coverage >= ABSTAIN_THRESHOLD
    assert after[0].procedure.version == "1.0" and after[0].procedure.batch_id == "catalogo-2026.12.1"


def test_fts_query_is_not_injectable(catalog):
    for q in ['" OR 1=1 --', "NEAR(leitor caixa)", "leitor* AND caixa^", "title:reiniciar", ")))"]:
        catalog.search(q, "CX-001")  # não pode levantar erro de sintaxe FTS5


@pytest.mark.parametrize(
    "question, asset, expected",
    [
        ("Qual a política para reiniciar o leitor do caixa?", "CX-001", "PROC-001"),
        ("A impressora de etiquetas atolou o papel", "IMP-001", "PROC-003"),
        ("Posso calibrar a balança de frios?", "BAL-001", "PROC-004"),
        ("A geladeira de laticínios está quente", "REF-001", "PROC-005"),
        ("pinpad sem comunicação", "TEF-002", "PROC-006"),
    ],
)
def test_search_ranks_expected_procedure(catalog, question, asset, expected):
    hits = catalog.search(question, asset)
    assert hits[0].procedure.id == expected and hits[0].coverage >= ABSTAIN_THRESHOLD


@pytest.mark.parametrize(
    "question",
    ["Qual o horário de funcionamento da loja no domingo?", "Como pedir férias?", "Qual a senha do wifi da loja?"],
)
def test_out_of_corpus_questions_fall_below_threshold(catalog, question):
    hits = catalog.search(question, "CX-001")
    assert not hits or hits[0].coverage < ABSTAIN_THRESHOLD
