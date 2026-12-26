"""Request verification in the initiating browser. No local TeX execution."""
import asyncio
import base64
import os
import re
import secrets
import threading
from contextvars import ContextVar
from pathlib import Path
from typing import Iterable, List, Optional

from fastapi import APIRouter, HTTPException, Response
from latex_diagnostics import parse_tex_errors

_TEMPLATE_ROOTS_CACHE = None
browser_id = ContextVar("browser_id", default="")
router = APIRouter()
cancel_token = ContextVar("cancel_token", default=None)
_pending = {}
_lock = threading.Lock()


async def bind_browser(request, call_next):
    token = browser_id.set(request.headers.get("x-ob-browser", ""))
    try:
        return await call_next(request)
    finally:
        browser_id.reset(token)


@router.get("/verification")
async def next_request():
    owner = browser_id.get()
    if not owner:
        raise HTTPException(400)
    for _ in range(80):
        with _lock:
            for key, (channel, data, event, result) in _pending.items():
                if owner == channel and not event.is_set():
                    return {"id": key, **data}
        await asyncio.sleep(.25)
    return Response(status_code=204)


@router.post("/verification/{key}")
async def complete(key: str, payload: dict):
    with _lock:
        item = _pending.get(key)
        if not item or item[0] != browser_id.get() or item[2].is_set():
            raise HTTPException(409)
        item[3].update(payload)
        item[2].set()
    return {"ok": True}


def update_job_browser(job_id, cancel=False):
    """Allow an owned PDF import to resume on a newly attached tab."""
    with _lock:
        for key, (owner, data, event, result) in list(_pending.items()):
            if data.get("job") != job_id:
                continue
            if cancel:
                result.update(log="Conversion cancelled.")
                event.set()
            elif browser_id.get():
                _pending[key] = browser_id.get(), data, event, result


def compile_latex(latex_code, engine="pdfLaTeX", project_id=None, files=None,
                  active_file=None, timeout_seconds=120, **kwargs):
    owner = browser_id.get()
    if not owner:
        raise RuntimeError("Verification requires an open browser.")
    key = secrets.token_urlsafe()
    event = threading.Event()
    result = {}
    inputs = {}
    if project_id:
        from routes.project_export import project_files
        from project_storage import get_supabase_client
        disk, texts = project_files(project_id, get_supabase_client(), compile_assets=True)
        inputs.update({name: path.read_bytes() for name, path in disk.items()})
        inputs.update({name: text.encode() for name, text in texts.items()})
    encoded = {name: base64.b64encode(data).decode() for name, data in inputs.items()}
    encoded.update({f["filename"]: f["data"] for f in files or []})
    data = dict(main=active_file or "main.tex", source=latex_code, files=encoded,
                engine=engine, project=project_id, job=kwargs.get("job_id"))
    with _lock:
        _pending[key] = owner, data, event, result
    try:
        token = cancel_token.get() if not data["job"] else None
        for _ in range(max(1200, int(timeout_seconds or 0))):
            if event.wait(1):
                break
            if token and token.is_cancelled():
                raise RuntimeError("Verification cancelled.")
        else:
            raise TimeoutError("Browser verification timed out.")
    finally:
        with _lock:
            _pending.pop(key, None)
    log = result.get("log", "")
    pdf = result.get("pdf")
    errors = [e.message for e in parse_tex_errors(log)]
    if not pdf and not errors:
        errors = [log[-1500:] or "Browser verification failed"]
    return dict(success=bool(pdf and not errors), pdf_base64=pdf, errors=errors,
                log=log, raw_log=log, error_log=log if errors else "")


def probe(src, extra_files, timeout):
    files = [dict(filename=name, data=base64.b64encode(text.encode()).decode())
             for name, text in (extra_files or {}).items()]
    return compile_latex(src, files=files, timeout_seconds=timeout)["log"]


def is_heavy_document(latex_code: str, extra_sources: Optional[Iterable[str]] = None) -> bool:
    """
    Documents with lots of TikZ/pgfplots or great length need a longer budget.

    ``extra_sources`` are the project's other ``.tex`` files. They matter more
    than the main file does: a real thesis has a main.tex of thirty lines that
    does nothing but ``\\input`` its chapters, so judged on that file alone the
    heaviest document in the project looks like the lightest one there is, gets
    the short budget, and times out.
    """
    code = latex_code or ""
    if extra_sources:
        code = code + "\n" + "\n".join(src or "" for src in extra_sources)
    if len(code) > 60000:
        return True
    if "pgfplots" in code or r"\addplot" in code:
        return True
    if (code.count(r"\begin{tikzpicture}") + code.count(r"\tikz")) >= 6:
        return True
    return False


def get_template_roots() -> List[Path]:
    global _TEMPLATE_ROOTS_CACHE
    if _TEMPLATE_ROOTS_CACHE is not None:
        return _TEMPLATE_ROOTS_CACHE
    templates_base_dir = Path(os.path.join(os.path.dirname(__file__), "templates")).resolve()
    template_roots = []
    if templates_base_dir.exists():
        for category_dir in sorted(templates_base_dir.iterdir()):
            if not category_dir.is_dir():
                continue
            if list(category_dir.glob("*.tex")):
                template_roots.append(category_dir)
            else:
                for tmpl_dir in sorted(category_dir.iterdir()):
                    if tmpl_dir.is_dir() and list(tmpl_dir.glob("*.tex")):
                        template_roots.append(tmpl_dir)
    _TEMPLATE_ROOTS_CACHE = template_roots
    return _TEMPLATE_ROOTS_CACHE

