from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ProfessionalType = Literal["doctor", "clinical_staff", "researcher", "student", "other"]
GlobalRole = Literal["admin", "user"]
ProjectRole = Literal["manager", "reviewer", "annotator", "viewer"]
Modality = Literal["2D", "2.5D", "3D", "mixed"]
ProjectStatus = Literal["active", "archived"]

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


# ---- Auth -------------------------------------------------------------------

class LoginIn(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(max_length=128)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)


class PasswordReset(BaseModel):
    new_password: str = Field(max_length=128)


class SelfUpdate(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=150)
    specialty: str | None = Field(None, max_length=120)
    department: str | None = Field(None, max_length=120)
    institution: str | None = Field(None, max_length=120)
    phone: str | None = Field(None, max_length=40)


# ---- Users ------------------------------------------------------------------

class ProfileFields(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    professional_type: ProfessionalType = "other"
    specialty: str | None = Field(None, max_length=120)
    licence_number: str | None = Field(None, max_length=80)
    department: str | None = Field(None, max_length=120)
    institution: str | None = Field(None, max_length=120)
    phone: str | None = Field(None, max_length=40)


class UserCreate(ProfileFields):
    email: str = Field(pattern=EMAIL_PATTERN, max_length=255)
    password: str = Field(max_length=128)
    global_role: GlobalRole = "user"
    credentials_verified: bool = False


class UserUpdate(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=150)
    professional_type: ProfessionalType | None = None
    specialty: str | None = Field(None, max_length=120)
    licence_number: str | None = Field(None, max_length=80)
    department: str | None = Field(None, max_length=120)
    institution: str | None = Field(None, max_length=120)
    phone: str | None = Field(None, max_length=40)
    global_role: GlobalRole | None = None
    credentials_verified: bool | None = None
    is_active: bool | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    global_role: str
    professional_type: str
    specialty: str | None
    licence_number: str | None
    department: str | None
    institution: str | None
    phone: str | None
    credentials_verified: bool
    is_active: bool
    must_change_password: bool
    created_at: datetime
    last_login_at: datetime | None


class UserList(BaseModel):
    items: list[UserOut]
    total: int


class DirectoryUser(BaseModel):
    """Minimal view for choosing people to add to a project. No email, no licence number."""

    id: int
    full_name: str
    professional_type: str
    specialty: str | None
    credentials_verified: bool


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class MeOut(BaseModel):
    user: UserOut
    global_permissions: list[str]


# ---- Projects ---------------------------------------------------------------

class ProjectCreate(BaseModel):
    name: str = Field(min_length=3, max_length=150)
    description: str | None = Field(None, max_length=2000)
    modality: Modality = "2D"
    ethics_reference: str | None = Field(None, max_length=120)
    manager_id: int | None = None


class ProjectUpdate(BaseModel):
    name: str | None = Field(None, min_length=3, max_length=150)
    description: str | None = Field(None, max_length=2000)
    modality: Modality | None = None
    ethics_reference: str | None = Field(None, max_length=120)
    status: ProjectStatus | None = None


class ProjectOut(BaseModel):
    id: int
    name: str
    description: str | None
    modality: str
    ethics_reference: str | None
    status: str
    created_at: datetime
    my_role: str | None
    my_permissions: list[str]


class MemberOut(BaseModel):
    user_id: int
    email: str
    full_name: str
    professional_type: str
    credentials_verified: bool
    is_active: bool
    role: str
    added_at: datetime


class MemberSet(BaseModel):
    role: ProjectRole


class ClassCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    colour: str = Field("#2563eb", pattern=r"^#[0-9a-fA-F]{6}$")


class ClassOut(BaseModel):
    id: int
    name: str
    colour: str


class ItemOut(BaseModel):
    id: int
    filename: str
    kind: str
    content_type: str
    size_bytes: int
    sha256: str
    uploaded_at: datetime
    uploaded_by: str | None


class UploadResult(BaseModel):
    uploaded: list[ItemOut]
    skipped: list[dict[str, Any]]


# ---- Audit ------------------------------------------------------------------

class AuditOut(BaseModel):
    id: int
    created_at: datetime
    actor_email: str | None
    action: str
    entity_type: str
    entity_id: str | None
    details: dict[str, Any]
