"""Vercel Python Serverless entrypoint exposing the FastAPI ASGI app."""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

try:
    from app.main import app  # noqa: E402
except Exception as exc:  # pragma: no cover - diagnostic fallback for Vercel startup
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    startup_trace = traceback.format_exc()
    fallback_app = FastAPI(title="Dhaka Transit & Fare Navigator (Startup Diagnostic)")

    @fallback_app.get("/health")
    @fallback_app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"])
    def diagnostic_health(full_path: str = "") -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={
                "status": "startup_error",
                "error": str(exc),
                "base_dir": str(BASE_DIR),
                "traceback": startup_trace,
            },
        )

    app = fallback_app
