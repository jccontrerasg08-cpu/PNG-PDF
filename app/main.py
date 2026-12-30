import hmac
import logging
import os
from pathlib import Path
from shutil import rmtree
from tempfile import mkdtemp

from fastapi import FastAPI, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.background import BackgroundTask
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import settings, telegram_bot_username
from app.converters.base import extract_extension
from app.jobs import ConversionRejected, convert_paths, effective_extensions
from app.telegram import TelegramApi, handle_update

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(
    title=settings.display_name,
    description="Convert photos, Office, SVG, and text to PDF. Web, API, CLI, and Telegram. Files are not stored.",
    version=settings.version,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def _wants_html(request: Request) -> bool:
    return "text/html" in request.headers.get("accept", "")


@app.get("/healthz", tags=["health"])
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz", tags=["health"])
def readyz() -> dict[str, str]:
    return {"status": "ready"}


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/", response_class=HTMLResponse, tags=["web"])
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "supported_extensions": sorted(effective_extensions()),
            "display_name": settings.display_name,
            "telegram_bot_username": telegram_bot_username(),
        },
    )


@app.get("/api/supported-types", tags=["conversion"])
def supported_types() -> dict[str, list[str]]:
    return {"extensions": sorted(effective_extensions())}


@app.post("/api/convert", tags=["conversion"])
async def convert(file: list[UploadFile] = File(...)) -> FileResponse:
    if len(file) > settings.max_upload_files:
        raise HTTPException(status_code=400, detail="Too many files.")

    for upload in file:
        filename = Path(upload.filename or "upload").name
        extension = extract_extension(filename)
        if extension not in effective_extensions():
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"Unsupported file type '{extension}'.",
            )

    temp_dir = Path(mkdtemp(prefix="anythingintopdfbot-"))
    sources: list[Path] = []
    total_size = 0
    try:
        for index, upload in enumerate(file):
            filename = Path(upload.filename or "upload").name
            source = temp_dir / filename
            if source.exists():
                if filename.startswith(".") and Path(filename).suffix == "":
                    source = temp_dir / f"upload-{index}{extract_extension(filename)}"
                else:
                    source = temp_dir / f"{source.stem}-{index}{source.suffix}"

            with source.open("wb") as destination:
                while chunk := await upload.read(1024 * 1024):
                    total_size += len(chunk)
                    if total_size > settings.max_upload_size_bytes:
                        raise HTTPException(status_code=413, detail="Uploaded file is too large.")
                    destination.write(chunk)
            sources.append(source)

        result = convert_paths(sources, temp_dir)
        return FileResponse(
            result.path,
            media_type=result.media_type,
            filename=result.filename,
            background=BackgroundTask(rmtree, temp_dir, ignore_errors=True),
        )
    except HTTPException:
        rmtree(temp_dir, ignore_errors=True)
        raise
    except ConversionRejected as exc:
        rmtree(temp_dir, ignore_errors=True)
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except Exception:
        rmtree(temp_dir, ignore_errors=True)
        raise
    finally:
        for upload in file:
            await upload.close()


@app.post("/telegram/webhook", tags=["telegram"])
async def telegram_webhook(request: Request) -> dict[str, bool]:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise HTTPException(status_code=404, detail="Not found.")
    # The webhook is public. If a bot token is configured, require Telegram's
    # shared secret so forged requests cannot trigger file fetches or bot replies.
    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if not secret:
        raise HTTPException(status_code=503, detail="Telegram webhook secret is not configured.")
    provided = request.headers.get("x-telegram-bot-api-secret-token", "")
    if not hmac.compare_digest(provided.encode("utf-8"), secret.encode("utf-8")):
        raise HTTPException(status_code=403, detail="Forbidden.")
    update = await request.json()
    try:
        handle_update(update, TelegramApi(token))
    except Exception as exc:
        # Do not acknowledge failed work. Telegram can retry non-2xx webhook
        # deliveries; processing is therefore at-least-once until a durable
        # update_id ledger is introduced.
        logger.exception("Telegram webhook update processing failed")
        raise HTTPException(status_code=500, detail="Telegram update processing failed.") from exc
    return {"ok": True}


@app.exception_handler(HTTPException)
def http_exception_handler(request: Request, exc: HTTPException) -> HTMLResponse | JSONResponse:
    if _wants_html(request):
        return templates.TemplateResponse(
            request,
            "error.html",
            {"detail": exc.detail, "status_code": exc.status_code, "display_name": settings.display_name},
            status_code=exc.status_code,
        )
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
