from flask_wtf import FlaskForm
from wtforms import (
    DateTimeLocalField,
    IntegerField,
    SelectField,
    StringField,
    SubmitField,
)
from wtforms.validators import (
    DataRequired,
    Length,
    NumberRange,
    Optional,
    ValidationError,
)


class EventForm(FlaskForm):
    name = StringField(
        "Event Name",
        validators=[
            DataRequired(message="Event name is required."),
            Length(max=200, message="Event name must not exceed 200 characters."),
        ],
    )
    hosting_department_id = SelectField(
        "Hosting Department",
        coerce=lambda x: int(x)
        if x is not None and str(x).strip() not in ("", "0", "None")
        else None,
        validators=[Optional()],
        validate_choice=False,
    )
    hosting_organization_id = SelectField(
        "Hosting Organization",
        coerce=lambda x: int(x)
        if x is not None and str(x).strip() not in ("", "0", "None")
        else None,
        validators=[Optional()],
        validate_choice=False,
    )
    expected_attendance = IntegerField(
        "Expected Attendance",
        validators=[
            DataRequired(message="Expected attendance is required."),
            NumberRange(min=0, message="Expected attendance must be non-negative."),
        ],
    )
    start_time = DateTimeLocalField(
        "Start Date & Time",
        format=["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"],
        validators=[DataRequired(message="Start time is required.")],
    )
    end_time = DateTimeLocalField(
        "End Date & Time",
        format=["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"],
        validators=[DataRequired(message="End time is required.")],
    )
    submit = SubmitField("Save Event")

    def validate_start_time(self, field):
        if field.data:
            from datetime import datetime, timedelta
            now = datetime.now() - timedelta(minutes=5)
            if field.data < now:
                raise ValidationError("Start time cannot be in the past.")

    def validate_end_time(self, field):
        if self.start_time.data and field.data:
            if field.data <= self.start_time.data:
                raise ValidationError("End time must be strictly after start time.")
