from datetime import datetime, timedelta
from werkzeug.datastructures import MultiDict

from app.forms import (
    ApprovalDecisionForm,
    EventForm,
    ResourceForm,
    ResourceRequestForm,
)


def test_event_form_missing_required_fields(app):
    with app.test_request_context():
        form = EventForm(data={})
        assert not form.validate()
        assert "name" in form.errors
        assert "expected_attendance" in form.errors
        assert "start_time" in form.errors
        assert "end_time" in form.errors


def test_event_form_rejects_end_time_before_or_equal_to_start_time(app):
    with app.test_request_context():
        # End before start
        form1 = EventForm(
            data={
                "name": "Invalid Event 1",
                "expected_attendance": 100,
                "start_time": datetime(2026, 9, 20, 14, 0),
                "end_time": datetime(2026, 9, 20, 10, 0),
            }
        )
        assert not form1.validate()
        assert "end_time" in form1.errors
        assert any("strictly after" in err for err in form1.errors["end_time"])

        # End equal to start
        form2 = EventForm(
            data={
                "name": "Invalid Event 2",
                "expected_attendance": 100,
                "start_time": datetime(2026, 9, 20, 10, 0),
                "end_time": datetime(2026, 9, 20, 10, 0),
            }
        )
        assert not form2.validate()
        assert "end_time" in form2.errors
        assert any("strictly after" in err for err in form2.errors["end_time"])


def test_event_form_valid_data(app):
    with app.test_request_context():
        form = EventForm(
            data={
                "name": "Valid Annual Gala",
                "expected_attendance": 250,
                "start_time": datetime(2026, 9, 20, 10, 0),
                "end_time": datetime(2026, 9, 20, 14, 0),
                "hosting_department_id": None,
            }
        )
        assert form.validate()


def test_resource_form_missing_required_fields_and_negative_capacity(app):
    with app.test_request_context():
        form = ResourceForm(formdata=MultiDict({}))
        assert not form.validate()
        assert "name" in form.errors
        assert "type" in form.errors

        form_neg = ResourceForm(
            formdata=MultiDict(
                {
                    "name": "Hall A",
                    "type": "Auditorium",
                    "capacity": "-10",
                }
            )
        )
        assert not form_neg.validate()
        assert "capacity" in form_neg.errors


def test_resource_form_valid_data(app):
    with app.test_request_context():
        form = ResourceForm(
            data={
                "name": "Main Projector",
                "type": "Projector",
                "capacity": None,
                "is_active": True,
            }
        )
        assert form.validate()


def test_resource_request_form_missing_and_time_validation(app):
    with app.test_request_context():
        # Missing fields
        form = ResourceRequestForm(data={})
        assert not form.validate()
        assert "requested_start" in form.errors
        assert "requested_end" in form.errors

        # End before start
        form_time = ResourceRequestForm(
            data={
                "requested_start": datetime(2026, 9, 20, 14, 0),
                "requested_end": datetime(2026, 9, 20, 10, 0),
            }
        )
        assert not form_time.validate()
        assert "requested_end" in form_time.errors


def test_approval_decision_form_validation(app):
    with app.test_request_context():
        # Missing decision
        form1 = ApprovalDecisionForm(data={})
        assert not form1.validate()
        assert "decision" in form1.errors

        # Approved decision without comments is valid
        form_app = ApprovalDecisionForm(
            data={
                "decision": "approved",
                "comments": "",
            }
        )
        assert form_app.validate()

        # Rejected decision without comments is invalid
        form_rej_no_comment = ApprovalDecisionForm(
            data={
                "decision": "rejected",
                "comments": "",
            }
        )
        assert not form_rej_no_comment.validate()
        assert "comments" in form_rej_no_comment.errors
        assert any("Comments are required" in err for err in form_rej_no_comment.errors["comments"])

        # Rejected decision with comments is valid
        form_rej_with_comment = ApprovalDecisionForm(
            data={
                "decision": "rejected",
                "comments": "Resource is reserved for annual department exam.",
            }
        )
        assert form_rej_with_comment.validate()
