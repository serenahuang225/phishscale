from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from phishscale import __version__
from phishscale.api.routes import agents, audit, corpora, detectors, orgs, runs
from phishscale.config import get_settings
from phishscale.db import init_db

DEFAULT_WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="PhishScale API",
        version=__version__,
        description="Corpus management, detector connections, benchmark runs, metrics and scorecards.",
        lifespan=lifespan,
    )

    @app.get("/healthz", tags=["health"])
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    for module in (orgs, corpora, detectors, runs, agents, audit):
        app.include_router(module.router, prefix="/v1")

    web_dist = Path(get_settings().web_dist) if get_settings().web_dist else DEFAULT_WEB_DIST
    if (web_dist / "index.html").is_file():
        app.mount("/app", StaticFiles(directory=web_dist, html=True), name="web")

        @app.get("/", include_in_schema=False)
        def root() -> RedirectResponse:
            return RedirectResponse("/app/")

    return app


app = create_app()
