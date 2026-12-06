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


def _speakable(s: str) -> str | None:
    """Scarta i pezzi senza parole (es. "...") e mette la maiuscola."""
    if not re.search(r"\w", s):
        return None
    i = next(k for k, ch in enumerate(s) if ch.isalnum())
    return s[:i] + s[i].upper() + s[i + 1 :]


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
            s = _speakable(clean(m.group(1)))
            buf = buf[end:]
            if s:
                yield s
    s = _speakable(clean(buf))
    if s:
        yield s


class OllamaLLM:
    def __init__(self, cfg: dict) -> None:
        c = cfg["llm"]
        self.url = c["url"].rstrip("/") + "/api/chat"
        self.model = c["model"]
        self.options = {
            "temperature": c["temperature"],
            "num_predict": c["max_tokens"],
            "repeat_penalty": 1 + c.get("repetition_penalty", 0.4) / 2,
        }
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

    async def warmup(self, messages: list[dict]) -> None:
        body = {"model": self.model, "messages": messages, "stream": False, "think": False, "options": {"num_predict": 1}}
        (await self.client.post(self.url, json=body)).raise_for_status()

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


class OpenAICompatLLM:
    """Qualsiasi server compatibile OpenAI: llama.cpp (llama-server), LM Studio, vLLM, LocalAI."""

    def __init__(self, cfg: dict) -> None:
        c = cfg["llm"]
        self.url = c["url"].rstrip("/") + "/v1/chat/completions"
        self.model = c["model"]
        self.temperature, self.max_tokens = c["temperature"], c["max_tokens"]
        self.rep = c.get("repetition_penalty", 0.4)
        self.no_think = bool(c.get("no_think"))  # Qwen3: disattiva il ragionamento ad alta voce
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(300, connect=5))

    def _prep(self, messages: list[dict]) -> list[dict]:
        if self.no_think and messages and messages[0]["role"] == "system":
            messages = [{**messages[0], "content": messages[0]["content"] + "\n/no_think"}, *messages[1:]]
        return messages

    async def stream(self, messages: list[dict]) -> AsyncIterator[str]:
        body = {
            "model": self.model,
            "messages": self._prep(messages),
            "stream": True,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "frequency_penalty": self.rep,
            "presence_penalty": self.rep,
        }
        thinking = None  # None: non si sa ancora; True: dentro <think>; False: testo vero
        pending = ""
        async with self.client.stream("POST", self.url, json=body) as r:
            r.raise_for_status()
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                piece = (json.loads(data)["choices"][0].get("delta") or {}).get("content") or ""
                if not piece:
                    continue
                if thinking is False:
                    yield piece
                    continue
                pending += piece
                if thinking is None:
                    if len(pending.lstrip()) < 7 and "<think>".startswith(pending.lstrip()):
                        continue
                    thinking = pending.lstrip().startswith("<think>")
                if thinking:
                    if "</think>" in pending:
                        thinking, piece = False, pending.split("</think>", 1)[1]
                        if piece.strip():
                            yield piece
                    continue
                thinking = False
                yield pending

    async def warmup(self, messages: list[dict]) -> None:
        body = {"model": self.model, "messages": self._prep(messages), "max_tokens": 1}
        (await self.client.post(self.url, json=body)).raise_for_status()

    async def complete(self, prompt: str, max_tokens: int = 600) -> str:
        body = {
            "model": self.model,
            "messages": self._prep([{"role": "system", "content": "Sei un redattore preciso."}, {"role": "user", "content": prompt}]),
            "temperature": 0.3,
            "max_tokens": max_tokens,
        }
        r = await self.client.post(self.url, json=body)
        r.raise_for_status()
        return re.sub(r"<think>.*?</think>", "", r.json()["choices"][0]["message"]["content"], flags=re.S)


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

    async def warmup(self, messages: list[dict]) -> None:
        pass

    async def complete(self, prompt: str, max_tokens: int = 600) -> str:
        return ""


def make_llm(cfg: dict):
    engine = cfg["llm"]["engine"]
    if engine == "mock":
        return MockLLM()
    if engine == "openai":
        return OpenAICompatLLM(cfg)
    return OllamaLLM(cfg)
