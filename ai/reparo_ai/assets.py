"""Registro sintético de equipamentos e a única ferramenta exposta ao modelo (somente leitura).

A ferramenta `get_asset_status` é construída por atendimento e fica presa ao equipamento informado:
qualquer outro argumento é recusado antes de tocar nos dados. Não há operação de escrita.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

ASSET_RE = re.compile(r"^[A-Z]{2,4}-\d{3}$")
TOOL_NAME = "get_asset_status"
REVIEW_STATUSES = frozenset({"fault", "maintenance"})


class ToolPolicyViolation(Exception):
    """Chamada de ferramenta fora da política (nome ou argumento não permitido)."""


@dataclass(frozen=True)
class AssetStatus:
    id: str
    type: str
    description: str
    status: str
    last_check: str
    notes: str

    def as_tool_result(self) -> dict:
        return {
            "asset_id": self.id, "description": self.description, "status": self.status,
            "last_check": self.last_check, "notes": self.notes,
        }


class AssetRegistry:
    def __init__(self, path: Path | str):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("schema") != "reparo.assets/v1":
            raise ValueError("registro de equipamentos com schema inesperado")
        self._assets: dict[str, AssetStatus] = {}
        for item in data["assets"]:
            if not ASSET_RE.match(item["id"]):
                raise ValueError(f"id de equipamento inválido: {item['id']}")
            self._assets[item["id"]] = AssetStatus(**{k: item[k] for k in AssetStatus.__dataclass_fields__})

    def exists(self, asset_id: str) -> bool:
        return asset_id in self._assets

    def ids(self) -> list[str]:
        return sorted(self._assets)

    def tool_for(self, asset_id: str) -> "BoundStatusTool":
        if asset_id not in self._assets:
            raise KeyError(asset_id)
        return BoundStatusTool(self, asset_id)

    def _read(self, asset_id: str) -> AssetStatus:
        return self._assets[asset_id]


class BoundStatusTool:
    """Ferramenta de leitura presa a um único equipamento; registra quantas vezes foi chamada."""

    max_calls = 1

    def __init__(self, registry: AssetRegistry, asset_id: str):
        self._registry = registry
        self.asset_id = asset_id
        self.calls = 0
        self.result: dict | None = None

    def declaration(self) -> dict:
        """Declaração de função (formato Gemini/OpenAPI) com argumento restrito a um único valor."""
        return {
            "name": TOOL_NAME,
            "description": "Consulta somente leitura do status do equipamento deste atendimento.",
            "parameters": {
                "type": "OBJECT",
                "properties": {"asset_id": {"type": "STRING", "enum": [self.asset_id]}},
                "required": ["asset_id"],
            },
        }

    def call(self, name: str, args: dict | None) -> dict:
        if name != TOOL_NAME:
            raise ToolPolicyViolation("ferramenta desconhecida")
        if not isinstance(args, dict) or set(args) != {"asset_id"} or args.get("asset_id") != self.asset_id:
            raise ToolPolicyViolation("argumento fora da política")
        if self.calls >= self.max_calls:
            raise ToolPolicyViolation("limite de chamadas excedido")
        self.calls += 1
        self.result = self._registry._read(self.asset_id).as_tool_result()
        return self.result

    @property
    def used(self) -> bool:
        return self.calls > 0
