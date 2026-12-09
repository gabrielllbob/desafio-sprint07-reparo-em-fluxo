"""CLI de ingestão explícita e consulta do catálogo (a partir de ai/).

  python -m reparo_ai.cli ingest ../knowledge/batches/catalogo-2026.12.0.json
  python -m reparo_ai.cli search "reiniciar leitor do caixa" --asset CX-001
  python -m reparo_ai.cli catalog
  python -m reparo_ai.cli provenance [--id PROC-001]

Código de saída: 0 sucesso/idempotente, 3 lote rejeitado.
Usa REPARO_AI_DB (padrão ai/data/reparo-ai.db); não exige REPARO_INTERNAL_TOKEN.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .corpus import Catalog, IngestRejected
from .service import ABSTAIN_THRESHOLD
from .settings import AI_DIR, PROJECT_DIR


def _db_path(arg: str | None) -> Path:
    raw = arg or os.environ.get("REPARO_AI_DB")
    if not raw:
        return AI_DIR / "data" / "reparo-ai.db"
    p = Path(raw)
    return p if p.is_absolute() else PROJECT_DIR / p


def _print(obj) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m reparo_ai.cli")
    parser.add_argument("--db", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_ing = sub.add_parser("ingest")
    p_ing.add_argument("file", type=Path)
    p_s = sub.add_parser("search")
    p_s.add_argument("query")
    p_s.add_argument("--asset", default=None)
    sub.add_parser("catalog")
    p_p = sub.add_parser("provenance")
    p_p.add_argument("--id", default=None)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    catalog = Catalog(_db_path(args.db))
    if args.cmd == "ingest":
        try:
            report = catalog.ingest_file(args.file)
        except IngestRejected as exc:
            _print(exc.report.as_dict())
            return 3
        _print(report.as_dict())
        return 0
    if args.cmd == "search":
        hits = catalog.search(args.query, args.asset)
        best = hits[0].coverage if hits else 0.0
        _print({
            "abstain": best < ABSTAIN_THRESHOLD,
            "threshold": ABSTAIN_THRESHOLD,
            "hits": [{"id": h.procedure.id, "version": h.procedure.version, "batch_id": h.procedure.batch_id,
                      "title": h.procedure.title, "coverage": h.coverage, "bm25": round(h.bm25, 4),
                      "matched": list(h.matched_terms), "asset_match": h.asset_match} for h in hits],
        })
        return 0
    if args.cmd == "catalog":
        _print([p.public() | {"batch_id": p.batch_id} for p in catalog.current()])
        return 0
    if args.id:
        _print(catalog.history(args.id))
    else:
        _print({"batches": catalog.batches(), "attempts": catalog.attempts()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
