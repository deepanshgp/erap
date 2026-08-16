from flask_wtf import FlaskForm
from wtforms import (
    SelectField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    Length,
    Optional,
    ValidationError,
)


class ApprovalDecisionForm(FlaskForm):
    decision = SelectField(
        "Decision",
        choices=[("approved", "Approve"), ("rejected", "Reject")],
        validators=[DataRequired(message="Decision is required.")],
    )
    comments = TextAreaField(
        "Comments",
        validators=[
            Length(max=500, message="Comments must not exceed 500 characters."),
        ],
    )
    submit = SubmitField("Submit Decision")

    def validate_comments(self, field):
        if self.decision.data == "rejected" and (
            not field.data or not str(field.data).strip()
        ):
            raise ValidationError("Comments are required when rejecting a request.")
