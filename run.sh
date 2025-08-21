#!/usr/bin/env bash
export UVICORN_PORT=${UVICORN_PORT:-8000}
uvicorn app.main:app --reload --port "$UVICORN_PORT"
