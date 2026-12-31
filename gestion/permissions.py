from functools import wraps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission


def role_required(*allowed_roles):
    """Server-side RBAC decorator for HTML/HTMX views (HTTP 403 if unauthorized)."""
    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            user = request.user
            if not user.is_active or user.role_code not in allowed_roles:
                raise PermissionDenied("Accès refusé pour votre profil utilisateur.")
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator


class RolePermission(BasePermission):
    """Server-side RBAC permission for DRF API views (HTTP 403 if unauthorized)."""
    allowed_roles = ()

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        roles = getattr(view, "allowed_roles", self.allowed_roles)
        if not roles:
            return True
        return user.role_code in roles


def make_role_permission(*roles):
    class _RolePerm(RolePermission):
        allowed_roles = roles
    return _RolePerm