def find_matched_template_roots(latex_code: str) -> List[Path]:
    """
    Finds all template directories whose assets (.cls, .sty, images, inputs)
    are referenced by the given LaTeX document.
    """
    code = latex_code or ""
    template_roots = get_template_roots()
    if not template_roots:
        return []

    # Extract themes, classes, packages, inputs, images
    theme_matches = set(re.findall(r"\\usetheme(?:\[[^\]]*\])?\{([a-zA-Z0-9_-]+)\}", code))
    color_theme_matches = set(re.findall(r"\\usecolortheme(?:\[[^\]]*\])?\{([a-zA-Z0-9_-]+)\}", code))
    font_theme_matches = set(re.findall(r"\\usefonttheme(?:\[[^\]]*\])?\{([a-zA-Z0-9_-]+)\}", code))
    inner_theme_matches = set(re.findall(r"\\useinnertheme(?:\[[^\]]*\])?\{([a-zA-Z0-9_-]+)\}", code))
    outer_theme_matches = set(re.findall(r"\\useoutertheme(?:\[[^\]]*\])?\{([a-zA-Z0-9_-]+)\}", code))
    doc_classes = set(re.findall(r"\\documentclass(?:\[[^\]]*\])?\{([a-zA-Z0-9_-]+)\}", code))

    pkg_blocks = re.findall(r"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{([^}]+)\}", code)
    pkgs = set()
    for block in pkg_blocks:
        for p in block.split(","):
            clean_p = p.strip()
            if clean_p:
                pkgs.add(clean_p)

    input_matches = set(re.findall(r"\\(?:input|include)\{([^}]+)\}", code))
    graphics_matches = set(re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", code))
    graphics_basenames = {Path(g).name for g in graphics_matches}
    graphics_stems = {Path(g).stem for g in graphics_matches}

    matched_roots: List[Path] = []
    for tmpl_root in template_roots:
        tmpl_files = {
            f.name
            for f in tmpl_root.rglob("*")
            if f.is_file() and f.name not in ("main.tex", "metadata.json", "thumbnail.png")
        }
        matched = False
        for tf_name in tmpl_files:
            stem = Path(tf_name).stem
            # Document class match
            if tf_name.endswith(".cls") and stem in doc_classes:
                matched = True
                break
            # Package match
            if tf_name.endswith(".sty") and stem in pkgs:
                matched = True
                break
            # Beamer themes match
            if tf_name.endswith(".sty") and stem.startswith("beamertheme") and stem[11:] in theme_matches:
                matched = True
                break
            if tf_name.endswith(".sty") and stem.startswith("beamercolortheme") and stem[16:] in color_theme_matches:
                matched = True
                break
            if tf_name.endswith(".sty") and stem.startswith("beamerfonttheme") and stem[15:] in font_theme_matches:
                matched = True
                break
            if tf_name.endswith(".sty") and stem.startswith("beamerinnertheme") and stem[15:] in inner_theme_matches:
                matched = True
                break
            if tf_name.endswith(".sty") and stem.startswith("beameroutertheme") and stem[15:] in outer_theme_matches:
                matched = True
                break
            # Input / include file match
            if any(tf_name == inp or tf_name == f"{inp}.tex" or stem == inp for inp in input_matches):
                matched = True
                break
            # Graphic image file match
            if tf_name in graphics_basenames or stem in graphics_stems:
                matched = True
                break

        if matched:
            matched_roots.append(tmpl_root)

    return matched_roots


def load_project_text_file(project_id: Optional[str], rel_path: str = "main.tex") -> Optional[str]:
    """
    Current text of one of a project's files — the uploads directory first, then
    Supabase's ``latex_documents`` (the same two places ``compile_latex`` reads
    project files from) — or None when it cannot be found.
    """
    if not project_id or not str(project_id).strip():
        return None
    pid = str(project_id).strip()
    safe_project = re.sub(r'[^a-zA-Z0-9_-]', '_', pid)
    base = Path(os.getenv("UPLOADS_BASE_DIR", os.path.join(os.path.dirname(__file__), "..", "uploads", "projects"))).resolve()
    project_dir = (base / safe_project).resolve()
    candidate = (project_dir / rel_path).resolve()
    if candidate.is_relative_to(project_dir) and candidate.is_file():
        try:
            return candidate.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            pass
    try:
        from project_storage import get_supabase_client
        supabase = get_supabase_client()
        if supabase:
            res = (supabase.table("latex_documents").select("raw_code")
                   .eq("project_id", pid).eq("file_path", rel_path).execute())
            raw = (res.data or [{}])[0].get("raw_code")
            if raw and not str(raw).startswith("[Binary Asset:"):
                return raw
    except Exception:
        pass
    return None
