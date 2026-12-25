"""Vercel entry point: Vercel's Python runtime serves the ASGI app named `app` from this file.

Settings for Vercel (set in the project's environment variables): GMAIL_SCHEDULER_ENABLED=false (Vercel Cron calls
/api/v1/cron/gmail-sync instead), ENRICHMENT_ASYNC=false (no work after the response), DB_POOL_SIZE=2.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.main import app, prepare  # noqa: E402

prepare()  # production check + migrations at cold start, in case the runtime sends no lifespan events

__all__ = ["app"]
