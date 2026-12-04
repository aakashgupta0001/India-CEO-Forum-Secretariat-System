"""News about followed organisations' air pollution work, from Google News search feeds.

Only the organisation names and search words are sent to Google. Headlines, links and sources come back; articles are
not downloaded. Everything received is treated as untrusted text.
"""
import logging
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import timedelta
from email.utils import parsedate_to_datetime

from django.contrib import messages
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import models as m
from .permissions import can_edit, has_role, require

log = logging.getLogger(__name__)
FEED = "https://news.google.com/rss/search"
STALE = timedelta(hours=3)
MAX_DAYS = 30
LIMIT = 3 * 1024 * 1024
_running = threading.Lock()
# A headline must match this (or a search word of the organisation) to count as air pollution news.
ON_TOPIC = re.compile(
    r"\b(pollut|emission|air\b|clean|dust|smog|pm ?2|pm ?10|aqi\b|carbon|decarboni|net.zero|climate|green|hydrogen|"
    r"renewable|solar|wind\b|electric|evs?\b|ash\b|stubble|burning|environment|esg\b|sustainab|fuel|flue|scrubber|"
    r"filter|waste|kiln|coal|biomass|cng\b|lng\b|methane|ncap\b|caqm\b|cpcb\b|monitor)", re.I)
# Words too common in this news to tell two stories apart.
COMMON = {"air", "pollution", "emissions", "emission", "clean", "quality", "the", "and", "for", "with", "from", "its",
          "new", "india", "indian", "says", "will", "has", "have", "over", "into", "after", "about"}


def on_topic(title, watch):
    own = [w for w in re.findall(r"[a-z0-9.]+", watch.topics.lower()) if len(w) > 2 and w not in ("and", "not")]
    return bool(ON_TOPIC.search(title)) or any(re.search(rf"\b{re.escape(w)}\b", title.lower()) for w in own)


def words(title, watch):
    names = set(re.findall(r"[a-z0-9]+", " ".join(watch.names()).lower()))
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if len(w) > 2 and w not in COMMON | names}


def same_story(title, watch, published):
    """An earlier item from the last ten days that reports the same story, judged by shared words."""
    mine = words(title, watch)
    since = (published or timezone.now()) - timedelta(days=10)
    for item in m.NewsItem.objects.filter(watch=watch, published__gte=since).order_by("published", "pk")[:200]:
        theirs = words(item.title, watch)
        if mine and theirs and len(mine & theirs) / min(len(mine), len(theirs)) >= 0.6:
            return item
    return None


class Unreachable(Exception):
    pass


def lookback_days(watch):
    """From the last check (plus a day of overlap) to now, so time the computer was off is caught up. At most 30."""
    if watch.last_checked is None:
        return MAX_DAYS
    return max(2, min(MAX_DAYS, (timezone.now() - watch.last_checked).days + 2))


def feed_url(watch):
    names = " OR ".join(f'"{n.replace(chr(34), "")}"' for n in watch.names())
    window = f"{lookback_days(watch)}d"
    q = f"({names}) ({watch.topics}) when:{window}"
    return FEED + "?" + urllib.parse.urlencode({"q": q, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})


def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (news reader)"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = response.read(LIMIT + 1)
    except OSError as error:
        raise Unreachable(f"Google News could not be reached ({error.__class__.__name__}).")
    if len(data) > LIMIT:
        raise Unreachable("The news feed was too large.")
    return data


def parse(data):
    """[(title, link, source, published)] from an RSS feed."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise Unreachable("The news feed could not be read.")
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        source = (item.findtext("source") or "").strip()
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3].strip()
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError):
            published = None
        if title and link.startswith(("https://", "http://")):
            items.append((title[:500], link[:1000], source[:200], published))
    return items


def check(watch):
    """Fetch and store new items for one organisation. Returns how many were new."""
    added = 0
    try:
        found = parse(download(feed_url(watch)))
    except Unreachable as problem:
        watch.extra = {**watch.extra, "news_error": str(problem)}
        watch.last_checked = timezone.now()
        watch.save(update_fields=["extra", "last_checked"])
        raise
    names = [n.lower() for n in watch.names()]
    for title, link, source, published in found[:100]:
        if not any(n in title.lower() for n in names) or not on_topic(title, watch):
            continue  # the organisation and the subject must both be in the headline
        if m.NewsItem.objects.filter(Q(link=link) | Q(watch=watch, title__iexact=title)).exists():
            continue
        earlier = same_story(title, watch, published)
        if earlier:  # counted, not shown again
            earlier.extra = {**earlier.extra, "also": earlier.extra.get("also", 0) + 1}
            earlier.save(update_fields=["extra"])
            continue
        try:
            with transaction.atomic():
                m.NewsItem.objects.create(watch=watch, title=title, link=link, source=source, published=published)
            added += 1
        except IntegrityError:
            pass
    watch.extra = {k: v for k, v in watch.extra.items() if k != "news_error"}
    watch.last_checked = timezone.now()
    watch.save(update_fields=["extra", "last_checked"])
    return added


def due():
    return m.NewsWatch.objects.filter(active=True).filter(
        Q(last_checked__isnull=True) | Q(last_checked__lt=timezone.now() - STALE))


def check_all(watches):
    added, failed = 0, []
    for number, watch in enumerate(watches):
        if number:
            time.sleep(1)  # be polite to the news service
        try:
            added += check(watch)
        except Unreachable as problem:
            failed.append(f"{watch}: {problem}")
    return added, failed


def _background():
    try:
        close_old_connections()
        added, failed = check_all(list(due()[:50]))
        if failed:
            log.warning("News check: %s", "; ".join(failed))
    except Exception:  # never let a background check break anything
        log.exception("News check failed")
    finally:
        connection.close()
        _running.release()


def refresh_in_background():
    """Start a check if one is due and none is running. Returns at once."""
    if not due().exists() or not _running.acquire(blocking=False):
        return
    threading.Thread(target=_background, name="news-check", daemon=True).start()


def unread():
    return m.NewsItem.objects.filter(seen=False, watch__active=True).select_related("watch")


# ---- screens ----------------------------------------------------------------------

@require(can_edit)
@require_POST
def check_now(request):
    watches = list(m.NewsWatch.objects.filter(active=True)[:30])
    if not watches:
        messages.info(request, "Follow an organisation first.")
        return redirect("new", "newswatch")
    added, failed = check_all(watches)
    messages.success(request, f"Checked {len(watches)} organisation(s): {added} new news item(s).")
    for problem in failed[:5]:
        messages.error(request, problem)
    return redirect("list", "newsitem")


@require(has_role)
@require_POST
def mark_read(request):
    ids = [int(x) for x in request.POST.getlist("id") if x.isdigit()]
    items = m.NewsItem.objects.filter(pk__in=ids) if ids else unread()
    items.update(seen=True)
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        target = "/"
    return redirect(target)


@require(has_role)
def fresh(request):
    return JsonResponse({"unread": unread().count()})
