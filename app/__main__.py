"""Starts the server with `python -m app`. It listens on every network interface, so the recorder on
the same hotspot can reach it at http://<laptop-ip>:8000."""

import uvicorn

from app import config

uvicorn.run("app.main:app", host=config.HOST, port=config.PORT)
