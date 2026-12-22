#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Vercel serverless entry — Telegram webhook receiver (ASGI).
Bot logic api/bot.py mein hai.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
import asyncio
import logging

from telegram import Update

import bot as bot_module

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("vercel-entry")


async def _ensure_app():
    app = bot_module.application
    if app is None:
        app = await bot_module._setup_app()
    elif not getattr(app, "running", False):
        await app.initialize()
        await app.start()
    return app


async def _process_update(update_data: dict):
    app = await _ensure_app()
    update = Update.de_json(update_data, app.bot)
    await app.process_update(update)


async def app(scope, receive, send):
    """Raw ASGI app — no framework needed."""
    if scope["type"] == "lifespan":
        # Vercel lifespan events ignore kar sakta hai
        while True:
            msg = await receive()
            if msg["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif msg["type"] == "lifespan.shutdown":
                await send({"type": "lifespan.shutdown.complete"})
                return

    if scope["type"] != "http":
        return

    method = scope.get("method", "GET")
    path = scope.get("path", "/")

    # Health check
    if method == "GET":
        body = json.dumps({"status": "ok", "bot": "alive"}).encode()
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        })
        await send({"type": "http.response.body", "body": body})
        return

    # Webhook POST
    if method == "POST":
        body_bytes = b""
        more_body = True
        while more_body:
            msg = await receive()
            body_bytes += msg.get("body", b"")
            more_body = msg.get("more_body", False)

        try:
            update_data = json.loads(body_bytes.decode("utf-8") or "{}")
            await _process_update(update_data)
            body = b'{"ok":true}'
            await send({
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            })
            await send({"type": "http.response.body", "body": body})
        except Exception as e:
            log.exception("webhook error")
            err = json.dumps({"error": str(e)}).encode()
            await send({
                "type": "http.response.start",
                "status": 500,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(err)).encode()),
                ],
            })
            await send({"type": "http.response.body", "body": err})
        return

    await send({"type": "http.response.start", "status": 405,
                "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"Method Not Allowed"})
