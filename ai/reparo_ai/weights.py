"""Pesos versionados: download fixado por revisão e verificação sha256.

Uso (a partir de ai/):
  python -m reparo_ai.weights fetch                       # baixa da revisão fixada no Hugging Face
  python -m reparo_ai.weights fetch --from-dir <pasta>    # copia de cópia local e verifica sha256
  python -m reparo_ai.weights verify
  --model qwen2.5-1.5b-instruct-onnx-q4  seleciona o modelo maior (opcional)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

from .settings import AI_DIR

LOCK_PATH = AI_DIR / "models.lock.json"
DEFAULT_MODEL = "qwen2.5-0.5b-instruct-onnx-q4"


class WeightsError(RuntimeError):
    pass


def load_lock(model: str = DEFAULT_MODEL) -> dict:
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    return lock["models"][model]


def sha256_file(path: Path, chunk: int = 1 << 22) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(chunk):
            h.update(block)
    return h.hexdigest()


def verify_dir(model_dir: Path, model: str = DEFAULT_MODEL, full_hash: bool = True) -> dict:
    """Confere tamanho e sha256 de cada arquivo; levanta WeightsError na primeira divergência."""
    entry = load_lock(model)
    for meta in entry["files"].values():
        path = model_dir / meta["local_name"]
        if not path.is_file():
            raise WeightsError(f"arquivo ausente: {meta['local_name']}")
        if path.stat().st_size != meta["size"]:
            raise WeightsError(f"tamanho divergente: {meta['local_name']}")
        if full_hash and sha256_file(path) != meta["sha256"]:
            raise WeightsError(f"sha256 divergente: {meta['local_name']}")
    return {"model": model, "repo": entry["repo"], "revision": entry["revision"]}


def fetch(model_dir: Path, model: str = DEFAULT_MODEL, from_dir: Path | None = None) -> None:
    import httpx

    entry = load_lock(model)
    model_dir.mkdir(parents=True, exist_ok=True)
    for remote, meta in entry["files"].items():
        dest = model_dir / meta["local_name"]
        if dest.is_file() and dest.stat().st_size == meta["size"] and sha256_file(dest) == meta["sha256"]:
            print(f"ok (já presente) {meta['local_name']}")
            continue
        tmp = dest.with_suffix(dest.suffix + ".part")
        src = from_dir / meta["local_name"] if from_dir is not None else None
        if src is not None and src.is_file():
            shutil.copyfile(src, tmp)
        else:  # arquivo ausente na cópia local: baixa da revisão fixada
            url = f"https://huggingface.co/{entry['repo']}/resolve/{entry['revision']}/{remote}"
            with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60.0)) as resp:
                resp.raise_for_status()
                with open(tmp, "wb") as fh:
                    for block in resp.iter_bytes(1 << 20):
                        fh.write(block)
        digest = sha256_file(tmp)
        if digest != meta["sha256"]:
            tmp.unlink(missing_ok=True)
            raise WeightsError(f"sha256 divergente em {meta['local_name']}: {digest}")
        tmp.replace(dest)
        print(f"ok {meta['local_name']} sha256={digest}")


def main(argv: list[str] | None = None) -> int:
    from .settings import AI_DIR as _ai

    parser = argparse.ArgumentParser(prog="python -m reparo_ai.weights")
    parser.add_argument("command", choices=["fetch", "verify"])
    parser.add_argument("--model", default=DEFAULT_MODEL, choices=sorted(json.loads(LOCK_PATH.read_text("utf-8"))["models"]))
    parser.add_argument("--dir", type=Path, default=None)
    parser.add_argument("--from-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    model_dir = args.dir or (_ai / ".models" / args.model)
    try:
        if args.command == "fetch":
            fetch(model_dir, model=args.model, from_dir=args.from_dir)
        print(json.dumps(verify_dir(model_dir, model=args.model), ensure_ascii=False))
    except WeightsError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
