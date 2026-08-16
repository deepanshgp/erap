import os
import pytest
from werkzeug.security import generate_password_hash, check_password_hash

os.environ["SECRET_KEY"] = "test-secret"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["FLASK_ENV"] = "testing"

from app import create_app
from app.extensions import db
from app.models import Department, User, UserRole


@pytest.fixture()
def app_and_users():
    app = create_app("testing")
    app.config["WTF_CSRF_ENABLED"] = False

    with app.app_context():
        db.create_all()
        dept = Department(name="Computer Science", code="CSE")
        db.session.add(dept)
        db.session.commit()

        admin = User(
            name="Admin User",
            email="admin@erap.edu",
            password_hash=generate_password_hash("admin-pass"),
            role=UserRole.ADMIN,
        )
        organizer = User(
            name="Organizer User",
            email="organizer@erap.edu",
            password_hash=generate_password_hash("organizer-pass"),
            role=UserRole.ORGANIZER,
            department_id=dept.id,
        )
        db.session.add_all([admin, organizer])
        db.session.commit()

        yield app, admin.id, organizer.id, dept.id

        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app_and_users):
    app, _, _, _ = app_and_users
    return app.test_client()


def _login(client, email="admin@erap.edu", password="admin-pass"):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=True)


def test_admin_index_displays_users(client, app_and_users):
    _login(client, "admin@erap.edu", "admin-pass")
    response = client.get("/admin/")
    assert response.status_code == 200
    assert b"User Accounts" in response.data
    assert b"admin@erap.edu" in response.data
    assert b"organizer@erap.edu" in response.data


def test_organizer_cannot_access_user_management(client, app_and_users):
    _login(client, "organizer@erap.edu", "organizer-pass")
    response = client.get("/admin/users/new")
    assert response.status_code == 403


def test_create_user(client, app_and_users):
    app, _, _, dept_id = app_and_users
    _login(client, "admin@erap.edu", "admin-pass")

    response = client.post(
        "/admin/users/new",
        data={
            "name": "New Professor",
            "email": "prof@erap.edu",
            "password": "securepassword",
            "role": "Organizer",
            "department_id": str(dept_id),
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"prof@erap.edu" in response.data

    with app.app_context():
        u = User.query.filter_by(email="prof@erap.edu").first()
        assert u is not None
        assert u.name == "New Professor"
        assert u.role == UserRole.ORGANIZER
        assert u.department_id == dept_id
        assert check_password_hash(u.password_hash, "securepassword")


def test_edit_user_and_password(client, app_and_users):
    app, _, organizer_id, _ = app_and_users
    _login(client, "admin@erap.edu", "admin-pass")

    response = client.post(
        f"/admin/users/{organizer_id}/edit",
        data={
            "name": "Updated Organizer Name",
            "email": "updated.org@erap.edu",
            "role": "Admin",
            "department_id": "0",
            "password": "brandnewpassword",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        u = User.query.get(organizer_id)
        assert u.name == "Updated Organizer Name"
        assert u.email == "updated.org@erap.edu"
        assert u.role == UserRole.ADMIN
        assert u.department_id is None
        assert check_password_hash(u.password_hash, "brandnewpassword")


def test_admin_cannot_delete_self(client, app_and_users):
    app, admin_id, _, _ = app_and_users
    _login(client, "admin@erap.edu", "admin-pass")

    response = client.post(f"/admin/users/{admin_id}/delete", follow_redirects=True)
    assert response.status_code == 200
    assert b"You cannot delete your own admin account" in response.data

    with app.app_context():
        admin = User.query.get(admin_id)
        assert admin is not None


def test_delete_other_user(client, app_and_users):
    app, _, organizer_id, _ = app_and_users
    _login(client, "admin@erap.edu", "admin-pass")

    response = client.post(f"/admin/users/{organizer_id}/delete", follow_redirects=True)
    assert response.status_code == 200
    assert b"deleted successfully" in response.data

    with app.app_context():
        organizer = User.query.get(organizer_id)
        assert organizer is None
