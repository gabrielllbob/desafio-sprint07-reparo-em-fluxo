# Corpus sintético — Vértice (Sprint 07)

Todos os dados são fictícios. Nenhum procedimento, equipamento, telefone ou equipe é real.

| Arquivo | Conteúdo |
|---|---|
| `batches/catalogo-2026.12.0.json` | Lote inicial: PROC-001 a PROC-010, todos versão 1.0 |
| `batches/catalogo-2026.12.1.json` | Lote seguinte: PROC-001 sobe para 1.1 (espera de 10 s → 30 s e registro no diário) e entra PROC-011 (portal antifurto) |
| `batches/invalidos/*.json` | Lotes que **devem** ser rejeitados: campo ausente, id duplicado, regressão de versão, marcador de template de chat no texto |
| `assets.json` | Registro somente leitura de 10 equipamentos (`CX-001`…`CX-004`, `TEF-002`, `IMP-001`, `BAL-001`, `REF-001`, `TCP-001`, `AFT-001`). `CX-003` e `REF-001` estão em `fault` |

Formato do lote (`schema: reparo.procedures/v1`): `batch_id`, `published_at`, `author`, `procedures[]` com
`id` (`PROC-\d{3}`), `title`, `version` (`MAJOR.MINOR`, string), `team`, `asset_types` (prefixo do código
do equipamento, ex. `CX`), `keywords`, `text`. A validação e as regras de versão estão em
`ai/reparo_ai/corpus.py`; a ingestão é sempre explícita (`python -m reparo_ai.cli ingest <arquivo>`).
