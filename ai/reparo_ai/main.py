"""Aplicação FastAPI do serviço de IA (loopback, porta 8057).

Rotas:
  GET  /health                 aberto; só estado, sem segredos
  GET  /catalog                X-Internal-Token; [{id,title,version,text,team}] vigentes
  GET  /catalog/provenance     X-Internal-Token; lotes importados e tentativas (aditivo ao contrato)
  POST /answer                 X-Internal-Token; {question,asset,existing_ticket}
"""
from __future__ import annotations

import hmac
import logging
import re
import threading
import uuid
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import __version__
from .assets import AssetRegistry
from .corpus import Catalog
from .providers.base import ProviderRejected, ProviderUnavailable
from .service import AnswerService
from .settings import Settings, load_settings

log = logging.getLogger("reparo_ai")
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: Annotated[str, Field(min_length=3, max_length=600)]
    asset: Annotated[str, Field(pattern=r"^[A-Z]{2,4}-\d{3}$")]
    existing_ticket: Annotated[str | None, Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")] = None


class ApiError(Exception):
    def __init__(self, status: int, code: str, detail: str = "", retry_after: int | None = None):
        self.status, self.code, self.detail, self.retry_after = status, code, detail, retry_after


def build_provider(settings: Settings):
    if settings.provider == "onnx":
        from .providers.onnx_local import OnnxQwenProvider

        return OnnxQwenProvider(settings.onnx_dir, model=settings.onnx_model,
                                max_new_tokens=settings.max_new_tokens, threads=settings.onnx_threads)
    if settings.provider == "gemini":
        from .providers.gemini import GeminiProvider

        return GeminiProvider(settings.gemini_api_key, settings.gemini_model, settings.gemini_timeout_s)
    from .providers.test_double import DeterministicTestDouble

    return DeterministicTestDouble(fail_first=settings.test_double_fail_first)


def create_app(settings: Settings | None = None, provider=None, load_in_background: bool = True) -> FastAPI:
    settings = settings or load_settings()
    provider = provider or build_provider(settings)
    catalog = Catalog(settings.db_path)
    registry = AssetRegistry(settings.assets_path)
    service = AnswerService(catalog, registry, provider, settings.generation_timeout_s, settings.queue_timeout_s)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if load_in_background:
            threading.Thread(target=provider.load, name="model-load", daemon=True).start()
        else:
            provider.load()
        yield

    app = FastAPI(title="Reparo em Fluxo — serviço de IA", version=__version__, lifespan=lifespan,
                  docs_url="/docs", redoc_url=None)
    app.state.settings, app.state.provider, app.state.catalog, app.state.service = settings, provider, catalog, service

    def require_token(x_internal_token: Annotated[str | None, Header()] = None) -> None:
        supplied = (x_internal_token or "").encode()
        if not hmac.compare_digest(supplied, settings.internal_token.encode()):
            raise ApiError(401, "unauthorized")

    @app.middleware("http")
    async def request_id_mw(request: Request, call_next):
        rid = request.headers.get("x-request-id", "")
        request.state.request_id = rid if _REQUEST_ID_RE.match(rid) else uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-Id"] = request.state.request_id
        return response

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        body = {"error": exc.code, "detail": exc.detail, "request_id": getattr(request.state, "request_id", None)}
        return JSONResponse(body, status_code=exc.status, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Não ecoa a entrada do usuário na resposta de erro.
        detail = [{"loc": [str(x) for x in e["loc"]], "msg": e["msg"]} for e in exc.errors()]
        return JSONResponse({"error": "invalid_input", "detail": detail,
                             "request_id": getattr(request.state, "request_id", None)}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        # Corpo malformado (400), rota inexistente (404), método (405): mesmo formato de erro, sem eco.
        code = {400: "invalid_body", 404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return JSONResponse({"error": code, "detail": "", "request_id": getattr(request.state, "request_id", None)},
                            status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.get("/health")
    def health():
        ready, state = provider.ready()
        procs = catalog.current()
        batches = catalog.batches()
        status = "ok" if ready and procs else "degraded"
        return {
            "status": status,
            "provider": provider.id,
            "provider_state": state,
            "catalog": {"procedures": len(procs), "latest_batch": batches[-1]["batch_id"] if batches else None},
            "version": __version__,
        }

    @app.get("/catalog", dependencies=[Depends(require_token)])
    def get_catalog():
        return [p.public() for p in catalog.current()]

    @app.get("/catalog/provenance", dependencies=[Depends(require_token)])
    def get_provenance():
        return {
            "current": [{"id": p.id, "version": p.version, "batch_id": p.batch_id,
                         "content_sha256": p.content_sha256} for p in catalog.current()],
            "batches": catalog.batches(),
            "attempts": catalog.attempts(),
        }

    @app.post("/answer", dependencies=[Depends(require_token)])
    def post_answer(body: AnswerIn, request: Request):
        rid = request.state.request_id
        if not registry.exists(body.asset):
            raise ApiError(422, "unknown_asset", "equipamento não cadastrado")
        try:
            outcome = service.answer(body.question, body.asset, body.existing_ticket, rid)
        except ProviderUnavailable as exc:
            raise ApiError(503, exc.code, "falha transitória do provedor", retry_after=2) from None
        except ProviderRejected as exc:
            raise ApiError(502, exc.code, "provedor recusou a requisição") from None
        return outcome.public(rid)

    return app


def _configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logger = logging.getLogger("reparo_ai")
    if not logger.handlers:
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def app_factory() -> FastAPI:
    """Fábrica usada pelo uvicorn: `uvicorn reparo_ai.main:app_factory --factory`."""
    _configure_logging()
    return create_app()
