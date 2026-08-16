import pytest
from app import create_app
from app.extensions import db


def test_unhandled_exception_renders_500_page_without_traceback(app_context):
    test_app = create_app("testing")
    test_app.config["PROPAGATE_EXCEPTIONS"] = False
    test_app.config["DEBUG"] = False

    @test_app.get("/trigger-unhandled-error")
    def trigger_error():
        raise RuntimeError("Database connection dropped unexpectedly.")

    client = test_app.test_client()
    response = client.get("/trigger-unhandled-error")

    # Assert status code is 500
    assert response.status_code == 500

    content = response.get_data(as_text=True)

    # Assert generic 500 error page was rendered
    assert "500 - Internal Server Error" in content
    assert "Something went wrong on our end" in content

    # Assert NO traceback or werkzeug internal information is exposed
    assert "Traceback" not in content
    assert "traceback" not in content
    assert "werkzeug" not in content
    assert "Database connection dropped unexpectedly." not in content


def test_404_error_page(client):
    response = client.get("/non-existent-page-url-404")
    assert response.status_code == 404
    content = response.get_data(as_text=True)
    assert "404 - Page Not Found" in content


def test_event_form_past_start_time_rejected(app):
    from datetime import datetime, timedelta
    from app.forms import EventForm

    with app.test_request_context():
        past_time = datetime.now() - timedelta(days=2)
        form = EventForm(
            data={
                "name": "Past Event",
                "expected_attendance": 50,
                "start_time": past_time,
                "end_time": past_time + timedelta(hours=2),
            }
        )
        assert not form.validate()
        assert "start_time" in form.errors
        assert any("cannot be in the past" in err for err in form.errors["start_time"])
