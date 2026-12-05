"""The web app: the upload contract, the dashboard's JSON API and the static dashboard in one FastAPI app.
The background worker starts and stops with the server."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import config, db, upload, worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init()
    stop = worker.start() if config.RUN_WORKER else None
    yield
    if stop is not None:
        stop.set()


app = FastAPI(title="Pocket Recorder", lifespan=lifespan)
app.include_router(upload.router)


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}
