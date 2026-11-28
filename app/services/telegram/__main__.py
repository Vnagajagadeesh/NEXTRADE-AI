"""NEXTRADE AI - Telegram Worker package entry point.

Allows starting the background worker via:
    python -m app.services.telegram

This avoids the RuntimeWarning that occurs when running:
    python -m app.services.telegram.worker
because the package __init__.py no longer eagerly imports the worker module.
"""

from app.services.telegram.worker import main

if __name__ == "__main__":
    main()
