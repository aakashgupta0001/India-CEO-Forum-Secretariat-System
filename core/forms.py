from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q

from . import models as m
from .permissions import visible

WIDGETS = {
    "DateField": lambda: forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    "DateTimeField": lambda: forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
}


def custom_form_field(cf):
    if cf.kind == "number":
        return forms.DecimalField(label=cf.label, required=False)
    if cf.kind == "date":
        return forms.DateField(label=cf.label, required=False, widget=WIDGETS["DateField"]())
    if cf.kind == "yesno":
        return forms.ChoiceField(label=cf.label, required=False, choices=[("", "-"), ("Yes", "Yes"), ("No", "No")])
    if cf.kind == "choice":
        values = [v.strip() for v in cf.choices.split(";") if v.strip()]
        return forms.ChoiceField(label=cf.label, required=False, choices=[("", "-")] + [(v, v) for v in values])
    return forms.CharField(label=cf.label, required=False)


class RecordForm(forms.ModelForm):
    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if not isinstance(field, forms.ModelChoiceField):
                continue
            qs = field.queryset
            if qs.model is m.Lookup:
                allowed = qs.filter(active=True)
            elif qs.model is get_user_model():
                allowed = qs.filter(is_active=True)
            else:
                allowed = visible(qs, user)
            current = self.initial.get(name) if self.instance.pk else None
            if current:  # never silently drop an existing link the user cannot pick
                ids = [getattr(c, "pk", c) for c in (current if isinstance(current, list) else [current])]
                allowed = qs.filter(pk__in=list(allowed.values_list("pk", flat=True)) + ids)
            field.queryset = allowed
        self.custom = list(m.CustomField.objects.filter(entity=self._meta.model._meta.model_name, active=True))
        for cf in self.custom:
            key = f"custom_{cf.pk}"
            self.fields[key] = custom_form_field(cf)
            self.initial[key] = self.instance.extra.get(str(cf.pk), "")
        self.added_statuses = {}
        if "status" in self.fields and issubclass(self._meta.model, m.CustomStatus):
            current = self.instance.status_extra_id
            added = m.StatusValue.objects.filter(entity=self._meta.model._meta.model_name) \
                .filter(Q(active=True) | Q(pk=current))
            self.added_statuses = {f"x{s.pk}": s for s in added}
            builtin = dict(self._meta.model.STATUS)
            self.fields["status"].choices = list(self._meta.model.STATUS) + [
                (key, f"{s.label} (counts as {builtin.get(s.behaves_as, s.behaves_as).lower()})")
                for key, s in self.added_statuses.items()]
            if current:
                self.initial["status"] = f"x{current}"

    def clean(self):
        data = super().clean()
        if "status" in data and issubclass(self._meta.model, m.CustomStatus):
            added = self.added_statuses.get(data["status"])
            if added:
                data["status"] = added.behaves_as
            self.instance.status_extra = added
        # a dependency must not lead back to the item itself
        if self._meta.model is m.Deliverable and self.instance.pk:
            queue, seen = list(data.get("depends_on") or []), set()
            while queue:
                item = queue.pop()
                if item.pk == self.instance.pk:
                    self.add_error("depends_on", "These dependencies lead back to this item.")
                    break
                if item.pk not in seen:
                    seen.add(item.pk)
                    queue.extend(item.depends_on.all())
        return data

    def save(self, commit=True):
        for cf in self.custom:
            value = self.cleaned_data.get(f"custom_{cf.pk}")
            self.instance.extra[str(cf.pk)] = "" if value is None else str(value)
        return super().save(commit)


def _widget_callback(db_field, **kwargs):
    kind = db_field.get_internal_type()
    if kind in WIDGETS:
        kwargs["widget"] = WIDGETS[kind]()
    return db_field.formfield(**kwargs)


def form_for(model):
    return forms.modelform_factory(model, form=RecordForm, fields="__all__", formfield_callback=_widget_callback)


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            raise forms.ValidationError("Choose at least one file.")
        return [super(MultipleFileField, self).clean(f, initial) for f in data]


class BulkUploadForm(RecordForm):
    files = MultipleFileField()

    class Meta:
        model = m.Document
        fields = ["document_type", "confidentiality", "date", "meeting", "workstream", "members", "state", "city",
                  "sector", "tags", "photo_credit", "usage_consent", "ai_excluded"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def _post_clean(self):  # one Document per file is built in the view
        pass
