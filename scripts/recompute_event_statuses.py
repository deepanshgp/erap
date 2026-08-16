"""
Migration script: recompute all Event statuses based on their current resource requests.

Run once from the project root:
    $env:PYTHONPATH="."; .\venv\Scripts\python scripts\recompute_event_statuses.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

os.environ.setdefault("SECRET_KEY", os.environ.get("SECRET_KEY", "migration-key"))
os.environ.setdefault("DATABASE_URL", os.environ.get("DATABASE_URL", "sqlite:///erap.db"))
os.environ.setdefault("FLASK_ENV", "production")

from app import create_app
from app.extensions import db
from app.models import Event, EventStatus
from app.services.allocation_service import recompute_event_status


def run():
    app = create_app()
    with app.app_context():
        events = Event.query.all()
        updated = []

        for event in events:
            if event.status in (EventStatus.CANCELLED, EventStatus.COMPLETED):
                continue

            old_status = event.status
            recompute_event_status(event)
            new_status = event.status

            if old_status != new_status:
                updated.append((event.id, event.name, old_status.value, new_status.value))

        db.session.commit()

        if updated:
            print(f"Updated {len(updated)} event(s):")
            for eid, name, old, new in updated:
                print(f"  Event #{eid} '{name}':  {old} -> {new}")
        else:
            print("All event statuses are already consistent -- nothing to update.")


if __name__ == "__main__":
    run()
