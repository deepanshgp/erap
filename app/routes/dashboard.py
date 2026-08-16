from flask import Blueprint


dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.get("/")
def index():
    return "OK"
