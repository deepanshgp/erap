import os

from flask import Flask

from app.config import config_by_name
from app.extensions import csrf, db, login_manager, migrate
from app.routes.approvals import approvals_bp
from app.routes.auth import auth_bp
from app.routes.availability import availability_bp
from app.routes.dashboard import dashboard_bp
from app.routes.events import events_bp
from app.routes.requests import requests_bp
from app.routes.resources import resources_bp


def create_app(config_name=None):
    app = Flask(__name__)
    config_key = config_name or os.getenv("FLASK_ENV", "development")
    app.config.from_object(config_by_name[config_key])

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    login_manager.init_app(app)

    from app import models  # noqa: F401

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(events_bp)
    app.register_blueprint(resources_bp)
    app.register_blueprint(requests_bp)
    app.register_blueprint(availability_bp)
    app.register_blueprint(approvals_bp)
    app.register_blueprint(auth_bp)

    from app.cli import register_cli

    register_cli(app)

    return app
