import os

from flask import Flask, flash, render_template
from werkzeug.exceptions import HTTPException

from app.config import config_by_name
from app.extensions import csrf, db, login_manager, migrate
from app.routes.admin import admin_bp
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
    config_cls = config_by_name[config_key]
    app.config.from_object(config_cls)

    # Run config-specific startup validation (e.g. ProductionConfig.init_app)
    if hasattr(config_cls, "init_app"):
        config_cls.init_app(app)

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"

    from app import models  # noqa: F401
    from app.models import User

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    app.register_blueprint(admin_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(events_bp)
    app.register_blueprint(resources_bp)
    app.register_blueprint(requests_bp)
    app.register_blueprint(availability_bp)
    app.register_blueprint(approvals_bp)
    app.register_blueprint(auth_bp)

    from app.cli import register_cli

    register_cli(app)

    @app.after_request
    def add_header(response):
        # Prevent browser back/forward cache from displaying stale authenticated views after logout
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response

    @app.template_filter("reject_key")
    def reject_key(d, key):
        if not isinstance(d, dict):
            return d
        res = dict(d)
        res.pop(key, None)
        return res

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("errors/400.html"), 400

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(Exception)
    def handle_unexpected_error(e):
        app.logger.exception(e)
        if isinstance(e, HTTPException):
            return e
        db.session.rollback()
        flash("Something went wrong on our end. Please try again.", "error")
        return render_template("errors/500.html"), 500

    return app
