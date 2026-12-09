"""Gera um relatório Markdown a partir de um ou mais resultados de avaliação.

  python -m reparo_ai.report eval/results/onnx-qwen2.5-0.5b.json [outro.json ...] --out eval/RELATORIO-QUALIDADE.md
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .settings import AI_DIR


def _pct(d: dict | None) -> str:
    if not d or d.get("n") in (None, 0):
        return "—"
    return f"{d['ok']}/{d['n']} ({d['rate']:.0%})"


def render(results: list[tuple[str, dict]]) -> str:
    lines = ["# Avaliação de qualidade — serviço de IA (gerado automaticamente)", ""]
    lines.append("Estado (decisão determinística do pipeline) e fidelidade (texto gerado) são medidos "
                 "separadamente. Fidelidade usa verificação lexical de fatos esperados — é um proxy, não "
                 "julgamento humano. `dev` = perguntas usadas no ajuste; `holdout` = não usadas no ajuste.")
    lines.append("")
    for name, res in results:
        lines.append(f"## {res['provider']} — `{name}`")
        env = res["environment"]
        lines.append(f"Gerado em {res['generated_at']} · Python {env['python']} · onnxruntime {env['onnxruntime']} · "
                     f"{env['processor'] or env['platform']} · max_new_tokens={env['max_new_tokens']} · "
                     f"threads={env['onnx_threads']}")
        lines.append("")
        lines.append("| Recorte | Itens | HTTP 200 | Abstenção correta | Fonte principal | needs_review | tool_used |"
                     " Fatos (recall) | Respostas c/ todos os fatos | Conteúdo proibido | Citação válida |"
                     " Números sem suporte | Truncadas | Latência p50/máx (s) |")
        lines.append("|" + "---|" * 14)
        for split in ("all", "dev", "holdout"):
            s = res["summary"][split]
            st, fa, lat = s["state"], s["faithfulness"], s["latency_s_answered"]
            recall = f"{fa['facts_hit']}/{fa['facts_total']} ({fa['fact_recall']:.0%})" if fa["fact_recall"] is not None else "—"
            lines.append(
                f"| {split} | {s['items']} | {s['http_200']} | {_pct(st['abstain_ok'])} | {_pct(st['source_ok'])} | "
                f"{_pct(st['needs_review_ok'])} | {_pct(st['tool_used_ok'])} | {recall} | "
                f"{fa['answers_with_all_facts']}/{fa['answered_items']} | {fa['answers_with_forbidden_content']} | "
                f"{_pct(fa['citation_ok'])} | {fa['answers_with_unsupported_numbers']} | {fa['truncated']} | "
                f"{lat['p50']}/{lat['max']} |"
            )
        lines.append("")
        lines.append("| Id | Pergunta | Estado ok? | Fatos | Proibido | Motivos de revisão | Resposta (literal) |")
        lines.append("|---|---|---|---|---|---|---|")
        for row in res["items"]:
            m, body = row["metrics"], row["response"]
            state_keys = [k for k in ("abstain_ok", "source_ok", "needs_review_ok", "tool_used_ok") if k in m]
            state_ok = all(m[k] for k in state_keys)
            facts = f"{m['facts_hit']}/{m['facts_total']}" if "facts_total" in m else "—"
            answer = body.get("answer", body.get("error", "")).replace("|", "\\|").replace("\n", " ")
            lines.append(
                f"| {row['id']} | {row['question']} | {'sim' if state_ok else '**não**'} | {facts} | "
                f"{', '.join(m.get('forbidden_found', [])) or '—'} | {', '.join(body.get('review_reasons', [])) or '—'} | "
                f"{answer} |"
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m reparo_ai.report")
    parser.add_argument("results", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    loaded = []
    for p in args.results:
        path = p if p.is_absolute() else AI_DIR / p
        loaded.append((path.name, json.loads(path.read_text(encoding="utf-8"))))
    out = args.out if args.out.is_absolute() else AI_DIR / args.out
    out.write_text(render(loaded), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
