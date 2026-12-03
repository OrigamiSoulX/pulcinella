"""Cervello: LLM locale via Ollama, in streaming."""
from __future__ import annotations

import asyncio
import json
import random
import re
from typing import AsyncIterator

import httpx

_SENT = re.compile(r"(.+?[.!?…]+)(?=\s|$)", re.S)
_JUNK = re.compile(r"<think>.*?</think>|\([^)]*\)|\[[^\]]*\]|\*[^*]*\*|[*_#`~]|[\U0001F300-\U0001FAFF☀-➿]", re.S)


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", _JUNK.sub("", text)).strip(" -–—\n")


async def sentences(tokens: AsyncIterator[str]) -> AsyncIterator[str]:
    """Raggruppa lo stream di token in frasi da mandare subito alla voce."""
    buf = ""
    async for t in tokens:
        buf += t
        while True:
            m = _SENT.match(buf.lstrip())
            if not m:
                break
            lead = len(buf) - len(buf.lstrip())
            end = lead + m.end()
            if end >= len(buf):  # la frase potrebbe continuare ("...")
                break
            s = clean(m.group(1))
            buf = buf[end:]
            if len(s) > 1:
                yield s
    s = clean(buf)
    if len(s) > 1:
        yield s


class OllamaLLM:
    def __init__(self, cfg: dict) -> None:
        c = cfg["llm"]
        self.url = c["url"].rstrip("/") + "/api/chat"
        self.model = c["model"]
        self.options = {"temperature": c["temperature"], "num_predict": c["max_tokens"]}
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=5))

    async def stream(self, messages: list[dict]) -> AsyncIterator[str]:
        body = {"model": self.model, "messages": messages, "stream": True, "think": False, "options": self.options}
        async with self.client.stream("POST", self.url, json=body) as r:
            r.raise_for_status()
            async for line in r.aiter_lines():
                if not line:
                    continue
                d = json.loads(line)
                piece = d.get("message", {}).get("content", "")
                if piece:
                    yield piece
                if d.get("done"):
                    break

    async def complete(self, prompt: str, max_tokens: int = 600) -> str:
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "think": False,
            "options": {"temperature": 0.3, "num_predict": max_tokens},
        }
        r = await self.client.post(self.url, json=body)
        r.raise_for_status()
        return r.json()["message"]["content"]


class MockLLM:
    LINES = [
        "Mi chiedete di Napoli come si chiede il prezzo di una cartolina... Io non sono in vendita.",
        "Ogni vicolo ha un B&B, ogni B&B ha una chiave elettronica. Le persone, invece, non hanno più la chiave di casa.",
        "Uno è tutto, tutto è uno. Ma qui ognuno si fa i fatti suoi, e chiama tutto questo identità.",
        "Bella, eh? Pure la ferita è bella, se la guardi dal terrazzo di un albergo.",
        "Non vi dico quello che volete sentire. Quello ve lo vendono già a ogni angolo.",
    ]

    async def stream(self, messages: list[dict]) -> AsyncIterator[str]:
        await asyncio.sleep(0.4)
        for w in random.choice(self.LINES).split(" "):
            await asyncio.sleep(0.04)
            yield w + " "

    async def complete(self, prompt: str, max_tokens: int = 600) -> str:
        return ""


def make_llm(cfg: dict):
    return MockLLM() if cfg["llm"]["engine"] == "mock" else OllamaLLM(cfg)
