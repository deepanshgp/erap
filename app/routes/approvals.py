from flask import Blueprint

approvals_bp = Blueprint("approvals", __name__, url_prefix="/approvals")


@approvals_bp.get("")
@approvals_bp.get("/")
def dashboard():
    return "Approvals Dashboard"


@approvals_bp.post("/<int:step_id>/decide")
def decide(step_id: int):
    return "Decide Step"
