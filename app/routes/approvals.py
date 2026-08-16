from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from app.extensions import db
from app.forms import ApprovalDecisionForm
from app.models import (
    ApprovalScope,
    ApprovalStatus,
    ApprovalStep,
    Department,
    ResourceRequest,
    UserRole,
)
from app.services.allocation_service import approve_step

approvals_bp = Blueprint("approvals", __name__, url_prefix="/approvals")


def _can_decide_step(user, step: ApprovalStep) -> bool:
    is_admin = (
        user.role == UserRole.ADMIN
        or getattr(user.role, "value", None) == "Admin"
    )
    if is_admin:
        return True
    if step.approver_scope == ApprovalScope.OWNING_DEPARTMENT:
        return (
            user.department_id is not None
            and user.department_id == step.approver_department_id
        )
    return False


# Route 21: GET /approvals
@approvals_bp.get("")
@approvals_bp.get("/")
@login_required
def dashboard():
    is_admin = (
        current_user.role == UserRole.ADMIN
        or getattr(current_user.role, "value", None) == "Admin"
    )

    query = (
        ApprovalStep.query.join(ResourceRequest)
        .filter(ApprovalStep.status == ApprovalStatus.PENDING)
    )

    if not is_admin:
        # Scoped to department for faculty advisors / organizers
        if current_user.department_id:
            query = query.filter(
                ApprovalStep.approver_scope == ApprovalScope.OWNING_DEPARTMENT,
                ApprovalStep.approver_department_id == current_user.department_id,
            )
        else:
            query = query.filter(db.false())

    pending_steps = query.order_by(
        ApprovalStep.resource_request_id.asc(),
        ApprovalStep.step_number.asc(),
    ).all()

    form = ApprovalDecisionForm()

    return render_template(
        "approvals/dashboard.html",
        pending_steps=pending_steps,
        form=form,
        is_admin=is_admin,
    )


# Route 22: POST /approvals/<int:step_id>/decide
@approvals_bp.post("/<int:step_id>/decide")
@login_required
def decide(step_id: int):
    step = ApprovalStep.query.get_or_404(step_id)

    if not _can_decide_step(current_user, step):
        abort(403)

    form = ApprovalDecisionForm()

    if form.validate_on_submit():
        decision = form.decision.data
        comments = form.comments.data.strip() if form.comments.data else None

        result = approve_step(
            approval_step_id=step.id,
            approver_user_id=current_user.id,
            decision=decision,
            comments=comments,
        )

        status = result.get("status")

        if status == "pending_approval":
            remaining = result.get("remaining_steps", 1)
            flash(f"Approved — awaiting {remaining} more step(s).", "warning")
            return redirect(url_for("approvals.dashboard"))

        elif status == "allocated":
            flash("Approved and allocated.", "success")
            return redirect(url_for("approvals.dashboard"))

        elif status == "rejected":
            if decision == "rejected":
                flash(f"Request REQ-{step.resource_request_id} rejected.", "error")
            else:
                # Allocation-time failure after final approval (e.g. TOCTOU conflict)
                failures = result.get("failures", [])
                reasons = []
                for f in failures:
                    reasons.extend(f.get("reasons", []))
                reason_str = "; ".join(reasons) if reasons else "Allocation conflict detected."
                flash(f"Approved, but allocation failed at write time: {reason_str}", "error")
            return redirect(url_for("approvals.dashboard"))

        else:
            flash(result.get("message", "Error processing approval decision."), "error")
            return redirect(url_for("approvals.dashboard"))

    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field.capitalize()}: {error}", "error")
        return redirect(url_for("approvals.dashboard"))
