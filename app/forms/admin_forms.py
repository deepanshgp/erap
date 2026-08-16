from flask_wtf import FlaskForm
from wtforms import BooleanField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Length, Optional

from app.models import OrganizationType


class DepartmentForm(FlaskForm):
    name = StringField(
        "Department Name",
        validators=[
            DataRequired(message="Department name is required."),
            Length(max=150, message="Department name must not exceed 150 characters."),
        ],
    )
    code = StringField(
        "Department Code",
        validators=[
            DataRequired(message="Department code is required (e.g. CSE, MECH)."),
            Length(max=20, message="Department code must not exceed 20 characters."),
        ],
    )
    submit = SubmitField("Save Department")


class OrganizationForm(FlaskForm):
    name = StringField(
        "Organization Name",
        validators=[
            DataRequired(message="Organization name is required."),
            Length(max=150, message="Organization name must not exceed 150 characters."),
        ],
    )
    org_type = SelectField(
        "Organization Type",
        choices=[(t.value, t.value) for t in OrganizationType],
        validators=[DataRequired(message="Organization type is required.")],
    )
    parent_department_id = SelectField(
        "Parent Department",
        coerce=lambda x: int(x)
        if x is not None and str(x).strip() not in ("", "0", "None")
        else None,
        validators=[Optional()],
        validate_choice=False,
    )
    submit = SubmitField("Save Organization")


class ResourceTypeForm(FlaskForm):
    name = StringField(
        "Resource Type Name",
        validators=[
            DataRequired(message="Type name is required (e.g. Drone, VR Headset, Smart Board)."),
            Length(max=100, message="Type name must not exceed 100 characters."),
        ],
    )
    description = StringField(
        "Description",
        validators=[
            Optional(),
            Length(max=255, message="Description must not exceed 255 characters."),
        ],
    )
    is_capacity_exempt = BooleanField(
        "Exempt from headcount capacity checks (like portable devices/AV equipment)",
        default=False,
    )
    submit = SubmitField("Create Resource Type")


class UserCreateForm(FlaskForm):
    name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="User's full name is required."),
            Length(max=120, message="Name must not exceed 120 characters."),
        ],
    )
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Length(max=120, message="Email must not exceed 120 characters."),
        ],
    )
    password = StringField(
        "Initial Password",
        validators=[
            DataRequired(message="Initial password is required."),
            Length(min=6, max=128, message="Password must be at least 6 characters long."),
        ],
    )
    role = SelectField(
        "Role",
        choices=[("Organizer", "Organizer"), ("Admin", "Admin")],
        default="Organizer",
        validators=[DataRequired(message="Role is required.")],
    )
    department_id = SelectField(
        "Department Assignment",
        coerce=lambda x: int(x)
        if x is not None and str(x).strip() not in ("", "0", "None")
        else None,
        validators=[Optional()],
        validate_choice=False,
    )
    submit = SubmitField("Create User")


class UserEditForm(FlaskForm):
    name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="User's full name is required."),
            Length(max=120, message="Name must not exceed 120 characters."),
        ],
    )
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Length(max=120, message="Email must not exceed 120 characters."),
        ],
    )
    password = StringField(
        "Reset Password (leave blank to keep unchanged)",
        validators=[
            Optional(),
            Length(min=6, max=128, message="Password must be at least 6 characters long."),
        ],
    )
    role = SelectField(
        "Role",
        choices=[("Organizer", "Organizer"), ("Admin", "Admin")],
        validators=[DataRequired(message="Role is required.")],
    )
    department_id = SelectField(
        "Department Assignment",
        coerce=lambda x: int(x)
        if x is not None and str(x).strip() not in ("", "0", "None")
        else None,
        validators=[Optional()],
        validate_choice=False,
    )
    submit = SubmitField("Update User")

