"""Roles from section 4 of the brief."""
from functools import wraps

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db.models import Q

ADMIN, TEAM, REVIEWER = "Secretariat administrator", "Secretariat team member", "Reviewer / approver"


def roles(user):
    if not hasattr(user, "_forum_roles"):
        user._forum_roles = set(user.groups.values_list("name", flat=True))
    return user._forum_roles


def is_admin(user):
    return user.is_superuser or ADMIN in roles(user)


def can_edit(user):
    return is_admin(user) or TEAM in roles(user)


def can_approve(user):
    return is_admin(user) or REVIEWER in roles(user)


def has_role(user):
    return can_edit(user) or can_approve(user)


def visible(qs, user):
    """Restricted documents: administrators, approvers and the uploader only."""
    if qs.model._meta.model_name != "document" or can_approve(user):
        return qs
    return qs.filter(~Q(confidentiality="restricted") | Q(created_by=user))


def require(test):
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not test(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def context(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    return {"single_user": settings.SINGLE_USER, "is_admin": is_admin(user), "can_edit": can_edit(user), "can_approve": can_approve(user)}
