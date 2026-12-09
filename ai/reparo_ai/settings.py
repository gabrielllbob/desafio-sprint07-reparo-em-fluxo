"""Configuração do serviço por variáveis de ambiente (nenhum segredo em arquivo)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

AI_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = AI_DIR.parent

PROVIDERS = ("onnx", "gemini", "test-double")
ONNX_MODELS = ("qwen2.5-0.5b-instruct-onnx-q4", "qwen2.5-1.5b-instruct-onnx-q4")


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    internal_token: str
    db_path: Path
    assets_path: Path
    provider: str
    onnx_model: str
    onnx_dir: Path
    onnx_threads: int
    max_new_tokens: int
    generation_timeout_s: float
    queue_timeout_s: float
    gemini_api_key: str | None
    gemini_model: str
    gemini_timeout_s: float
    test_double_fail_first: int

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)


def _int(env: dict, name: str, default: int, lo: int, hi: int) -> int:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} deve ser inteiro") from exc
    if not lo <= value <= hi:
        raise ConfigError(f"{name} fora do intervalo [{lo}, {hi}]")
    return value


def _float(env: dict, name: str, default: float, lo: float, hi: float) -> float:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} deve ser numérico") from exc
    if not lo <= value <= hi:
        raise ConfigError(f"{name} fora do intervalo [{lo}, {hi}]")
    return value


def _path(env: dict, name: str, default: Path) -> Path:
    raw = env.get(name)
    if not raw:
        return default
    p = Path(raw)
    return p if p.is_absolute() else (PROJECT_DIR / p)


def load_settings(env: dict | None = None) -> Settings:
    env = dict(os.environ if env is None else env)
    token = env.get("REPARO_INTERNAL_TOKEN", "")
    if len(token) < 16:
        raise ConfigError("REPARO_INTERNAL_TOKEN ausente ou com menos de 16 caracteres")

    provider = (env.get("REPARO_PROVIDER") or "onnx").strip().lower()
    if provider not in PROVIDERS:
        raise ConfigError(f"REPARO_PROVIDER deve ser um de {PROVIDERS}")
    if provider == "test-double" and env.get("REPARO_ALLOW_TEST_DOUBLE") != "1":
        raise ConfigError("REPARO_PROVIDER=test-double exige REPARO_ALLOW_TEST_DOUBLE=1 (apenas testes/E2E)")

    fail_first = _int(env, "REPARO_TEST_DOUBLE_FAIL_FIRST", 0, 0, 10)
    if fail_first and provider != "test-double":
        raise ConfigError("REPARO_TEST_DOUBLE_FAIL_FIRST só é aceito com o test double")

    onnx_model = env.get("REPARO_ONNX_MODEL", "qwen2.5-0.5b-instruct-onnx-q4")
    if onnx_model not in ONNX_MODELS:
        raise ConfigError(f"REPARO_ONNX_MODEL deve ser um de {ONNX_MODELS}")

    return Settings(
        internal_token=token,
        db_path=_path(env, "REPARO_AI_DB", AI_DIR / "data" / "reparo-ai.db"),
        assets_path=_path(env, "REPARO_ASSETS", PROJECT_DIR / "knowledge" / "assets.json"),
        provider=provider,
        onnx_model=onnx_model,
        onnx_dir=_path(env, "REPARO_ONNX_DIR", AI_DIR / ".models" / onnx_model),
        onnx_threads=_int(env, "REPARO_ONNX_THREADS", 6, 1, 64),
        max_new_tokens=_int(env, "REPARO_MAX_NEW_TOKENS", 160, 16, 512),
        generation_timeout_s=_float(env, "REPARO_GENERATION_TIMEOUT_S", 90.0, 1.0, 600.0),
        queue_timeout_s=_float(env, "REPARO_QUEUE_TIMEOUT_S", 5.0, 0.0, 120.0),
        gemini_api_key=env.get("GEMINI_API_KEY") or None,
        gemini_model=env.get("REPARO_GEMINI_MODEL", "gemini-2.5-flash"),
        gemini_timeout_s=_float(env, "REPARO_GEMINI_TIMEOUT_S", 20.0, 1.0, 120.0),
        test_double_fail_first=fail_first,
    )
