import os
import asyncio
import logging
from pathlib import Path
import logging
from contextlib import asynccontextmanager
from typing import List, Optional, Dict, Any

from fastapi import FastAPI, Request, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import project_storage
import file_analyzer
import template_service

logger = logging.getLogger("main")

_cleanup_task: Optional[asyncio.Task] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting OverBranch Self-Host Project API...")
    # Initialize SQLite database schema
    try:
        from database import init_sqlite_schema
        init_sqlite_schema()
    except Exception as e:
        logger.error(f"Failed to initialize SQLite schema: {e}")

    yield

    logger.info("OverBranch Project API shutting down gracefully...")
    from database import close_db
    try:
        await close_db()
    except Exception as e:
        logger.warning(f"Error closing database pool: {e}")


    try:
        import pdf2latex.llm as pdf_llm
        if getattr(pdf_llm, "_pool", None) is not None:
            pdf_llm._pool.shutdown(wait=False, cancel_futures=True)
            pdf_llm._pool = None
    except Exception as e:
        logger.warning(f"Error shutting down pdf2latex llm pool: {e}")

    logger.info("OverBranch Self-Host shutdown complete.")


app = FastAPI(title="OverBranch Project API", version="1.0.0", lifespan=lifespan)

origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_origin_regex=".*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Trust reverse proxy headers (Cloudflare -> Nginx -> Docker) so request.client.host
# and logs resolve the real visitor IP instead of 127.0.0.1
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=["*"])

from routes.pdf_convert import router as pdf_convert_router
from routes.agent_routes import router as agent_router
from vector_db import router as vector_router

app.include_router(project_storage.router)
app.include_router(vector_router)
app.include_router(template_service.router)
app.include_router(file_analyzer.router, prefix="/api")
app.include_router(pdf_convert_router)
app.include_router(agent_router)

from routes import project_import
from routes import project_export
app.include_router(project_import.router, prefix='/api/projects')
app.include_router(project_export.router, prefix='/api/projects')
from routes import compile_assets
import compiler
app.include_router(compile_assets.router, prefix="/api/projects")
app.include_router(compiler.router, prefix="/api/browser-tex")
app.middleware("http")(compiler.bind_browser)


@app.get("/api/models")
def list_models():
    """
    The models the editor may offer and which one is selected by default.

    The frontend has always fetched this path (``trpc/routers/ai.ts``); until it
    existed the call 404'd and the browser fell back to its own hardcoded list,
    so the default model was really defined in TypeScript. The backend's
    ``provider_router`` is the single source of truth, and this is how it reaches
    the client.
    """
    from providers.router import provider_router

    return provider_router.get_available_models()


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "service": "OverBranch Python Engine",
        "version": "1.0.0",
    }




if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True, proxy_headers=True, forwarded_allow_ips="*")

