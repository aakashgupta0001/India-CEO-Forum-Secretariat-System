"""Generic list / detail / form / export screens for every record type."""
from pathlib import Path

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import router, transaction
from django.db.models import Q
from django.db.models.deletion import Collector, ProtectedError, RestrictedError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from . import models as m
from .display import custom_fields, label, model_fields, value
from .forms import form_for
from .history import describe, snapshot
from .phase2 import member_summary
from .reports import generate
from .permissions import can_edit, has_role, is_admin, require, visible
from .registry import ADMIN_ONLY, ENTITIES
from .services import audit, extract_text, table_response


def entity_or_404(key):
    if key not in ENTITIES:
        raise Http404
    return ENTITIES[key]


def get_visible(model, user, pk):
    return get_object_or_404(visible(model.objects.all(), user), pk=pk)


def search_filter(qs, entity, term):
    for word in term.split():
        clause = Q()
        for name in entity.search:
            clause |= Q(**{f"{name}__icontains": word})
        qs = qs.filter(pk__in=entity.model.objects.filter(clause).values("pk"))
    return qs


def filtered(request, entity):
    qs = visible(entity.model.objects.all(), request.user)
    if entity.key == "document" and not request.GET.get("archived"):
        qs = qs.filter(archived=False)
    term = request.GET.get("q", "").strip()
    if term and entity.search:
        qs = search_filter(qs, entity, term)
    filters = []
    for name in entity.filters:
        field = entity.model._meta.get_field(name)
        selected = request.GET.get(name, "")
        if field.choices:
            options = [(str(k), v) for k, v in field.choices]
        elif field.get_internal_type() == "BooleanField":
            options = [("1", "Yes"), ("0", "No")]
            if selected in ("1", "0"):
                qs = qs.filter(**{name: selected == "1"})
            filters.append({"name": name, "label": label(entity.model, name), "options": options,
                            "selected": selected})
            continue
        else:
            used = entity.model.objects.filter(**{f"{name}__isnull": False}).values(name)
            options = [(str(o.pk), str(o)) for o in visible(field.related_model.objects.all(), request.user)
                       .filter(pk__in=used)]
        if selected and selected in dict(options):
            qs = qs.filter(**{name: selected})
        filters.append({"name": name, "label": label(entity.model, name), "options": options, "selected": selected})
    return qs, term, filters


def table(objects, columns, user):
    return [{"obj": o, "cells": [value(o, c, user) for c in columns], "rag": getattr(o, "rag", None)}
            for o in objects]


@require(has_role)
def record_list(request, key):
    entity = entity_or_404(key)
    qs, term, filters = filtered(request, entity)
    page = Paginator(qs, 50).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "core/list.html", {
        "entity": entity, "term": term, "filters": filters, "page": page, "query": query.urlencode(),
        "headers": [label(entity.model, c) for c in entity.columns],
        "rows": table(page.object_list, entity.columns, request.user),
    })


@require(has_role)
def record_export(request, key):
    entity = entity_or_404(key)
    qs = filtered(request, entity)[0]
    parent_key, parent_pk = request.GET.get("parent", ""), request.GET.get("id", "")
    if parent_key:  # the table shown inside one record's page
        parent = entity_or_404(parent_key)
        fk = dict(parent.related).get(key)
        if not fk or not parent_pk.isdigit():
            raise Http404
        qs = qs.filter(**{fk: get_visible(parent.model, request.user, parent_pk)})
    fields = [f.name for f in model_fields(entity.model)]
    extras = custom_fields(entity.model)
    header = ["ID"] + [label(entity.model, f) for f in fields] + [c.label for c in extras]
    rows = [[o.pk] + [value(o, f, request.user) for f in fields] + [o.extra.get(str(c.pk), "") for c in extras]
            for o in qs]
    fmt = request.GET.get("format", "xlsx")
    audit(request.user, "export", entity=key, detail=f"{len(rows)} rows as {fmt}")
    return table_response(key, header, rows, fmt)


