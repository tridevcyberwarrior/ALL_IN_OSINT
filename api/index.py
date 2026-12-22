#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Vercel serverless entry — Telegram webhook receiver.
Bot logic bot.py mein hai.
"""

import sys
import os

# Vercel ka module path project root hota hai, api/ nahi.
# Isliye api/ directory ko sys.path mein add karo taaki `import bot` kaam kare.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
import asyncio
import logging
from http.server import BaseHTTPRequestHandler

from telegram import Update

# Ab yeh kaam karega
import bot as bot_module

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("vercel-entry")

# Event loop — Vercel function reuse karta hai, isliye global loop
_loop = None


def _get_loop():
    global _loop
    if _loop is None or _loop.is_closed():
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    return _loop


async def _process_update(update_data: dict):
    """Ek update ko PTB Application ke through process karo."""
    app = bot_module.application
    if app is None:
        log.error("Application not initialized")
        return

    if not app.running:
        await app.initialize()
        await app.start()

    update = Update.de_json(update_data, app.bot)
    await app.update_queue.put(update)


def _run_update(update_data: dict):
    loop = _get_loop()
    loop.run_until_complete(_process_update(update_data))


class handler(BaseHTTPRequestHandler):
    """Vercel Python function entry — HTTP request handler."""

    def do_GET(self):
        # Health check
        if self.path == "/" or self.path == "":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok", "bot": "alive"}).encode())
            return

        # Webhook setup endpoint
        if self.path == "/set-webhook":
            token = bot_module.BOT_TOKEN
            host = self.headers.get("host", "")
            url = f"https://{host}/webhook"
            result = asyncio.get_event_loop().run_until_complete(
                bot_module.set_webhook(url)
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(result).encode())
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        # Telegram webhook POST
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else b"{}"
            update_data = json.loads(body.decode("utf-8"))

            # Process update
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
