"""Configuration screens: users, list values, extra fields and the audit trail."""
from django import forms
from django.contrib import admin
from django.contrib.admin.models import LogEntry

from . import models as m
from .permissions import is_admin
from .registry import ENTITIES


@admin.register(m.Lookup)
class LookupAdmin(admin.ModelAdmin):
    list_display = ["name", "category", "order", "active"]
    list_filter = ["category", "active"]
    list_editable = ["order", "active"]
    search_fields = ["name"]


class StatusForm(forms.ModelForm):
    counts_as = forms.ChoiceField(label="Used for, and counts as")

    class Meta:
        model = m.StatusValue
        fields = ["label", "order", "active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        builtin = {"deliverable": m.Deliverable.STATUS, "actionitem": m.ActionItem.STATUS,
                   "commitment": m.Commitment.STATUS}
        self.fields["counts_as"].choices = [
            (title, [(f"{entity}:{key}", f"{title}: {text}") for key, text in builtin[entity]])
            for entity, title in m.StatusValue.ENTITIES.items()]
        if self.instance.pk:
            self.initial["counts_as"] = f"{self.instance.entity}:{self.instance.behaves_as}"
            self.fields["counts_as"].disabled = True  # records already using it would silently change meaning

    def clean(self):
        data = super().clean()
        if data.get("counts_as"):
            self.instance.entity, self.instance.behaves_as = data["counts_as"].split(":")
            same = m.StatusValue.objects.filter(entity=self.instance.entity, label__iexact=data.get("label", ""))
            if same.exclude(pk=self.instance.pk).exists():
                raise forms.ValidationError("That status already exists.")
        return data


@admin.register(m.StatusValue)
class StatusAdmin(admin.ModelAdmin):
    form = StatusForm
    fields = ["label", "counts_as", "order", "active"]
    list_display = ["label", "entity", "counts_as_text", "active"]

    @admin.display(description="counts as")
    def counts_as_text(self, obj):
        return obj.behaves_as.replace("_", " ")

    def has_delete_permission(self, request, obj=None):
        return False  # untick "active" instead


class CustomFieldForm(forms.ModelForm):
    entity = forms.ChoiceField(choices=[(k, e.title) for k, e in ENTITIES.items()])


@admin.register(m.CustomField)
class CustomFieldAdmin(admin.ModelAdmin):
    form = CustomFieldForm
    list_display = ["label", "entity", "kind", "active"]


class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(m.AuditLog)
class AuditAdmin(ReadOnly):
    list_display = ["at", "user", "action", "entity", "label"]
    list_filter = ["action", "entity", "user"]
    search_fields = ["label", "detail"]


@admin.register(LogEntry)
class ConfigLogAdmin(ReadOnly):
    list_display = ["action_time", "user", "content_type", "object_repr", "change_message"]


@admin.register(m.TwoFactor)
class TwoFactorAdmin(admin.ModelAdmin):
    """Delete an entry to reset a lost phone; the user enrols again at next sign-in."""
    list_display = ["user", "confirmed", "created_at"]
    fields = ["user", "confirmed", "created_at"]  # the secret is never shown
    readonly_fields = fields

    def has_module_permission(self, request):
        return is_admin(request.user)

    def has_view_permission(self, request, obj=None):
        return is_admin(request.user)

    def has_delete_permission(self, request, obj=None):
        return is_admin(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
