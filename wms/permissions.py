from rest_framework.permissions import BasePermission

from .models import Role


class _RolePermission(BasePermission):
    allowed_roles: tuple = ()
    message = "Your role is not allowed to do this."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and user.role in self.allowed_roles)


class IsAdminRole(_RolePermission):
    allowed_roles = (Role.ADMIN,)


class IsAuditorOrAdmin(_RolePermission):
    allowed_roles = (Role.AUDITOR, Role.ADMIN)


class IsTechnicianOrAdmin(_RolePermission):
    allowed_roles = (Role.TECHNICIAN, Role.ADMIN)
