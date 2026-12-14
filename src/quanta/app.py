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
from .core.updates import router as updates_router
from .core.backup import keep_before_update, start_backup_worker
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
from .data.watch import bridge_router, start_watch_worker
from .data.watch import router as watch_router
from .export.api import router as export_router
from .tools.api import router as tools_router
from .seminars.api import router as seminars_router
from .inventory.api import router as inventory_router
from .inventory.api import start_inventory_worker
from .inventory.orders import router as orders_router
from .inventory.samples import router as samples_router
from .inventory.usage import router as usage_router
from .inventory.waste import router as waste_router
from .research.home import router as home_router
from .research.people import router as people_router
from .research.projects import router as projects_router
from .research.reminders import start_reminder_worker
from .team.board import router as board_router
from .team.funds import router as funds_router
from .team.safety import router as safety_router
from .team.trainings import router as trainings_router
from .maintenance.api import ingest_router
from .maintenance.api import router as maintenance_router
from .maintenance.service import start_maintenance_worker
from .hub.api import app_router as hub_app_router
from .hub.api import router as hub_router
from .hub.service import Hub as LabHub
from .labs.api import router as labs_router
from .notebook.api import router as notebook_router
from .notebook.handover import router as handover_router
from .notebook.offline import router as offline_router
from .notebook.pages import router as pages_router
from .notebook.refs import router as refs_router
from .notebook.signing import router as signing_router
from .budgets.api import router as budgets_router
from .budgets.requests import router as budget_requests_router
from .budgets.suppliers import router as suppliers_router
from .instruments.api import router as instruments_router, start_instrument_worker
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
    keep_before_update(settings)
    migrate(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stops = [
            start_outbox_worker(app),  # retries messages to offline partner servers
            start_maintenance_worker(app),  # reminders for due/overdue maintenance plans
            start_calendar_worker(app),  # two-way sync with people's own calendars
            start_inventory_worker(app),  # low stock / expiry alerts
            start_watch_worker(app),  # folders where instruments save their files
            start_instrument_worker(app),  # instruments read from time to time
            start_reminder_worker(app),  # deadlines, trainings, documents, loans, funds
            start_backup_worker(app),  # daily backup zip in <data dir>/backups
        ]
        yield
        for stop in stops:
            stop.set()

    app = FastAPI(title="Quanta", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.sessionmaker = make_sessionmaker(engine)
    app.state.chat_hub = Hub()
    app.state.hub = LabHub(settings)
    app.include_router(core_router)
    app.include_router(updates_router)
    app.include_router(hub_app_router)
    app.include_router(hub_router)
    app.include_router(instruments_router)
    app.include_router(budgets_router)
    app.include_router(budget_requests_router)
    app.include_router(suppliers_router)
    app.include_router(notebook_router)
    app.include_router(handover_router)
    app.include_router(pages_router)
    app.include_router(offline_router)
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
    app.include_router(samples_router)
    app.include_router(usage_router)
    app.include_router(waste_router)
    app.include_router(inventory_router)
    app.include_router(gases_router)
    app.include_router(compute_router)
    app.include_router(compute_ingest_router)
    app.include_router(seminars_router)
    app.include_router(data_router)
    app.include_router(watch_router)
    app.include_router(bridge_router)
    app.include_router(export_router)
    app.include_router(tools_router)
    for router in (home_router, projects_router, people_router, trainings_router, board_router, safety_router, funds_router):
        app.include_router(router)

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
