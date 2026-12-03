"""Lettura configurazione: config.yaml sopra config.example.yaml."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_config(path: str | None = None, mock: bool = False) -> dict[str, Any]:
    cfg = yaml.safe_load((ROOT / "config.example.yaml").read_text(encoding="utf-8"))
    user = Path(path) if path else ROOT / "config.yaml"
    if user.exists():
        cfg = _merge(cfg, yaml.safe_load(user.read_text(encoding="utf-8")) or {})
    if mock:
        # tutto finto: per sviluppare senza GPU né modelli
        cfg["stt"]["engine"] = "mock"
        cfg["vad"]["engine"] = "energy"
        cfg["vad"]["threshold"] = 0.02
        cfg["vad"]["threshold_while_speaking"] = 0.06
        cfg["llm"]["engine"] = "mock"
        cfg["tts"]["engine"] = "mock"
    cfg["mock"] = mock
    return cfg


def resolve(p: str) -> Path:
    q = Path(p)
    return q if q.is_absolute() else ROOT / q
