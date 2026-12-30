"""Single source of truth for who can do what.

Three layers:
  1. System role (User.global_role): admin or user. Controls account and
     project administration across the whole system.
  2. Clinical profile (User.professional_type + credentials_verified): drives
     which project roles a person may hold (e.g. only verified doctors review).
  3. Project role (ProjectMember.role): what a person can do inside one project.

Admins manage every project but do not label or approve clinical data unless
they are also a member with an annotator/reviewer role. That separation is
deliberate: the people who run the system are not the people signing off data.
"""

GLOBAL_ADMIN = "admin"
GLOBAL_USER = "user"
GLOBAL_ROLES = (GLOBAL_ADMIN, GLOBAL_USER)
GLOBAL_ROLE_LABELS = {GLOBAL_ADMIN: "System administrator", GLOBAL_USER: "Standard user"}

PROFESSIONAL_TYPES = {
    "doctor": "Doctor (physician / clinician)",
    "clinical_staff": "Clinical staff (nurse, radiographer, technician)",
    "researcher": "Researcher / data scientist",
    "student": "Student / trainee",
    "other": "Other",
}

MANAGER = "manager"
REVIEWER = "reviewer"
ANNOTATOR = "annotator"
VIEWER = "viewer"
PROJECT_ROLES = (MANAGER, REVIEWER, ANNOTATOR, VIEWER)
PROJECT_ROLE_LABELS = {
    MANAGER: "Project manager",
    REVIEWER: "Clinical reviewer",
    ANNOTATOR: "Annotator",
    VIEWER: "Viewer",
}

# Permission names
USERS_MANAGE = "users.manage"
AUDIT_VIEW = "audit.view"
PROJECTS_CREATE = "projects.create"
PROJECTS_VIEW_ALL = "projects.view_all"
PROJECT_MANAGE = "project.manage"
DATA_UPLOAD = "data.upload"
DATA_VIEW = "data.view"
DATA_ANNOTATE = "data.annotate"
DATA_REVIEW = "data.review"
DATA_EXPORT = "data.export"

GLOBAL_PERMISSIONS = {
    GLOBAL_ADMIN: {USERS_MANAGE, AUDIT_VIEW, PROJECTS_CREATE, PROJECTS_VIEW_ALL},
    GLOBAL_USER: set(),
}

PROJECT_PERMISSIONS = {
    MANAGER: {PROJECT_MANAGE, DATA_UPLOAD, DATA_VIEW, DATA_EXPORT},
    REVIEWER: {DATA_VIEW, DATA_ANNOTATE, DATA_REVIEW},
    ANNOTATOR: {DATA_VIEW, DATA_ANNOTATE},
    VIEWER: {DATA_VIEW},
}

# What a system admin can do in a project they are not a member of.
ADMIN_PROJECT_PERMISSIONS = {PROJECT_MANAGE, DATA_UPLOAD, DATA_VIEW, DATA_EXPORT}


def global_permissions(user) -> set[str]:
    return set(GLOBAL_PERMISSIONS.get(user.global_role, set()))


def project_permissions(user, membership_role: str | None) -> set[str]:
    perms = set(PROJECT_PERMISSIONS.get(membership_role, set()))
    if user.global_role == GLOBAL_ADMIN:
        perms |= ADMIN_PROJECT_PERMISSIONS
    return perms


def can_review_clinically(user) -> bool:
    """Clinical sign-off needs a doctor whose licence an admin has verified."""
    return user.professional_type == "doctor" and user.credentials_verified


def membership_problem(user, role: str) -> str | None:
    """Return a human-readable reason why this user cannot hold this project role, or None."""
    if not user.is_active:
        return "This user account is inactive"
    if role == REVIEWER and not can_review_clinically(user):
        return (
            "Only doctors with verified credentials can be clinical reviewers. "
            "Check the profile type and verify the licence in user management first."
        )
    return None
