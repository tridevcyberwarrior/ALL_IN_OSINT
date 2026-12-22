#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Vercel serverless entry — Telegram webhook receiver.
Bot logic bot.py mein hai.
"""

import sys
import os

# api/ folder ko path mein daalo taaki `import bot` mil jaye
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
import asyncio
import logging
from http.server import BaseHTTPRequestHandler

from telegram import Update

import bot as bot_module

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("vercel-entry")

_loop = None
_app_ready = False


def _get_loop():
    global _loop
    if _loop is None or _loop.is_closed():
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    return _loop


async def _ensure_app():
    """Application ko initialize + start karo (cold start pe ek hi baar)."""
    global _app_ready
    app = bot_module.application
    if app is None:
        bot_module._setup_app_sync()  # fallback agar bot.py mein sync builder ho
        app = bot_module.application
    if app is None:
        raise RuntimeError("bot_module.application is None")
    if not getattr(app, "running", False):
        await app.initialize()
        await app.start()
    _app_ready = True
    return app


async def _process_update(update_data: dict):
    """Ek Telegram update ko PTB Application se direct process karo."""
    app = await _ensure_app()
    update = Update.de_json(update_data, app.bot)
    await app.process_update(update)


def _run_update(update_data: dict):
    loop = _get_loop()
    loop.run_until_complete(_process_update(update_data))


class handler(BaseHTTPRequestHandler):
    """Vercel Python function entry."""

    def do_GET(self):
        if self.path in ("/", "", "/webhook"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok", "bot": "alive"}).encode())
            return

        if self.path == "/set-webhook":
            host = self.headers.get("host", "")
            url = f"https://{host}/webhook"
            loop = _get_loop()
            result = loop.run_until_complete(bot_module.set_webhook(url))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(result).encode())
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else b"{}"
            update_data = json.loads(body.decode("utf-8"))
            _run_update(update_data)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
        except Exception as e:
            log.exception("webhook error")
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode())
