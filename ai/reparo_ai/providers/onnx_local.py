"""Inferência local real: Qwen2.5-Instruct (ONNX q4, onnx-community) com onnxruntime em CPU.

Decodificação gulosa (determinística) com cache KV e penalidade de repetição, escrita para este
projeto. Sem chamada de função nativa: o status do equipamento, quando necessário, é obtido pelo
orquestrador (regra fixa, somente leitura) e entregue ao modelo como dado.

A resposta começa com um prefixo imposto pelo orquestrador ("Segundo o procedimento [PROC-xxx] (vX.Y): ") que ancora a
resposta na fonte mais bem ranqueada; o restante é gerado pelo modelo. Isso é declarado em
`stats.forced_prefix` e na documentação: a citação vem da recuperação, não de decisão do modelo.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import numpy as np

from ..prompting import SYSTEM_PROMPT, user_message
from ..weights import DEFAULT_MODEL, WeightsError, load_lock, verify_dir
from .base import GenerationRequest, GenerationResult, ProviderUnavailable

IM_START, IM_END, ENDOFTEXT = "<|im_start|>", "<|im_end|>", "<|endoftext|>"


def render_chat(system: str, user: str, assistant_prefix: str = "") -> str:
    return f"{IM_START}system\n{system}{IM_END}\n{IM_START}user\n{user}{IM_END}\n{IM_START}assistant\n{assistant_prefix}"


def citation_prefix(req: GenerationRequest) -> str:
    top = req.passages[0]
    return f"Segundo o procedimento [{top.id}] (v{top.version}): "


class OnnxQwenProvider:
    native_tool_calling = False

    def __init__(self, model_dir: Path, model: str = DEFAULT_MODEL, max_new_tokens: int = 160,
                 repetition_penalty: float = 1.1, threads: int = 6):
        self.model_dir = Path(model_dir)
        self.model = model
        self.max_new_tokens = max_new_tokens
        self.repetition_penalty = repetition_penalty
        self.threads = threads
        lock = load_lock(model)
        self.id = f"onnx-local:{model}@{lock['revision'][:7]}"
        self._session = None
        self._tokenizer = None
        self._state = "not_loaded"
        self._error = ""
        self._load_lock = threading.Lock()

    # ------------------------------------------------------------------ ciclo de vida
    def load(self) -> None:
        with self._load_lock:
            if self._session is not None:
                return
            self._state = "loading"
            try:
                import onnxruntime as ort
                from tokenizers import Tokenizer

                verify_dir(self.model_dir, model=self.model)  # sha256 completo antes do uso
                cfg = json.loads((self.model_dir / "config.json").read_text(encoding="utf-8"))
                self.n_layers = cfg["num_hidden_layers"]
                self.n_kv = cfg["num_key_value_heads"]
                self.head_dim = cfg["hidden_size"] // cfg["num_attention_heads"]
                opts = ort.SessionOptions()
                opts.intra_op_num_threads = self.threads
                opts.log_severity_level = 3
                session = ort.InferenceSession(
                    str(self.model_dir / "model_q4.onnx"), opts, providers=["CPUExecutionProvider"]
                )
                tokenizer = Tokenizer.from_file(str(self.model_dir / "tokenizer.json"))
                self._eos = {tokenizer.token_to_id(IM_END), tokenizer.token_to_id(ENDOFTEXT)}
                self._out_names = [o.name for o in session.get_outputs()]
                self._tokenizer, self._session = tokenizer, session
                self._state, self._error = "ready", ""
            except (WeightsError, OSError) as exc:
                self._state, self._error = "unavailable", f"pesos indisponíveis: {exc}"
            except Exception as exc:  # noqa: BLE001 - estado observável no /health
                self._state, self._error = "unavailable", f"falha ao carregar modelo: {type(exc).__name__}"

    def ready(self) -> tuple[bool, str]:
        return self._state == "ready", self._state if not self._error else f"{self._state}: {self._error}"

    # ------------------------------------------------------------------ geração
    def complete(self, system: str, user: str, deadline: float, assistant_prefix: str = "",
                 max_new_tokens: int | None = None) -> tuple[str, dict]:
        if self._state != "ready":
            code = "model_loading" if self._state in ("loading", "not_loaded") else "model_unavailable"
            raise ProviderUnavailable(code, self._error)
        tok, sess = self._tokenizer, self._session
        prompt_ids = tok.encode(render_chat(system, user, assistant_prefix), add_special_tokens=False).ids
        limit = max_new_tokens or self.max_new_tokens
        t0 = time.monotonic()
        past = {
            f"past_key_values.{i}.{kv}": np.zeros((1, self.n_kv, 0, self.head_dim), dtype=np.float32)
            for i in range(self.n_layers) for kv in ("key", "value")
        }
        ids = np.array([prompt_ids], dtype=np.int64)
        pos = np.arange(len(prompt_ids), dtype=np.int64)[None, :]
        total = len(prompt_ids)
        generated: list[int] = []
        first_token_s = None
        stopped = "eos"
        while True:
            if time.monotonic() > deadline:
                raise ProviderUnavailable("model_timeout", f"{len(generated)} tokens gerados antes do prazo")
            feed = {"input_ids": ids, "attention_mask": np.ones((1, total), dtype=np.int64), "position_ids": pos}
            feed.update(past)
            named = dict(zip(self._out_names, sess.run(None, feed)))
            logits = named["logits"][0, -1].astype(np.float64)
            if generated and self.repetition_penalty != 1.0:
                seen = np.fromiter(set(generated), dtype=np.int64)
                vals = logits[seen]
                logits[seen] = np.where(vals > 0, vals / self.repetition_penalty, vals * self.repetition_penalty)
            nxt = int(np.argmax(logits))
            if first_token_s is None:
                first_token_s = time.monotonic() - t0
            if nxt in self._eos:
                break
            generated.append(nxt)
            if len(generated) >= limit:
                stopped = "max_new_tokens"
                break
            past = {f"past_key_values.{i}.{kv}": named[f"present.{i}.{kv}"]
                    for i in range(self.n_layers) for kv in ("key", "value")}
            ids = np.array([[nxt]], dtype=np.int64)
            pos = np.array([[total]], dtype=np.int64)
            total += 1
        elapsed = time.monotonic() - t0
        text = tok.decode(generated, skip_special_tokens=True)
        stats = {
            "model": self.model, "prompt_tokens": len(prompt_ids), "completion_tokens": len(generated),
            "stopped": stopped, "first_token_s": round(first_token_s or 0.0, 3), "elapsed_s": round(elapsed, 3),
        }
        return text, stats

    def generate(self, req: GenerationRequest, deadline: float) -> GenerationResult:
        user = user_message(req.question, req.asset, req.passages, req.prefetched_status, req.existing_ticket)
        prefix = citation_prefix(req)
        text, stats = self.complete(SYSTEM_PROMPT, user, deadline, assistant_prefix=prefix)
        stats["forced_prefix"] = prefix
        return GenerationResult(text=(prefix + text).strip(), provider=self.id, stats=stats)
