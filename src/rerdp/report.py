"""Anonymous log and error upload to the ReRDP developer.

The endpoint is a Cloudflare Worker that stores each scrubbed upload and serves
recent reports to the owner behind an admin token. It is not a chat webhook.
"""
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid

from . import log_alias, webhook

# Cloudflare Worker endpoint. Empty means anonymous reporting is disabled.
ENDPOINT = "https://rerdp-logs.krawiecmiki.workers.dev/report"
INGEST_TOKEN = "0008925fe05ebf87ea0154e74e05f1952225de9a3bcf2969"

FIELDS = {"subject": "ReRDP anonymous diagnostics", "logs": "logs.tar.gz"}
INSTALL_RE = re.compile(r"[A-Za-z0-9_-]{8,64}")
CONTACT_SAFE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".txt", ".log", ".json"}
CONTACT_MAX_FILES = 3
CONTACT_MAX_FILE = 2 * 1024 * 1024
CONTACT_MAX_TOTAL = 6 * 1024 * 1024


def install_id():
    """Stable random id for counting unique and active users, never a personal id."""
    from . import settings
    state = settings.load()
    value = state.get("install_id")
    if not isinstance(value, str) or not INSTALL_RE.fullmatch(value):
        value = uuid.uuid4().hex
        state["install_id"] = value
        try:
            settings.save(state)
        except OSError:
            pass
    return value


def validate(value):
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme != "https" or not parsed.netloc or parsed.hostname in ("localhost", "127.0.0.1"):
        raise ValueError("the anonymous report endpoint must be an https address")
    return value


def configured():
    return bool(ENDPOINT)


def contact_attachment(name, data):
    """Validate one contact form attachment; returns (safe_name, bytes)."""
    base = os.path.basename(str(name or ""))
    ext = os.path.splitext(base)[1].lower()
    if not base or ext not in CONTACT_SAFE_EXT:
        raise ValueError("unsupported file type: " + (base or "unnamed"))
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError("empty file: " + base)
    if len(data) > CONTACT_MAX_FILE:
        raise ValueError("file is larger than 2 MB: " + base)
    safe = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .")[:80] or ("file" + ext)
    return safe, bytes(data)


def _field(edge, name, value):
    return (edge + b'\r\nContent-Disposition: form-data; name="' + name.encode() + b'"\r\n\r\n'
            + str(value).encode() + b"\r\n")


def _form(url, summary, attachment, kind="periodic", detail="", token="", install="",
          alias="", fingerprint="", aliases="", session="", extra_fields=None, files=None):
    boundary = "rerdp" + uuid.uuid4().hex
    edge = b"--" + boundary.encode()
    fields = [("subject", FIELDS["subject"]), ("message", summary), ("kind", kind),
              ("detail", detail), ("install", install), ("alias", alias),
              ("fingerprint", fingerprint), ("aliases", aliases), ("session", session)]
    for name, value in (extra_fields or {}).items():
        fields.append((name, value))
    parts = [_field(edge, name, value) for name, value in fields if value is not None]
    if attachment:
        filename, blob = attachment
        parts.append(edge + b'\r\nContent-Disposition: form-data; name="logs"; filename="'
                     + filename.encode() + b'"\r\nContent-Type: application/gzip\r\n\r\n' + blob + b"\r\n")
    for name, blob in files or ():
        filename = os.path.basename(str(name)).replace('"', "_")
        parts.append(edge + b'\r\nContent-Disposition: form-data; name="files"; filename="'
                     + filename.encode() + b'"\r\nContent-Type: application/octet-stream\r\n\r\n'
                     + blob + b"\r\n")
    parts.append(edge + b"--\r\n")
    headers = {"Content-Type": "multipart/form-data; boundary=" + boundary,
               "User-Agent": "ReRDP-Report/1"}
    if token:
        headers["X-ReRDP-Token"] = token
    request = urllib.request.Request(
        url, data=b"".join(parts), method="POST", headers=headers)
    with urllib.request.build_opener(webhook.NoRedirect()).open(request, timeout=20) as response:
        result = webhook.Delivery("ok" if 200 <= response.status < 300 else "failed")
        try:
            body = response.read(64 * 1024)
            if isinstance(body, bytes) and body:
                data = json.loads(body.decode("utf-8", "replace"))
                if isinstance(data, dict) and log_alias.valid(data.get("alias", "")):
                    log_alias.remember(data["alias"])
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        return result


def send(user, kind="periodic", detail=""):
    """Upload one session's scrubbed logs/error. Returns delivery result or None."""
    if not ENDPOINT:
        return None
    attachment = webhook.logs_attachment(user)
    detail = webhook.scrub(webhook.safe_detail(detail), user) if detail else ""
    if not attachment and not detail:
        return None
    from . import __display_version__
    label = log_alias.session_label(user)
    summary = json.dumps({"re_rdp": __display_version__, "kind": kind,
                          "session": label if attachment else ""})
    try:
        validate(ENDPOINT)
        return _form(ENDPOINT, summary, attachment, kind=kind, detail=detail,
                     token=INGEST_TOKEN, install=install_id(), alias=log_alias.current(),
                     fingerprint=log_alias.fingerprint(),
                     aliases="\n".join(log_alias.candidates()), session=label)
    except (OSError, ValueError, urllib.error.URLError):
        return webhook.Delivery("retry", 60)


def send_contact(kind, subject, detail, discord="", anonymous=False, include_alias=True,
                 include_logs=False, user="", files=None):
    """Send a contact message to the Worker under the contact category."""
    if not ENDPOINT:
        return None
    subject = str(subject or "").strip()[:200]
    detail = str(detail or "").strip()
    if not detail and not files:
        raise ValueError("details are required")
    contact_type = {"bug": "Bug report", "idea": "Update idea", "other": "Other"}.get(kind, kind)
    if contact_type not in ("Bug report", "Update idea", "Other"):
        raise ValueError("invalid contact type")
    if not subject:
        subject = (detail.splitlines()[0].strip()[:80] if detail else contact_type) or contact_type
    discord = "" if anonymous else str(discord or "").strip()[:80]
    if not anonymous and not discord:
        raise ValueError("Discord username is required unless anonymous is checked")
    attachments = []
    total = 0
    for name, data in files or ():
        safe, blob = contact_attachment(name, data)
        total += len(blob)
        if total > CONTACT_MAX_TOTAL:
            raise ValueError("attachments are larger than 6 MB in total")
        attachments.append((safe, blob))
    if len(attachments) > CONTACT_MAX_FILES:
        raise ValueError("attach at most 3 files")
    logs = webhook.logs_attachment(user) if include_logs and user else None
    from . import __display_version__
    summary = json.dumps({"re_rdp": __display_version__, "kind": "contact",
                          "contact_type": contact_type, "files": len(attachments)})
    extra = {"contact_type": contact_type, "discord": discord,
             "anonymous": "1" if anonymous else "0",
             "include_alias": "1" if include_alias else "0"}
    detail = webhook.scrub(webhook.safe_detail(detail))[:12000]
    try:
        validate(ENDPOINT)
        return _form(ENDPOINT, summary, logs, kind="contact", detail=detail,
                     token=INGEST_TOKEN, install=install_id(),
                     alias=log_alias.current() if include_alias else "",
                     fingerprint=log_alias.fingerprint() if include_alias else "",
                     aliases="\n".join(log_alias.candidates()) if include_alias else "",
                     session="", extra_fields=extra, files=attachments)
    except (OSError, ValueError, urllib.error.URLError):
        return webhook.Delivery("retry", 60)
