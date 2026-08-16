from flask_wtf import FlaskForm
from wtforms import (
    DateTimeLocalField,
    FieldList,
    Form,
    FormField,
    SelectField,
    SubmitField,
)
from wtforms.validators import (
    DataRequired,
    Optional,
    ValidationError,
)


class ResourceRequestItemForm(Form):
    resource_id = SelectField(
        "Resource",
        coerce=lambda x: int(x)
        if x is not None and str(x).strip() not in ("", "0", "None")
        else None,
        validators=[DataRequired(message="Resource is required.")],
        validate_choice=False,
    )


class ResourceRequestForm(FlaskForm):
    requested_start = DateTimeLocalField(
        "Requested Start Time",
        format=["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"],
        validators=[DataRequired(message="Requested start time is required.")],
    )
    requested_end = DateTimeLocalField(
        "Requested End Time",
        format=["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"],
        validators=[DataRequired(message="Requested end time is required.")],
    )
    on_behalf_of_organization_id = SelectField(
        "On Behalf Of Organization",
        coerce=lambda x: int(x)
        if x is not None and str(x).strip() not in ("", "0", "None")
        else None,
        validators=[Optional()],
        validate_choice=False,
    )
    items = FieldList(
        FormField(ResourceRequestItemForm),
        min_entries=1,
    )
    submit = SubmitField("Submit Request")

    def validate_requested_start(self, field):
        if field.data:
            from datetime import datetime, timedelta
            now = datetime.now() - timedelta(minutes=5)
            if field.data < now:
                raise ValidationError("Start time cannot be in the past.")

    def validate_requested_end(self, field):
        if self.requested_start.data and field.data:
            if field.data <= self.requested_start.data:
                raise ValidationError(
                    "Requested end time must be strictly after requested start time."
                )
