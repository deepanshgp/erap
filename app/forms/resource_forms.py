from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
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


class ResourceForm(FlaskForm):
    name = StringField(
        "Resource Name",
        validators=[
            DataRequired(message="Resource name is required."),
            Length(max=150, message="Resource name must not exceed 150 characters."),
        ],
    )
    type = SelectField(
        "Resource Type",
        validators=[DataRequired(message="Resource type is required.")],
        validate_choice=False,
    )
    capacity = IntegerField(
        "Capacity",
        validators=[
            Optional(),
            NumberRange(min=0, message="Capacity must be non-negative."),
        ],
    )
    owning_department_id = SelectField(
        "Owning Department",
        coerce=lambda x: int(x)
        if x is not None and str(x).strip() not in ("", "0", "None")
        else None,
        validators=[Optional()],
        validate_choice=False,
    )
    is_active = BooleanField("Active", default=True)
    submit = SubmitField("Save Resource")

    def validate_capacity(self, field):
        if field.data is not None and field.data < 0:
            raise ValidationError("Capacity must be non-negative.")
