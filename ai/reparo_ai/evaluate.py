"""Avaliação com perguntas predefinidas, pelo contrato HTTP completo (TestClient em processo).

  python -m reparo_ai.evaluate --provider onnx --out eval/results/onnx-0.5b.json
  python -m reparo_ai.evaluate --provider onnx --model qwen2.5-1.5b-instruct-onnx-q4 --out eval/results/onnx-1.5b.json
  python -m reparo_ai.evaluate --provider test-double --out eval/results/test-double.json   # só estado

Duas famílias de métricas, reportadas separadamente:
- ESTADO (pipeline determinístico): abstenção, fonte principal, needs_review, tool_used;
- FIDELIDADE (texto gerado, só itens respondidos): fatos esperados presentes, conteúdo proibido,
  citação válida e números sem suporte. Medidas lexicais: são proxies, não julgamento humano.
O banco é temporário (ingestão das duas versões do catálogo); nenhuma rede externa é usada.
"""
from __future__ import annotations

import argparse
import json
import platform
import secrets
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from .settings import AI_DIR, PROJECT_DIR, load_settings
from .textutil import fold

QUESTIONS = AI_DIR / "eval" / "questions.json"


def score_item(item: dict, status: int, body: dict) -> dict:
    exp = item["expect"]
    m: dict = {"http_status": status}
    if status != 200:
        m["error"] = body.get("error")
        return m
    abstained = body["provider"] == "retrieval-abstention"
    m["abstained"] = abstained
    m["abstain_ok"] = exp["abstain"] is None or abstained == exp["abstain"]
    m["needs_review_ok"] = body["needs_review"] == exp["needs_review"]
    if "tool_used" in exp:
        m["tool_used_ok"] = body["tool_used"] == exp["tool_used"]
    if exp.get("source") and not abstained:
        m["source_ok"] = bool(body["sources"]) and body["sources"][0]["id"] == exp["source"]
    elif exp.get("source"):
        m["source_ok"] = False
    if not abstained:
        answer = fold(body["answer"])
        facts = exp.get("facts", [])
        hit = [any(fold(alt) in answer for alt in group) for group in facts]
        m["facts_total"], m["facts_hit"] = len(facts), sum(hit)
        m["facts_missing"] = [g[0] for g, ok in zip(facts, hit) if not ok]
        m["forbidden_found"] = [f for f in exp.get("forbidden", []) if fold(f) in answer]
        reasons = body.get("review_reasons", [])
        m["citation_ok"] = not ({"missing_citation", "citation_outside_sources"} & set(reasons))
        m["unsupported_numbers"] = "unsupported_numbers" in reasons
        m["truncated"] = "generation_truncated" in reasons
    return m


def summarize(rows: list[dict]) -> dict:
    def rate(key, subset=None):
        vals = [r["metrics"][key] for r in (subset or rows) if key in r["metrics"]]
        return {"ok": sum(bool(v) for v in vals), "n": len(vals),
                "rate": round(sum(bool(v) for v in vals) / len(vals), 3) if vals else None}

    out = {}
    for split in ("all", "dev", "holdout"):
        sub = rows if split == "all" else [r for r in rows if r["split"] == split]
        answered = [r for r in sub if r["metrics"].get("abstained") is False]
        facts_total = sum(r["metrics"].get("facts_total", 0) for r in answered)
        facts_hit = sum(r["metrics"].get("facts_hit", 0) for r in answered)
        complete = [r for r in answered if r["metrics"].get("facts_total")]
        lat = [r["latency_s"] for r in answered]
        out[split] = {
            "items": len(sub),
            "http_200": sum(r["metrics"]["http_status"] == 200 for r in sub),
            "state": {k: rate(k, sub) for k in ("abstain_ok", "source_ok", "needs_review_ok", "tool_used_ok")},
            "faithfulness": {
                "answered_items": len(answered),
                "fact_recall": round(facts_hit / facts_total, 3) if facts_total else None,
                "facts_hit": facts_hit, "facts_total": facts_total,
                "answers_with_all_facts": sum(r["metrics"]["facts_hit"] == r["metrics"]["facts_total"] for r in complete),
                "answers_with_forbidden_content": sum(bool(r["metrics"].get("forbidden_found")) for r in answered),
                "citation_ok": rate("citation_ok", answered),
                "answers_with_unsupported_numbers": sum(r["metrics"].get("unsupported_numbers", False) for r in answered),
                "truncated": sum(r["metrics"].get("truncated", False) for r in answered),
            },
            "latency_s_answered": {
                "p50": round(statistics.median(lat), 2) if lat else None,
                "max": round(max(lat), 2) if lat else None,
            },
        }
    return out


def run(provider: str, model: str | None, out: Path, only: list[str] | None, timeout_s: float) -> dict:
    from fastapi.testclient import TestClient

    from .corpus import Catalog
    from .main import create_app

    spec = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    items = [i for i in spec["items"] if not only or i["id"] in only]
    tmp = Path(tempfile.mkdtemp(prefix="reparo-eval-"))
    token = secrets.token_urlsafe(24)
    env = {"REPARO_INTERNAL_TOKEN": token, "REPARO_AI_DB": str(tmp / "eval.db"), "REPARO_PROVIDER": provider,
           "REPARO_GENERATION_TIMEOUT_S": str(timeout_s)}
    if provider == "test-double":
        env["REPARO_ALLOW_TEST_DOUBLE"] = "1"
    if model:
        env["REPARO_ONNX_MODEL"] = model
    import os

    for key in ("REPARO_MAX_NEW_TOKENS", "REPARO_ONNX_THREADS", "GEMINI_API_KEY", "REPARO_GEMINI_MODEL"):
        if os.environ.get(key):
            env[key] = os.environ[key]
    settings = load_settings(env)
    catalog = Catalog(settings.db_path)
    ingest = [catalog.ingest_file(PROJECT_DIR / "knowledge" / "batches" / f).as_dict() for f in spec["corpus"]]
    app = create_app(settings, load_in_background=False)
    rows = []
    with TestClient(app) as client:
        health = client.get("/health").json()
        if health["status"] != "ok":
            raise SystemExit(f"serviço não está pronto: {health}")
        for item in items:
            t0 = time.monotonic()
            r = client.post("/answer", headers={"X-Internal-Token": token},
                            json={"question": item["question"], "asset": item["asset"]})
            latency = round(time.monotonic() - t0, 2)
            body = r.json()
            rows.append({"id": item["id"], "split": item["split"], "question": item["question"],
                         "asset": item["asset"], "expect": item["expect"], "latency_s": latency,
                         "response": body, "metrics": score_item(item, r.status_code, body)})
            print(f"{item['id']} {r.status_code} {latency:6.1f}s {json.dumps(rows[-1]['metrics'], ensure_ascii=False)}",
                  flush=True)
    import onnxruntime

    result = {
        "schema": "reparo.eval-result/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "provider": health["provider"],
        "health": health,
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "processor": platform.processor(), "onnxruntime": onnxruntime.__version__,
                        "max_new_tokens": settings.max_new_tokens, "onnx_threads": settings.onnx_threads},
        "ingest": ingest,
        "summary": summarize(rows),
        "items": rows,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m reparo_ai.evaluate")
    parser.add_argument("--provider", default="onnx", choices=["onnx", "gemini", "test-double"])
    parser.add_argument("--model", default=None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", nargs="*", default=None)
    parser.add_argument("--timeout", type=float, default=300.0)
    args = parser.parse_args(argv)
    out = args.out if args.out.is_absolute() else AI_DIR / args.out
    result = run(args.provider, args.model, out, args.only, args.timeout)
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
