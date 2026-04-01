#!/usr/bin/env python3
"""
AIOS Web Dashboard Server
FastAPI-based web interface for AIOS.
Serves the dashboard UI and proxies API calls to the daemon.
"""

import asyncio
import json
import logging
import os
import socket
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

logger = logging.getLogger("aios.dashboard")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
SOCKET_PATH = AIOS_DIR / "daemon.sock"
DASHBOARD_DIR = Path(__file__).parent

app = FastAPI(title="AIOS Dashboard")


async def send_to_daemon(request: dict) -> dict:
    """Send a request to the AIOS daemon via Unix socket."""
    try:
        reader, writer = await asyncio.open_unix_connection(str(SOCKET_PATH))
        payload = json.dumps(request).encode()
        writer.write(payload)
        await writer.drain()

        chunks = []
        while True:
            chunk = await asyncio.wait_for(reader.read(65536), timeout=120)
            if not chunk:
                break
            chunks.append(chunk)
        writer.close()

        return json.loads(b"".join(chunks).decode())
    except Exception as e:
        logger.error(f"Dashboard daemon communication error: {e}")
        return {"error": str(e)}


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    html_path = DASHBOARD_DIR / "index.html"
    if html_path.exists():
        return HTMLResponse(content=html_path.read_text())
    return HTMLResponse("<h1>AIOS Dashboard</h1><p>index.html not found</p>")


@app.get("/api/status")
async def api_status():
    result = await send_to_daemon({"action": "status"})
    return JSONResponse(result)


@app.get("/api/models")
async def api_models():
    result = await send_to_daemon({"action": "models"})
    return JSONResponse(result)


@app.post("/api/query")
async def api_query(request: Request):
    data = await request.json()
    prompt = data.get("prompt", "")
    result = await send_to_daemon({"action": "query", "prompt": prompt})
    return JSONResponse(result)


@app.get("/api/memory")
async def api_memory():
    result = await send_to_daemon({"action": "memory", "op": "list"})
    return JSONResponse(result)


def run_dashboard(host: str = "127.0.0.1", port: int = 8765):
    import uvicorn
    logger.info(f"Dashboard starting at http://{host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    run_dashboard()
