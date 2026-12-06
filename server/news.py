"""Cronaca quotidiana: RSS -> riassunto con l'LLM locale -> data/news.json.

Internet serve solo qui. Se la rete manca si tiene l'ultima versione salvata.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import html
import json
import logging
import re
import xml.etree.ElementTree as ET

import httpx

from .config import resolve
from .persona import SEED_CONTEXT

log = logging.getLogger("pulcinella.news")

SUMMARY_PROMPT = """Titoli di cronaca di oggi da Napoli e Campania:
{items}

Riassumi in 6-10 frasi asciutte, in italiano, i fatti più rilevanti su città, turismo, casa, lavoro, criminalità, cultura e società.
Solo fatti presenti nei titoli. Nessun commento. Nessun nome di vittime, indagati o persone private: descrivi i fatti in modo generale."""


def _text(el, tag: str) -> str:
    x = el.find(tag)
    raw = (x.text or "") if x is not None else ""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw))).strip()


def parse_feed(xml: str, limit: int = 8) -> list[str]:
    root = ET.fromstring(xml)
    out = []
    for it in root.iter("item"):
        title = _text(it, "title")
        if title:
            desc = _text(it, "description")[:220]
            out.append(f"- {title}. {desc}".strip())
        if len(out) >= limit:
            break
    return out


class News:
    def __init__(self, cfg: dict, llm) -> None:
        self.cfg = cfg["news"]
        self.llm = llm
        self.path = resolve(self.cfg["file"])
        self.on_refresh: list = []  # callback async chiamate dopo ogni aggiornamento

    def load(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"updated": None, "text": SEED_CONTEXT, "items": []}

    def context(self) -> str:
        return self.load().get("text") or SEED_CONTEXT

    async def fetch_items(self) -> list[str]:
        items: list[str] = []
        async with httpx.AsyncClient(timeout=10, follow_redirects=True, headers={"User-Agent": "pulcinella/1.0"}) as c:
            results = await asyncio.gather(*(c.get(u) for u in self.cfg["feeds"]), return_exceptions=True)
        for url, r in zip(self.cfg["feeds"], results):
            if isinstance(r, Exception) or r.status_code != 200:
                log.warning("feed non raggiungibile: %s (%s)", url, r if isinstance(r, Exception) else r.status_code)
                continue
            try:
                items += parse_feed(r.text)
            except ET.ParseError as e:
                log.warning("feed non valido: %s (%s)", url, e)
        return items

    async def refresh(self) -> dict:
        items = await self.fetch_items()
        if not items:
            log.warning("nessuna notizia scaricata: tengo la cronaca precedente")
            return self.load()
        text = ""
        try:
            text = (await self.llm.complete(SUMMARY_PROMPT.format(items="\n".join(items[:30])))).strip()
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
        except Exception as e:
            log.warning("riassunto non riuscito (%s): uso i titoli", e)
        data = {
            "updated": dt.datetime.now().isoformat(timespec="minutes"),
            "text": text or "\n".join(items[:12]),
            "items": items,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        log.info("cronaca aggiornata: %d titoli", len(items))
        for cb in self.on_refresh:
            await cb()
        return data

    async def scheduler(self) -> None:
        """Aggiorna all'avvio se la cronaca è vecchia, poi ogni giorno all'ora indicata."""
        updated = self.load().get("updated")
        if not updated or dt.datetime.now() - dt.datetime.fromisoformat(updated) > dt.timedelta(hours=20):
            await self._safe_refresh()
        while True:
            now = dt.datetime.now()
            nxt = now.replace(hour=int(self.cfg["hour"]), minute=0, second=0, microsecond=0)
            if nxt <= now:
                nxt += dt.timedelta(days=1)
            await asyncio.sleep((nxt - now).total_seconds())
            await self._safe_refresh()

    async def _safe_refresh(self) -> None:
        try:
            await self.refresh()
        except Exception as e:
            log.warning("aggiornamento cronaca fallito: %s", e)
