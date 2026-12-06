"""Avvio: python -m server.main [--mock] [--config config.yaml]"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from .config import ROOT, load_config
from .llm import make_llm
from .news import News
from .persona import system_prompt
from .pipeline import Engines, Session
from .sensors import watch_serial
from .stt import make_stt
from .tts import make_tts
from .voices import VoiceBank

log = logging.getLogger("pulcinella")


def create_app(cfg: dict) -> FastAPI:
    state: dict = {"session": None}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        log.info("carico i modelli (la prima volta li scarica, può volerci molto)...")
        llm = make_llm(cfg)
        eng = Engines(cfg, make_stt(cfg), llm, make_tts(cfg), VoiceBank(cfg), News(cfg, llm))
        eng.load_hums()
        state["eng"] = eng

        async def presence():
            if state["session"]:
                await state["session"].on_presence()

        async def warmup():
            # il prompt del personaggio + cronaca resta in cache: la prima risposta non parte da zero
            if not cfg["llm"].get("warmup", True) or cfg["mock"]:
                return
            t = time.monotonic()
            try:
                await llm.warmup([{"role": "system", "content": system_prompt(eng.news.context())}, {"role": "user", "content": "..."}])
                log.info("cervello riscaldato in %.1f s", time.monotonic() - t)
            except Exception as e:
                log.warning("riscaldamento non riuscito: %s", e)

        eng.news.on_refresh.append(warmup)
        tasks = [asyncio.create_task(watch_serial(cfg, presence)), asyncio.create_task(warmup())]
        if not cfg["mock"]:
            tasks.append(asyncio.create_task(eng.news.scheduler()))
        log.info("pronto: http://%s:%s", cfg["server"]["host"], cfg["server"]["port"])
        yield
        for t in tasks:
            t.cancel()

    app = FastAPI(lifespan=lifespan)

    @app.get("/api/health")
    async def health():
        s = state["session"]
        return {"ok": True, "state": s.state if s else None, "mock": cfg["mock"]}

    @app.get("/api/news")
    async def news():
        return state["eng"].news.load()

    @app.post("/api/news/refresh")
    async def refresh():
        return await state["eng"].news.refresh()

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        # un solo corpo alla volta: una nuova pagina sostituisce la vecchia
        if state["session"]:
            state["session"].close()
        session = Session(state["eng"], sock.send_json, sock.send_bytes)
        state["session"] = session
        await session.start()
        try:
            while True:
                m = await sock.receive()
                if m["type"] == "websocket.disconnect":
                    break
                if m.get("bytes"):
                    await session.on_audio(m["bytes"])
                elif m.get("text"):
                    await session.on_message(json.loads(m["text"]))
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            session.close()
            if state["session"] is session:
                state["session"] = None

    app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
    return app


def main() -> None:
    ap = argparse.ArgumentParser(description="Pulcinella 2.0")
    ap.add_argument("--mock", action="store_true", help="motori finti, senza GPU né modelli")
    ap.add_argument("--config", default=None)
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--debug", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if a.debug else logging.INFO, format="%(asctime)s %(name)s %(message)s")
    cfg = load_config(a.config, mock=a.mock)
    host = a.host or cfg["server"]["host"]
    port = a.port or cfg["server"]["port"]
    uvicorn.run(create_app(cfg), host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
