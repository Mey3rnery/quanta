import logging
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import Settings, load_settings
from .core.api import router as core_router
from .core.backup import start_backup_worker
from .db import make_engine, make_sessionmaker, migrate, set_aside_legacy_sqlite
from .equipment.api import router as equipment_router
from .equipment.ical import router as ical_router
from .federation.api import peer_router
from .federation.api import router as federation_router
from .federation.service import start_outbox_worker
from .chat.api import router as chat_router
from .chat.hub import Hub
from .chat.pdf import router as pdf_router
from .mail.api import router as mail_router
from .stickers.api import router as stickers_router
from .calsync.api import router as calsync_router
from .calsync.sync import start_calendar_worker
from .compute.api import ingest_router as compute_ingest_router
from .compute.api import router as compute_router
from .gases.api import router as gases_router
from .data.api import router as data_router
from .export.api import router as export_router
from .tools.api import router as tools_router
from .seminars.api import router as seminars_router
from .inventory.api import router as inventory_router
from .inventory.api import start_inventory_worker
from .inventory.orders import router as orders_router
from .maintenance.api import ingest_router
from .maintenance.api import router as maintenance_router
from .maintenance.service import start_maintenance_worker
from .labs.api import router as labs_router
from .notebook.api import router as notebook_router
from .notebook.refs import router as refs_router
from .notebook.signing import router as signing_router
from .notebook.comments import router as comments_router

# uvicorn.error is the logger uvicorn prints to the terminal
log = logging.getLogger("uvicorn.error")

# Built React app (frontend/ → `npm run build` writes here).
DIST = Path(__file__).parent / "static" / "dist"
mimetypes.add_type("application/manifest+json", ".webmanifest")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    if backup := set_aside_legacy_sqlite(settings.database_url):
        log.warning(
            "Found a database from Quanta 0.1 (incompatible schema). It was kept as %s "
            "and a new database was created.",
            backup,
        )
    engine = make_engine(settings.database_url)
    migrate(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stops = [
            start_outbox_worker(app),  # retries messages to offline partner servers
            start_maintenance_worker(app),  # reminders for due/overdue maintenance plans
            start_calendar_worker(app),  # two-way sync with people's own calendars
            start_inventory_worker(app),  # low stock / expiry alerts
            start_backup_worker(app),  # daily backup zip in <data dir>/backups
        ]
        yield
        for stop in stops:
            stop.set()

    app = FastAPI(title="Quanta", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.sessionmaker = make_sessionmaker(engine)
    app.state.chat_hub = Hub()
    app.include_router(core_router)
    app.include_router(notebook_router)
    app.include_router(refs_router)
    app.include_router(signing_router)
    app.include_router(comments_router)
    app.include_router(labs_router)
    app.include_router(equipment_router)
    app.include_router(ical_router)
    app.include_router(federation_router)
    app.include_router(peer_router)
    app.include_router(maintenance_router)
    app.include_router(ingest_router)
    app.include_router(chat_router)
    app.include_router(pdf_router)
    app.include_router(mail_router)
    app.include_router(stickers_router)
    app.include_router(calsync_router)
    app.include_router(orders_router)
    app.include_router(inventory_router)
    app.include_router(gases_router)
    app.include_router(compute_router)
    app.include_router(compute_ingest_router)
    app.include_router(seminars_router)
    app.include_router(data_router)
    app.include_router(export_router)
    app.include_router(tools_router)

    @app.get("/api/health", include_in_schema=False)
    def health():
        return {"ok": True, "version": __version__}

    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        # Client-side routing: every non-API path serves the React app.
        if path.startswith("api/"):
            return HTMLResponse("not found", status_code=404)
        candidate = (DIST / path).resolve()
        if path and candidate.is_file() and DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
        if (DIST / "index.html").exists():
            return FileResponse(DIST / "index.html")
        return HTMLResponse(
            "<h1>Quanta</h1><p>Frontend not built. Run <code>npm run build</code> in "
            "<code>frontend/</code>, or use the dev server (<code>npm run dev</code>).</p>",
            status_code=503,
        )

    return app