@require(has_role)
def record_detail(request, key, pk):
    entity = entity_or_404(key)
    obj = get_visible(entity.model, request.user, pk)
    fields = []
    for f in model_fields(entity.model):
        text = value(obj, f.name, request.user)
        link = None
        if f.many_to_one and f.related_model._meta.model_name in ENTITIES and getattr(obj, f.name):
            if text != "(restricted document)":
                link = getattr(obj, f.name).get_absolute_url()
        if f.name != "file":
            fields.append({"label": label(entity.model, f.name), "value": text, "link": link,
                           "long": f.get_internal_type() == "TextField"})
    for cf in custom_fields(entity.model):
        fields.append({"label": cf.label, "value": obj.extra.get(str(cf.pk), "")})

    sections = []
    for child_key, fk in entity.related:
        child = ENTITIES[child_key]
        columns = [c for c in child.columns if c != fk]
        qs = visible(child.model.objects.filter(**{fk: obj}), request.user)
        sections.append({"entity": child, "fk": fk, "count": qs.count(),
                         "headers": [label(child.model, c) for c in columns],
                         "rows": table(qs[:100], columns, request.user)})

    history = m.AuditLog.objects.filter(entity=key, object_id=str(obj.pk)).select_related("user")[:50]
    context = {"entity": entity, "obj": obj, "fields": fields, "sections": sections, "history": history,
               "rag": getattr(obj, "rag", None)}
    if key == "member":
        context["participation"] = m.Attendance.objects.filter(contact__member=obj).filter(
            Q(invited=True) | Q(attended=True)).select_related("meeting").order_by("-meeting__start")
    if key == "meeting":
        context["attendance"] = obj.attendance.select_related("contact__member")
        context["circulations"] = obj.circulations.all()
    if key == "document":
        context["versions"] = visible(obj.versions(), request.user)
    if key == "member":
        context["summary"] = member_summary(obj)
    if key == "deliverable":
        context["knock_on"] = obj.knock_on
    context["approvable"] = isinstance(obj, m.Approvable) and obj.needs_approval
    return render(request, "core/detail.html", context)


def stamp(obj, user):
    if not obj.pk:
        obj.created_by = user


def after_save(obj, form):
    """Rules that link records so information is entered once."""
    if isinstance(obj, m.ActionItem) and not obj.member_id and obj.owner_contact_id:
        obj.member = obj.owner_contact.member
        obj.save(update_fields=["member"])
    if isinstance(obj, m.Report) and not obj.content:
        obj.content = generate(obj)
        obj.save(update_fields=["content"])
    if isinstance(obj, m.Document) and "file" in form.changed_data and obj.file:
        obj.text = extract_text(obj.file.path)
        obj.save(update_fields=["text"])


@require(can_edit)
def record_form(request, key, pk=None):
    entity = entity_or_404(key)
    if key in ADMIN_ONLY and not is_admin(request.user):
        raise PermissionDenied
    obj = get_visible(entity.model, request.user, pk) if pk else entity.model()
    initial = {}
    if not pk:
        for name, raw in request.GET.items():  # prefill links, e.g. ?meeting=3
            try:
                field = entity.model._meta.get_field(name)
            except Exception:
                continue
            if field.is_relation:
                initial[name] = [raw] if field.many_to_many else raw
    before = snapshot(obj) if pk else {}
    form = form_for(entity.model)(request.POST or None, request.FILES or None, instance=obj,
                                  initial=initial, user=request.user)
    if key == "document" and pk:
        del form.fields["file"]  # replacing a file is done with "Upload new version"
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            new = obj.pk is None
            stamp(form.instance, request.user)
            if isinstance(form.instance, m.Approvable) and form.changed_data and (
                    not form.instance.approval_fields or set(form.changed_data) & set(form.instance.approval_fields)):
                form.instance.approval, form.instance.approved_by = "draft", None  # edits need fresh approval
            saved = form.save()
            after_save(saved, form)
            detail = "" if new else describe(before, snapshot(entity.model.objects.get(pk=saved.pk)))
            audit(request.user, "create" if new else "edit", saved, detail=detail)
        messages.success(request, "Saved.")
        return redirect(saved)
    title = f"{'Edit' if pk else 'New'} {entity.model._meta.verbose_name}"
    return render(request, "core/form.html", {"form": form, "title": title})


