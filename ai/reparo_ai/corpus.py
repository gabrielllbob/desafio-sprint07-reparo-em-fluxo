"""Catálogo de procedimentos: validação de lote, ingestão versionada e busca SQLite FTS5.

Regras de ingestão (todas ou nada, numa única transação):
- o lote inteiro é validado antes de qualquer escrita; um item inválido rejeita o lote;
- versões são "MAJOR.MINOR" e só podem subir; a mesma versão com conteúdo diferente é conflito;
- reimportar o mesmo arquivo (mesmo batch_id e sha256) é idempotente; mesmo batch_id com conteúdo
  diferente é rejeitado;
- textos com marcadores de template de chat/caracteres de controle são rejeitados (dados, não comandos).
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .textutil import fold, has_control_markup, query_terms, stem, tokens

SCHEMA_ID = "reparo.procedures/v1"
_VERSION_RE = r"^\d{1,3}\.\d{1,3}$"


class ProcedureIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: Annotated[str, Field(pattern=r"^PROC-\d{3}$")]
    title: Annotated[str, Field(min_length=5, max_length=120)]
    version: Annotated[str, Field(pattern=_VERSION_RE)]
    team: Annotated[str, Field(min_length=3, max_length=80)]
    asset_types: Annotated[list[Annotated[str, Field(pattern=r"^[A-Z]{2,4}$")]], Field(min_length=1, max_length=10)]
    keywords: Annotated[list[Annotated[str, Field(min_length=2, max_length=40)]], Field(max_length=30)] = []
    text: Annotated[str, Field(min_length=40, max_length=2000)]

    @field_validator("title", "team", "text")
    @classmethod
    def _no_markup(cls, value: str) -> str:
        if has_control_markup(value):
            raise ValueError("contém marcador de template de chat ou caractere de controle")
        return value

    @field_validator("keywords")
    @classmethod
    def _kw_no_markup(cls, value: list[str]) -> list[str]:
        if any(has_control_markup(k) for k in value):
            raise ValueError("keyword contém marcador de controle")
        return value


class BatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    schema_: Annotated[str, Field(alias="schema")]
    batch_id: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9.\-]{2,63}$")]
    published_at: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    author: Annotated[str, Field(min_length=3, max_length=120)]
    procedures: Annotated[list[ProcedureIn], Field(min_length=1, max_length=500)]

    @field_validator("schema_")
    @classmethod
    def _schema(cls, value: str) -> str:
        if value != SCHEMA_ID:
            raise ValueError(f"schema deve ser {SCHEMA_ID}")
        return value

    @model_validator(mode="after")
    def _unique_ids(self) -> "BatchIn":
        ids = [p.id for p in self.procedures]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"ids duplicados no lote: {', '.join(dupes)}")
        return self


@dataclass(frozen=True)
class Procedure:
    id: str
    title: str
    version: str
    text: str
    team: str
    asset_types: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    batch_id: str = ""
    content_sha256: str = ""

    def public(self) -> dict:
        """Formato do contrato compartilhado: {id,title,version,text,team}."""
        return {"id": self.id, "title": self.title, "version": self.version, "text": self.text, "team": self.team}


@dataclass
class IngestReport:
    batch_id: str
    status: str  # imported | already_imported | rejected
    file_sha256: str
    inserted: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return self.__dict__.copy()


class IngestRejected(Exception):
    def __init__(self, report: IngestReport):
        super().__init__("; ".join(report.errors))
        self.report = report


@dataclass(frozen=True)
class Hit:
    procedure: Procedure
    coverage: float  # fração ponderada por IDF dos termos da pergunta presentes no procedimento
    matched_terms: tuple[str, ...]
    bm25: float
    asset_match: bool
    score: float


def _vtuple(version: str) -> tuple[int, int]:
    major, minor = version.split(".")
    return int(major), int(minor)


def _content_sha(p: ProcedureIn) -> str:
    payload = json.dumps(
        {"title": p.title, "text": p.text, "team": p.team, "asset_types": p.asset_types, "keywords": p.keywords},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_DDL = """
