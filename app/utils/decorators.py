from functools import wraps

from flask import abort
from flask_login import current_user, login_required

from app.models import UserRole


def _current_user_is_admin():
    role = getattr(current_user, "role", None)
    return role == UserRole.ADMIN or getattr(role, "value", role) == UserRole.ADMIN.value


def admin_required(view_func):
    @wraps(view_func)
    @login_required
    def wrapped_view(*args, **kwargs):
        if not _current_user_is_admin():
            abort(403)
        return view_func(*args, **kwargs)

    return wrapped_view


def assert_owns_event(event):
    if _current_user_is_admin():
        return
    if event.organizer_id != current_user.id:
        abort(403)
