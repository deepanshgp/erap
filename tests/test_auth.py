import os

import pytest
from flask_login import login_required
from werkzeug.security import generate_password_hash

os.environ["SECRET_KEY"] = "test-secret"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["FLASK_ENV"] = "testing"

from app import create_app
from app.extensions import db
from app.models import User, UserRole
from app.utils.decorators import admin_required


@pytest.fixture()
def app_context():
    app = create_app("testing")

    @app.get("/protected-test")
    @login_required
    def protected_test():
        return "protected"

    @app.get("/admin-test")
    @admin_required
    def admin_test():
        return "admin"

    with app.app_context():
        db.create_all()
        admin = User(
            name="Admin User",
            email="admin@example.edu",
            password_hash=generate_password_hash("admin-pass"),
            role=UserRole.ADMIN,
        )
        organizer = User(
            name="Organizer User",
            email="organizer@example.edu",
            password_hash=generate_password_hash("organizer-pass"),
            role=UserRole.ORGANIZER,
        )
        db.session.add_all([admin, organizer])
        db.session.commit()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app_context):
    return app_context.test_client()


def test_successful_login_redirects_to_next_url(client):
    response = client.post(
        "/login?next=/protected-test",
        data={"email": "admin@example.edu", "password": "admin-pass"},
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/protected-test")

    protected_response = client.get("/protected-test")
    assert protected_response.status_code == 200
    assert protected_response.get_data(as_text=True) == "protected"


def test_wrong_password_shows_error_and_does_not_log_in(client):
    response = client.post(
        "/login",
        data={"email": "admin@example.edu", "password": "wrong-pass"},
    )

    assert response.status_code == 200
    assert "Invalid email or password." in response.get_data(as_text=True)

    protected_response = client.get("/protected-test")
    assert protected_response.status_code == 302
    assert "/login" in protected_response.headers["Location"]


def test_unauthenticated_login_required_route_redirects_to_login(client):
    response = client.get("/protected-test")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_non_admin_request_to_admin_required_route_returns_403(client):
    client.post(
        "/login",
        data={"email": "organizer@example.edu", "password": "organizer-pass"},
    )

    response = client.get("/admin-test")

    assert response.status_code == 403
    assert "Forbidden" in response.get_data(as_text=True)