@require(is_admin)
def record_delete(request, key, pk):
    entity = entity_or_404(key)
    obj = get_object_or_404(entity.model, pk=pk)
    collector = Collector(using=router.db_for_write(entity.model))
    blocked, also = False, {}
    try:
        collector.collect([obj])
        for model, items in collector.data.items():
            extra = len(items) - (1 if model is entity.model else 0)
            if extra and not model._meta.auto_created:
                also[str(model._meta.verbose_name_plural)] = extra
    except (ProtectedError, RestrictedError):
        blocked = True
    if request.method == "POST" and not blocked:
        stored = [d.file for d in collector.data.get(m.Document, [])]
        stored += [d.file for qs in collector.fast_deletes if qs.model is m.Document for d in qs]
        with transaction.atomic():
            audit(request.user, "delete", obj)
            obj.delete()
        for handle in stored:
            handle.delete(save=False)
        messages.success(request, "Deleted.")
        return redirect("list", key)
    return render(request, "core/delete.html", {"obj": obj, "also": also, "blocked": blocked})


@require(has_role)
def search(request):
    term = request.GET.get("q", "").strip()
    results = []
    if term:
        for entity in ENTITIES.values():
            if not entity.search or entity.key in ADMIN_ONLY:
                continue
            qs = search_filter(visible(entity.model.objects.all(), request.user), entity, term)
            count = qs.count()
            if count:
                results.append({"entity": entity, "count": count, "items": qs[:15]})
    if results and request.GET.get("format") == "xlsx":
        rows = [[r["entity"].title, item.pk, str(item)] for r in results
                for item in search_filter(visible(r["entity"].model.objects.all(), request.user), r["entity"], term)]
        audit(request.user, "export", entity="search", detail=term)
        return table_response("search", ["Type", "ID", "Record"], rows, "xlsx")
    return render(request, "core/search.html", {"term": term, "results": results})


@require(is_admin)
def erase_contact(request, pk):
    """DPDP Act erasure: remove personal data but keep anonymous participation counts."""
    contact = get_object_or_404(m.Contact, pk=pk)
    if request.method != "POST":
        return render(request, "core/confirm.html", {
            "title": f"Erase personal data of {contact.name}?",
            "text": "Name, role, email, phone, consent details and extra fields are permanently removed. "
                    "This cannot be undone. Names typed into minutes, documents or backups are not changed.",
            "back": contact.get_absolute_url()})
    with transaction.atomic():
        personal = [x for x in (str(contact), contact.name, contact.email, contact.phone) if x]
        contact.name, contact.role, contact.email, contact.phone = f"Erased contact {contact.pk}", "", "", ""
        contact.consent, contact.consent_date, contact.consent_purpose = "withdrawn", None, ""
        contact.extra, contact.is_nodal_officer = {}, False
        contact.save()
        for log in m.AuditLog.objects.all().iterator():
            own = log.entity == "contact" and log.object_id == str(pk)
            label_text, detail = (f"Erased contact {pk}", "") if own else (log.label, log.detail)
            for item in personal:
                label_text = label_text.replace(item, "[erased]")
                detail = detail.replace(item, "[erased]")
            if (label_text, detail) != (log.label, log.detail):
                log.label, log.detail = label_text, detail
                log.save(update_fields=["label", "detail"])
        audit(request.user, "erase", contact)
    messages.success(request, "Personal data erased.")
    return redirect(contact)
