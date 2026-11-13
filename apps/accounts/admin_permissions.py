from .models import CustomUser


class RoleBasedAdminMixin:

    allowed_roles = ()
    delete_roles = ()

    def has_role_access(self, request):
        user = request.user

        if not user.is_authenticated or not user.is_active:
            return False

        if user.is_superuser:
            return True

        if user.role == CustomUser.Role.ADMIN:
            return True

        return user.role in self.allowed_roles

    def has_delete_access(self, request):
        user = request.user

        if not user.is_authenticated or not user.is_active:
            return False

        if user.is_superuser:
            return True

        if user.role == CustomUser.Role.ADMIN:
            return True

        return user.role in self.delete_roles

    def has_module_permission(self, request):
        return self.has_role_access(request)

    def has_view_permission(self, request, obj=None):
        return self.has_role_access(request)

    def has_add_permission(self, request, obj=None):
        return self.has_role_access(request)

    def has_change_permission(self, request, obj=None):
        return self.has_role_access(request)

    def has_delete_permission(self, request, obj=None):
        return self.has_delete_access(request)