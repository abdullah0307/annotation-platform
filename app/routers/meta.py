from fastapi import APIRouter, Depends

from ..deps import get_current_user
from ..models import User
from ..permissions import (
    ADMIN_PROJECT_PERMISSIONS,
    GLOBAL_PERMISSIONS,
    GLOBAL_ROLE_LABELS,
    PROFESSIONAL_TYPES,
    PROJECT_PERMISSIONS,
    PROJECT_ROLE_LABELS,
)

router = APIRouter(prefix="/api/meta", tags=["meta"])


@router.get("/roles")
def roles(_: User = Depends(get_current_user)):
    """The full access matrix, so the UI and admins can see exactly what each role allows."""
    return {
        "professional_types": PROFESSIONAL_TYPES,
        "global_roles": {
            role: {"label": GLOBAL_ROLE_LABELS[role], "permissions": sorted(perms)}
            for role, perms in GLOBAL_PERMISSIONS.items()
        },
        "project_roles": {
            role: {"label": PROJECT_ROLE_LABELS[role], "permissions": sorted(perms)}
            for role, perms in PROJECT_PERMISSIONS.items()
        },
        "admin_in_non_member_projects": sorted(ADMIN_PROJECT_PERMISSIONS),
    }
