from flask import Blueprint

availability_bp = Blueprint("availability", __name__, url_prefix="/availability")


@availability_bp.get("")
@availability_bp.get("/")
def checker():
    return "Availability Checker"


@availability_bp.get("/check")
def check_json():
    return {"available": True}
