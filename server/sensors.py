"""Opzionale: Arduino con sensore di presenza su porta seriale.

L'Arduino scrive una riga "PRESENZA" quando qualcuno si avvicina (vedi hardware/arduino/presenza).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable

log = logging.getLogger("pulcinella.sensors")


async def watch_serial(cfg: dict, on_presence: Callable[[], Awaitable[None]]) -> None:
    port = cfg["sensors"].get("serial")
    if not port:
        return
    try:
        import serial  # pyserial
    except ImportError:
        log.warning("pyserial non installato: sensore disattivato")
        return
    loop = asyncio.get_running_loop()
    while True:
        try:
            with serial.Serial(port, cfg["sensors"]["baud"], timeout=1) as s:
                log.info("sensore collegato su %s", port)
                while True:
                    line = (await loop.run_in_executor(None, s.readline)).decode(errors="ignore").strip()
                    if line.upper().startswith("PRESENZA"):
                        await on_presence()
        except Exception as e:
            log.warning("sensore non disponibile (%s): riprovo tra 10 s", e)
            await asyncio.sleep(10)