CREATE TABLE IF NOT EXISTS batches(
    batch_id TEXT PRIMARY KEY, source_file TEXT NOT NULL, file_sha256 TEXT NOT NULL,
    published_at TEXT NOT NULL, author TEXT NOT NULL, imported_at TEXT NOT NULL, procedure_count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS procedure_versions(
    id TEXT NOT NULL, version TEXT NOT NULL, title TEXT NOT NULL, text TEXT NOT NULL, team TEXT NOT NULL,
    asset_types TEXT NOT NULL, keywords TEXT NOT NULL, batch_id TEXT NOT NULL REFERENCES batches(batch_id),
    content_sha256 TEXT NOT NULL, PRIMARY KEY(id, version));
CREATE TABLE IF NOT EXISTS current_procedures(
    id TEXT PRIMARY KEY, version TEXT NOT NULL,
    FOREIGN KEY(id, version) REFERENCES procedure_versions(id, version));
CREATE TABLE IF NOT EXISTS ingest_attempts(
    attempt_id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, source_file TEXT NOT NULL,
    file_sha256 TEXT NOT NULL, batch_id TEXT, status TEXT NOT NULL, detail TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS procedures_fts USING fts5(
    id UNINDEXED, title, text, keywords, tokenize = 'unicode61 remove_diacritics 2');
"""


class Catalog:
    """Índice do catálogo em arquivo SQLite próprio do serviço de IA."""

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(_DDL)

    # ------------------------------------------------------------------ ingestão
    def ingest_file(self, path: Path | str) -> IngestReport:
        path = Path(path)
        raw = path.read_bytes()
        return self.ingest_bytes(raw, source_file=path.name)

    def ingest_bytes(self, raw: bytes, source_file: str) -> IngestReport:
        sha = hashlib.sha256(raw).hexdigest()
        report = IngestReport(batch_id="?", status="rejected", file_sha256=sha)
        try:
            data = json.loads(raw.decode("utf-8"))
            batch = BatchIn.model_validate(data)
        except UnicodeDecodeError:
            report.errors.append("arquivo não está em UTF-8")
        except json.JSONDecodeError as exc:
            report.errors.append(f"JSON inválido: linha {exc.lineno}, coluna {exc.colno}")
        except ValidationError as exc:
            if isinstance(data, dict) and isinstance(data.get("batch_id"), str):
                report.batch_id = data["batch_id"][:64]
            for err in exc.errors(include_input=False, include_url=False):
                loc = ".".join(str(x) for x in err["loc"])
                report.errors.append(f"{loc}: {err['msg']}")
        if report.errors:
            self._record_attempt(source_file, sha, report)
            raise IngestRejected(report)

        report.batch_id = batch.batch_id
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            prev = conn.execute("SELECT file_sha256 FROM batches WHERE batch_id = ?", (batch.batch_id,)).fetchone()
            if prev is not None:
                conn.execute("ROLLBACK")
                if prev["file_sha256"] == sha:
                    report.status = "already_imported"
                    self._record_attempt(source_file, sha, report)
                    return report
                report.errors.append("batch_id já importado com conteúdo diferente")
                self._record_attempt(source_file, sha, report)
                raise IngestRejected(report)

            plan: list[tuple[str, ProcedureIn, str]] = []
            for proc in batch.procedures:
                csha = _content_sha(proc)
                cur = conn.execute(
                    "SELECT v.version, v.content_sha256 FROM current_procedures c "
                    "JOIN procedure_versions v ON v.id = c.id AND v.version = c.version WHERE c.id = ?",
                    (proc.id,),
                ).fetchone()
                if cur is None:
                    plan.append(("insert", proc, csha))
                    continue
                old, new = _vtuple(cur["version"]), _vtuple(proc.version)
                if new < old:
                    report.errors.append(f"{proc.id}: versão {proc.version} menor que a vigente {cur['version']}")
                elif new == old and csha != cur["content_sha256"]:
                    report.errors.append(f"{proc.id}: versão {proc.version} já existe com conteúdo diferente")
                elif new == old:
                    plan.append(("unchanged", proc, csha))
                else:
                    plan.append(("update", proc, csha))
            if report.errors:
                conn.execute("ROLLBACK")
                self._record_attempt(source_file, sha, report)
                raise IngestRejected(report)

            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            conn.execute(
                "INSERT INTO batches VALUES (?,?,?,?,?,?,?)",
                (batch.batch_id, source_file, sha, batch.published_at, batch.author, now, len(batch.procedures)),
            )
            for action, proc, csha in plan:
                if action == "unchanged":
                    report.unchanged.append(proc.id)
                    continue
                conn.execute(
                    "INSERT INTO procedure_versions VALUES (?,?,?,?,?,?,?,?,?)",
                    (proc.id, proc.version, proc.title, proc.text, proc.team, json.dumps(proc.asset_types),
                     json.dumps(proc.keywords, ensure_ascii=False), batch.batch_id, csha),
                )
                conn.execute(
                    "INSERT INTO current_procedures(id, version) VALUES (?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET version = excluded.version",
                    (proc.id, proc.version),
                )
                conn.execute("DELETE FROM procedures_fts WHERE id = ?", (proc.id,))
                conn.execute(
                    "INSERT INTO procedures_fts(id, title, text, keywords) VALUES (?,?,?,?)",
                    (proc.id, proc.title, proc.text, " ; ".join(proc.keywords)),
                )
                (report.inserted if action == "insert" else report.updated).append(proc.id)
            conn.execute("COMMIT")
        except IngestRejected:
            raise
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
        report.status = "imported"
        self._record_attempt(source_file, sha, report)
        return report

    def _record_attempt(self, source_file: str, sha: str, report: IngestReport) -> None:
        detail = json.dumps(
            {k: getattr(report, k) for k in ("inserted", "updated", "unchanged", "errors")}, ensure_ascii=False
        )
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO ingest_attempts(at, source_file, file_sha256, batch_id, status, detail) VALUES (?,?,?,?,?,?)",
                (datetime.now(timezone.utc).isoformat(timespec="seconds"), source_file, sha, report.batch_id,
                 report.status, detail),
            )

    # ------------------------------------------------------------------ leitura
    def current(self) -> list[Procedure]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT v.* FROM current_procedures c JOIN procedure_versions v "
                "ON v.id = c.id AND v.version = c.version ORDER BY v.id"
            ).fetchall()
        return [self._row(r) for r in rows]

    def get(self, proc_id: str) -> Procedure | None:
        return next((p for p in self.current() if p.id == proc_id), None)

    def batches(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM batches ORDER BY imported_at, batch_id").fetchall()
        return [dict(r) for r in rows]

    def attempts(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM ingest_attempts ORDER BY attempt_id").fetchall()
        return [dict(r) | {"detail": json.loads(r["detail"])} for r in rows]

    def history(self, proc_id: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, version, batch_id, content_sha256 FROM procedure_versions WHERE id = ?", (proc_id,)
            ).fetchall()
        return sorted((dict(r) for r in rows), key=lambda r: _vtuple(r["version"]))

    @staticmethod
    def _row(r: sqlite3.Row) -> Procedure:
        return Procedure(
            id=r["id"], title=r["title"], version=r["version"], text=r["text"], team=r["team"],
            asset_types=tuple(json.loads(r["asset_types"])), keywords=tuple(json.loads(r["keywords"])),
            batch_id=r["batch_id"], content_sha256=r["content_sha256"],
        )

    # ------------------------------------------------------------------ busca
    def search(self, question: str, asset: str | None = None, limit: int = 5) -> list[Hit]:
        """Busca FTS5 (bm25) e cálculo de cobertura ponderada por IDF para abstenção.

        O texto do usuário nunca é interpolado na sintaxe FTS5: só radicais [a-z0-9] viram termos
        com prefixo, unidos por OR.
        """
        terms = query_terms(question)
        if not terms:
            return []
        stems = list(dict.fromkeys(stem(t) for t in terms))
        match = " OR ".join(f'"{s}"*' for s in stems)
        procs = {p.id: p for p in self.current()}
        if not procs:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, bm25(procedures_fts, 0.0, 2.0, 1.0, 1.5) AS rank FROM procedures_fts "
                "WHERE procedures_fts MATCH ? ORDER BY rank LIMIT 50",
                (match,),
            ).fetchall()
        doc_tokens = {pid: set(tokens(f"{p.title} {p.text} {' '.join(p.keywords)}")) for pid, p in procs.items()}
        n_docs = len(procs)

        def matches(stem_: str, toks: set[str]) -> bool:
            return any(t.startswith(stem_) for t in toks)

        idf = {}
        for s in stems:
            df = sum(1 for toks in doc_tokens.values() if matches(s, toks))
            idf[s] = math.log((n_docs + 1) / (df + 0.5))
        total = sum(idf.values()) or 1.0
        asset_type = asset.split("-")[0] if asset else None

        hits: list[Hit] = []
        for row in rows:
            proc = procs.get(row["id"])
            if proc is None:
                continue
            matched = tuple(s for s in stems if matches(s, doc_tokens[proc.id]))
            coverage = sum(idf[s] for s in matched) / total
            asset_match = bool(asset_type and asset_type in proc.asset_types)
            score = coverage + (0.1 if asset_match else 0.0)
            hits.append(Hit(proc, round(coverage, 4), matched, float(row["rank"]), asset_match, round(score, 4)))
        hits.sort(key=lambda h: (-h.score, h.bm25, h.procedure.id))
        return hits[:limit]


def fold_text(text: str) -> str:  # reexport usado pelos testes de qualidade
    return fold(text)
