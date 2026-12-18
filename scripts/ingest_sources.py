#!/usr/bin/env python3
"""
Deterministic helpers for /ingest-sources, which brings meeting notes, documents
and channel digests into the wiki from the MCP connectors a person already uses
(Granola, Fireflies, Otter, Fathom, Google Drive, Slack, Gmail).

Only the agent can call MCP tools, so the agent fetches. This script owns the
parts that must not depend on the model's judgement:

- where the per-person config and state live, and the privacy tier (in company
  mode everything lands in the local-only private/ tier first);
- the fetch window for each source (everything changed since the last run);
- dedupe by source ID, with a content hash so only real changes come back;
- file names for the raw import and the wiki note, without collisions;
- redacting credentials before anything is written, and skipping documents that
  look like credential stores;
- parsing the raw Granola get_meetings and Google Drive responses.

Stdlib only, so it runs as plain python3 before setup.sh and in Cowork.

    python3 scripts/ingest_sources.py status
    python3 scripts/ingest_sources.py stage --source granola --from granola \\
        --input private/sources/inbox/granola.txt
    python3 scripts/ingest_sources.py stage --source google-drive --from google-drive \\
        --input private/sources/inbox/drive.json
    python3 scripts/ingest_sources.py stage --source fireflies \\
        --input private/sources/inbox/fireflies/

Both commands print JSON. Add --dry-run to stage to see the plan without writing.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.config import _read_setting  # noqa: E402  (stdlib-only module)

STATE_VERSION = 1
DEFAULT_BACKFILL_DAYS = 14
MAX_DIGEST_DAYS = 7
OVERLAP = timedelta(hours=2)
MAX_BODY_CHARS = 60_000
FILL_MARKER = "<!-- ARC:"

KINDS = {"meeting", "doc", "digest"}
KIND_ALIASES = {
    "meeting": "meeting", "meetings": "meeting", "notes": "meeting",
    "doc": "doc", "docs": "doc", "document": "doc", "documents": "doc", "files": "doc",
    "digest": "digest", "digests": "digest",
}
CONNECTOR_KINDS = {
    "granola": "meeting",
    "fireflies": "meeting",
    "otter": "meeting",
    "fathom": "meeting",
    "google-meet": "meeting",
    "google-drive": "doc",
    "slack": "digest",
    "gmail": "digest",
}
OFF_VALUES = {"off", "no", "false", "paused", "disabled"}
PERSONAL_EMAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com",
    "msn.com", "icloud.com", "me.com", "mac.com", "yahoo.com", "aol.com",
    "proton.me", "protonmail.com", "gmx.com", "fastmail.com", "hey.com",
}
SKIP_MIME_TYPES = {
    "application/vnd.google-apps.folder",
    "application/vnd.google-apps.shortcut",
}

# Credentials never reach the wiki: they are replaced before the raw copy is
# written, and the agent writes wiki notes from that redacted copy.
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private key", re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)",
        re.S,
    )),
    ("AWS key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("Slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("Slack webhook", re.compile(r"https://hooks\.slack\.com/services/[A-Za-z0-9/_-]+")),
    ("API key", re.compile(r"\bsk-(?:ant-|proj-|live-)?[A-Za-z0-9_-]{20,}")),
    ("Stripe key", re.compile(r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("bearer token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{20,}=*")),
]
URL_CREDENTIALS = re.compile(r"\b([a-z][a-z0-9+.-]*://[^\s:/@]+:)([^\s@/]+)(@)", re.I)
LABELLED_SECRET = re.compile(
    r"(?i)\b(password|passwd|passcode|pwd|pin|secret|api[ _-]?key|access[ _-]?key|"
    r"access[ _-]?token|auth[ _-]?token|client[ _-]?secret|private[ _-]?key|token)\b"
    r"(\s*(?:is|=|:)\s*)([\"']?)([^\s\"'\x60]{5,}[^\s\"'\x60,.;:!?)\]])"
)
CREDENTIAL_TITLE = re.compile(
    r"(?i)\b(passwords?|credentials?|api[ _-]?keys?|secret[ _-]?keys?|access[ _-]?tokens?|"
    r"recovery[ _-]?codes?|backup[ _-]?codes?|2fa[ _-]?codes?|private[ _-]?keys?|seed[ _-]?phrases?)\b"
)
CREDENTIAL_FILE = re.compile(
    r"(?i)(\.(env|pem|key|p12|pfx|kdbx|keychain|ovpn|ppk|asc|gpg)$|(^|[/\s])\.env(\.|$))"
)


# --- small helpers -----------------------------------------------------------

def slugify(text: str, max_len: int = 60) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")
    if len(slug) > max_len:
        cut = slug[:max_len]
        slug = cut.rsplit("-", 1)[0] if "-" in cut[max_len // 2:] else cut
    return slug.strip("-") or "untitled"


def short_hash(text: str, length: int = 16) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_z(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        try:
            moment = datetime.strptime(text[:10], "%Y-%m-%d")
        except ValueError:
            return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def date_part(value: str | None) -> str:
    match = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", value or "")
    if not match:
        return ""
    year, month, day = (int(part) for part in match.groups())
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return ""


def yaml_value(value) -> str:
    if isinstance(value, list):
        return "[" + ", ".join(yaml_value(v) for v in value) + "]"
    text = str(value)
    if (
        not text
        or text != text.strip()
        or re.search(r":\s|\s#|[\[\]{},\"\n]", text)
        or text[0] in "!&*|>'%@\x60-?"
    ):
        return json.dumps(text, ensure_ascii=False)
    return text


def read_frontmatter(path: Path, limit: int = 4000) -> dict[str, str]:
    try:
        with path.open(encoding="utf-8") as handle:
            text = handle.read(limit)
    except (OSError, UnicodeDecodeError):
        return {}
    return parse_frontmatter(text)[0]


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    values: dict[str, str] = {}
    for line in text[3:end].splitlines():
        if not line.strip() or line.startswith((" ", "\t")) or ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                value = value[1:-1]
        values[key.strip()] = value
    body = text[end + 4:]
    return values, body.lstrip("\n")


# --- the workspace -----------------------------------------------------------

def workspace_mode(root: Path) -> str:
    env = os.environ.get("ARC_MODE", "").strip().lower()
    if env in {"personal", "company"}:
        return env
    value = _read_setting("Mode", root / "context" / "sharing.md", root / "context" / "workspace.md")
    return value if value in {"personal", "company"} else "personal"


@dataclass
class Workspace:
    root: Path
    mode: str

    @classmethod
    def at(cls, root: Path) -> "Workspace":
        root = Path(root).resolve()
        return cls(root=root, mode=workspace_mode(root))

    @property
    def company(self) -> bool:
        return self.mode == "company"

    @property
    def tier(self) -> Path:
        """Where new material lands: private/ in company mode, the shared tree otherwise."""
        return self.root / "private" if self.company else self.root

    @property
    def work_dir(self) -> Path:
        return self.root / "private" / "sources"

    @property
    def state_file(self) -> Path:
        return self.work_dir / "state.json"

    @property
    def inbox(self) -> Path:
        return self.work_dir / "inbox"

    @property
    def config_file(self) -> Path:
        if self.company:
            return self.root / "private" / "context" / "sources.md"
        return self.root / "context" / "sources.md"

    @property
    def raw_dir(self) -> Path:
        return self.tier / "imports" / "sources"

    @property
    def concepts_dir(self) -> Path:
        return self.tier / "wiki" / "concepts"

    def concept_dirs(self) -> list[Path]:
        dirs = [self.root / "wiki" / "concepts"]
        if self.company:
            dirs.append(self.root / "private" / "wiki" / "concepts")
        return dirs

    def raw_dirs(self) -> list[Path]:
        dirs = [self.root / "imports" / "sources"]
        if self.company:
            dirs.append(self.root / "private" / "imports" / "sources")
        return dirs

    def rel(self, path: Path) -> str:
        return Path(path).resolve().relative_to(self.root).as_posix()


# --- config ------------------------------------------------------------------

SETTING_LINE = re.compile(r"^\s*-\s*([A-Za-z][\w ]*?)\s*:\s*(.*?)\s*$")


def parse_config(text: str) -> dict:
    """Parse context/sources.md. Top-level '- Key: value' lines are global
    settings; each '## <connector>' section is one source, where repeated
    '- Watch:' lines build a list."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    settings: dict[str, str] = {}
    sections: list[dict] = []
    current: dict | None = None
    for line in text.splitlines():
        heading = re.match(r"^##\s+(.+?)\s*$", line)
        if heading:
            current = {"label": heading.group(1), "settings": {}, "watch": []}
            sections.append(current)
            continue
        match = SETTING_LINE.match(line)
        if not match:
            continue
        key, value = match.group(1).strip().lower(), match.group(2)
        if current is None:
            settings[key] = value
        elif key == "watch":
            current["watch"].append(value)
        else:
            current["settings"][key] = value

    errors: list[str] = []
    backfill = DEFAULT_BACKFILL_DAYS
    if "backfill" in settings:
        number = re.match(r"\s*(\d+)", settings["backfill"])
        if number:
            backfill = int(number.group(1))
        else:
            errors.append(f"Backfill should be a number of days, got {settings['backfill']!r}")

    sources: list[dict] = []
    for section in sections:
        name = slugify(section["label"])
        kind_text = section["settings"].get("kind", "").strip().lower()
        kind = KIND_ALIASES.get(kind_text) or CONNECTOR_KINDS.get(name)
        if not kind:
            errors.append(f"## {section['label']}: add '- Kind: meetings', 'docs' or 'digest'")
            kind = "doc"
        sources.append({
            "name": name,
            "label": section["label"],
            "kind": kind,
            "watch": section["watch"],
            "enabled": section["settings"].get("status", "on").strip().lower() not in OFF_VALUES,
            "transcripts": section["settings"].get("transcripts", "off").strip().lower() not in OFF_VALUES,
            "settings": section["settings"],
        })
    return {"backfill_days": backfill, "settings": settings, "sources": sources, "errors": errors}


def load_config(ws: Workspace) -> tuple[dict, Path | None, list[str]]:
    warnings: list[str] = []
    path = ws.config_file
    if not path.exists() and ws.company:
        shared = ws.root / "context" / "sources.md"
        if shared.exists():
            warnings.append(
                "Company mode keeps each person's sources in private/context/sources.md. "
                "Move context/sources.md there so teammates don't share one config."
            )
            path = shared
    if not path.exists():
        return {"backfill_days": DEFAULT_BACKFILL_DAYS, "settings": {}, "sources": [], "errors": []}, None, warnings
    return parse_config(path.read_text(encoding="utf-8")), path, warnings


# --- state -------------------------------------------------------------------

def load_state(ws: Workspace) -> dict:
    if ws.state_file.exists():
        try:
            state = json.loads(ws.state_file.read_text(encoding="utf-8"))
            if isinstance(state, dict):
                state.setdefault("sources", {})
                state.setdefault("items", {})
                return state
        except (json.JSONDecodeError, OSError):
            pass
    return {"version": STATE_VERSION, "sources": {}, "items": {}}


def save_state(ws: Workspace, state: dict) -> None:
    ws.state_file.parent.mkdir(parents=True, exist_ok=True)
    state["version"] = STATE_VERSION
    tmp = ws.state_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(ws.state_file)


def fetch_window(source_state: dict, backfill_days: int, now: datetime) -> str:
    """Fetch everything changed since the last run (minus a small overlap that
    dedupe absorbs), or the backfill window on a first run."""
    last = parse_time(source_state.get("last_run"))
    start = last - OVERLAP if last else now - timedelta(days=backfill_days)
    return iso_z(start)


def digest_days(since: str, now: datetime) -> list[str]:
    """Complete local days to digest: from the window start up to yesterday,
    newest last, at most MAX_DIGEST_DAYS."""
    start = (parse_time(since) or now).astimezone(now.tzinfo).date()
    yesterday = now.date() - timedelta(days=1)
    days = []
    day = max(start, yesterday - timedelta(days=MAX_DIGEST_DAYS - 1))
    while day <= yesterday:
        days.append(day.isoformat())
        day += timedelta(days=1)
    return days


# --- items -------------------------------------------------------------------

@dataclass
class Item:
    source: str
    source_id: str
    kind: str
    title: str
    date: str
    body: str
    start: str = ""
    updated: str = ""
    url: str = ""
    participants: list[dict] = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_id}"


def parse_participant(text: str) -> dict:
    text = text.strip()
    match = re.match(r"^(?P<name>[^<]*?)\s*<(?P<email>[^<>\s]+@[^<>\s]+)>\s*$", text)
    if match:
        return {"name": match.group("name").strip() or match.group("email"), "email": match.group("email")}
    match = re.match(r"^(?P<email>[^\s@]+@[^\s@]+)$", text)
    if match:
        return {"name": text.split("@")[0], "email": text}
    return {"name": text}


def normalize_participants(value) -> list[dict]:
    if not value:
        return []
    if isinstance(value, str):
        value = [part for part in re.split(r"[;\n]", value) if part.strip()]
    people = []
    for entry in value:
        person = parse_participant(entry) if isinstance(entry, str) else dict(entry)
        name = str(person.get("name") or "").strip()
        email = str(person.get("email") or "").strip()
        if not name and not email:
            continue
        clean = {"name": name or email.split("@")[0]}
        if email:
            clean["email"] = email
        if person.get("org"):
            clean["org"] = str(person["org"]).strip()
        people.append(clean)
    return people


def normalize_item(raw: dict, source: str, default_kind: str | None = None) -> Item:
    kind = KIND_ALIASES.get(str(raw.get("kind") or "").lower()) or default_kind or CONNECTOR_KINDS.get(source, "doc")
    when = str(raw.get("start") or raw.get("date") or raw.get("updated") or "")
    known = {"source", "source_id", "id", "kind", "title", "date", "start", "updated", "url", "participants", "body", "extra"}
    extra = dict(raw.get("extra") or {})
    extra.update({k: v for k, v in raw.items() if k not in known and isinstance(v, (str, int, float))})
    return Item(
        source=source,
        source_id=str(raw.get("source_id") or raw.get("id") or "").strip(),
        kind=kind,
        title=re.sub(r"\s+", " ", str(raw.get("title") or "")).strip(),
        date=date_part(str(raw.get("date") or when)),
        start=when if kind != "doc" and re.search(r"T\d", when) else "",
        updated=str(raw.get("updated") or ""),
        url=str(raw.get("url") or ""),
        participants=normalize_participants(raw.get("participants")),
        body=str(raw.get("body") or "").strip(),
        extra={k: str(v) for k, v in extra.items() if v not in (None, "")},
    )


# --- raw connector responses -------------------------------------------------

GRANOLA_MEETING = re.compile(r"<meeting\s([^>]*?)(?:/>|>(.*?)</meeting>)", re.S)
XML_ATTR = re.compile(r'([A-Za-z_][\w-]*)="([^"]*)"')


def _tag(text: str, name: str) -> str:
    match = re.search(rf"<{name}(?:\s[^>]*)?>(.*?)</{name}>", text, re.S)
    return html.unescape(match.group(1)).strip() if match else ""


def _split_top_level(text: str, sep: str = ",") -> list[str]:
    parts, depth, current = [], 0, []
    for char in text:
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        if char == sep and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return [part.strip() for part in parts if part.strip()]


def parse_granola_participants(text: str) -> list[dict]:
    """'Ana (note creator) from Acme (ana@acme.com), Ben (ben@example.org)'"""
    people = []
    for entry in _split_top_level(html.unescape(text or "")):
        match = re.match(
            r"^(?P<name>.*?)\s*(?P<creator>\(note creator\))?\s*"
            r"(?:\bfrom\s+(?P<org>[^()]+?))?\s*(?:\((?P<email>[^()\s]+@[^()\s]+)\))?$",
            entry,
        )
        if not match or not (match.group("name") or match.group("email")):
            continue
        person = {"name": (match.group("name") or match.group("email").split("@")[0]).strip()}
        if match.group("email"):
            person["email"] = match.group("email")
        if match.group("org"):
            person["org"] = match.group("org").strip()
        if match.group("creator"):
            person["note_creator"] = True
        people.append(person)
    return people


def parse_granola(text: str) -> list[dict]:
    """Items from Granola's get_meetings response (XML-like text). Meetings
    with no summary and no notes yet come back with an empty body."""
    template_match = re.search(r'url_template="([^"]*)"', text)
    template = html.unescape(template_match.group(1)) if template_match else ""
    items = []
    for match in GRANOLA_MEETING.finditer(text):
        attrs = {key: html.unescape(value) for key, value in XML_ATTR.findall(match.group(1))}
        inner = match.group(2) or ""
        if not attrs.get("id"):
            continue
        summary = _tag(inner, "summary")
        notes = _tag(inner, "private_notes")
        body = summary
        if notes:
            body = (body + "\n\n" if body else "") + "## My notes\n\n" + notes
        url = attrs.get("url") or (template.replace("{id}", attrs["id"]) if template else "")
        items.append({
            "source_id": attrs["id"],
            "kind": "meeting",
            "title": attrs.get("title", ""),
            "start": attrs.get("meeting_at") or attrs.get("created_at", ""),
            "updated": attrs.get("updated_at", ""),
            "url": url,
            "participants": parse_granola_participants(_tag(inner, "known_participants")),
            "body": body,
            "extra": {
                k: attrs[k]
                for k in ("calendar_event_id", "organizer", "ends_at", "folder_ids")
                if attrs.get(k)
            },
        })
    return items


GEMINI_NOTES = re.compile(r"(?i)\s*[-\u2013\u2014]?\s*notes by gemini\s*$")


def parse_drive(payload: dict) -> tuple[list[dict], list[dict]]:
    """Items from Google Drive search_files results plus read_file_content
    responses: {"files": [File, ...], "contents": {fileId: response}}."""
    files = payload.get("files")
    if files is None and isinstance(payload.get("search"), dict):
        files = payload["search"].get("files")
    contents = payload.get("contents") or {}
    items, skipped = [], []
    for meta in files or []:
        file_id = meta.get("id", "")
        title = (meta.get("title") or meta.get("name") or "").strip()
        mime = meta.get("mimeType", "")
        if mime in SKIP_MIME_TYPES or meta.get("trashed"):
            continue
        content = contents.get(file_id) or {}
        text = (content.get("fileContent") or "").strip()
        if not GEMINI_NOTES.search(title) and looks_like_credentials(title):
            skipped.append({"key": f"google-drive:{file_id}", "title": title, "reason": CREDENTIALS_REASON})
            continue
        if not content:
            skipped.append({"key": f"google-drive:{file_id}", "title": title, "reason": "content not fetched"})
            continue
        if content.get("textFormattingNotSupported") or not text:
            skipped.append({"key": f"google-drive:{file_id}", "title": title, "reason": "no readable text"})
            continue
        kind, clean_title, when = "doc", title, meta.get("modifiedTime", "")
        if GEMINI_NOTES.search(title):
            kind = "meeting"
            clean_title = GEMINI_NOTES.sub("", title)
            clean_title = re.sub(r"\s*-\s*\d{4}[/-]\d{1,2}[/-]\d{1,2}.*$", "", clean_title).strip() or title
            when = date_part(title) or meta.get("createdTime", "") or when
        extra = {k: str(meta[k]) for k in ("mimeType", "owner", "ownerName", "lastModifyingUserName", "etag", "parentId") if meta.get(k)}
        items.append({
            "source_id": file_id,
            "kind": kind,
            "title": clean_title,
            "date": when,
            "updated": meta.get("modifiedTime", ""),
            "url": meta.get("viewUrl") or content.get("viewUrl", ""),
            "body": text,
            "extra": extra,
        })
    return items, skipped


def parse_item_files(path: Path) -> list[dict]:
    """Markdown item files: frontmatter (source_id, title, date, ...) + body."""
    files = sorted(p for p in path.rglob("*.md")) if path.is_dir() else [path]
    items = []
    for item_path in files:
        meta, body = parse_frontmatter(item_path.read_text(encoding="utf-8"))
        if meta:
            items.append({**meta, "body": body})
    return items


def read_input(path: Path, fmt: str) -> tuple[list[dict], list[dict]]:
    if fmt == "granola":
        text = path.read_text(encoding="utf-8")
        items = parse_granola(text)
        if text.strip() and not items:
            raise ValueError(
                "No <meeting> blocks found in the Granola response. If Granola changed its "
                "format, write markdown item files instead (see the ingest-sources skill)."
            )
        return items, []
    if fmt == "google-drive":
        return parse_drive(json.loads(path.read_text(encoding="utf-8")))
    if path.is_dir() or path.suffix.lower() == ".md":
        return parse_item_files(path), []
    data = json.loads(path.read_text(encoding="utf-8"))
    return (data.get("items", []) if isinstance(data, dict) else data), []


# --- safety ------------------------------------------------------------------

def _looks_secret(value: str) -> bool:
    return len(value) >= 16 or bool(re.search(r"[\d\W_]", value))


def redact(text: str) -> tuple[str, int]:
    """Replace credentials with a marker. Returns (text, number of redactions)."""
    count = 0

    def mark(label: str):
        def repl(_match: re.Match[str]) -> str:
            nonlocal count
            count += 1
            return f"[redacted {label}]"
        return repl

    for label, pattern in SECRET_PATTERNS:
        text = pattern.sub(mark(label), text)

    def url_repl(match: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return f"{match.group(1)}[redacted]{match.group(3)}"

    text = URL_CREDENTIALS.sub(url_repl, text)

    def labelled(match: re.Match[str]) -> str:
        nonlocal count
        value = match.group(4)
        if value.startswith("[redacted") or not _looks_secret(value):
            return match.group(0)
        count += 1
        return f"{match.group(1)}{match.group(2)}{match.group(3)}[redacted]"

    text = LABELLED_SECRET.sub(labelled, text)
    return text, count


CREDENTIALS_REASON = "looks like a credentials document, never ingested"


def looks_like_credentials(title: str) -> bool:
    return bool(CREDENTIAL_TITLE.search(title) or CREDENTIAL_FILE.search(title))


def skip_reason(item: Item) -> str | None:
    if not item.source_id:
        return "missing source_id"
    if not item.title:
        return "missing title"
    if item.kind not in KINDS:
        return f"unknown kind {item.kind!r}"
    if item.kind == "doc" and looks_like_credentials(item.title):
        return CREDENTIALS_REASON
    if not item.body:
        return "no notes or text yet"
    if item.kind in {"meeting", "digest"} and not item.date:
        return "missing date"
    return None


# --- paths and links ---------------------------------------------------------

def base_name(item: Item) -> str:
    if item.kind == "doc":
        return f"doc-{slugify(item.title)}"
    return f"{item.date}-{slugify(item.title, 50)}"


def _owned_by(path: Path, key: str) -> bool:
    return read_frontmatter(path).get("source_id") == key


def free_path(directory: Path, stem: str, key: str, also: list[Path] = ()) -> Path:
    """<stem>.md unless another item (or a hand-written note) already has that
    name in this folder or in the other tier; then <stem>-<id hash>.md."""
    candidates = [directory / f"{stem}.md"] + [d / f"{stem}.md" for d in also]
    if all(not p.exists() or _owned_by(p, key) for p in candidates):
        return candidates[0]
    return directory / f"{stem}-{short_hash(key, 6)}.md"


def possible_duplicate(ws: Workspace, item: Item, article_path: Path) -> str | None:
    """Another note for the same meeting on the same day: a second notetaker
    (Granola and Gemini notes), a teammate's promoted note, or a hand-written one."""
    if item.kind == "doc":
        return None
    prefix = f"{item.date}-{slugify(item.title, 50)}"
    for directory in ws.concept_dirs():
        for path in sorted(directory.glob(f"{prefix}*.md")):
            if path.resolve() != article_path.resolve() and read_frontmatter(path).get("source_id") != item.key:
                return ws.rel(path)
    return None


def company_slug(domain: str) -> str:
    parts = domain.lower().split(".")
    if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "net", "ac", "gov"}:
        return parts[-3]
    return parts[-2] if len(parts) >= 2 else parts[0]


def suggest_links(ws: Workspace, participants: list[dict]) -> tuple[dict, dict]:
    """Existing person and company articles for the participants, by file name."""
    def existing(slug: str) -> str | None:
        return slug if any((d / f"{slug}.md").exists() for d in ws.concept_dirs()) else None

    people, companies = {}, {}
    for person in participants:
        people[person["name"]] = existing(slugify(person["name"]))
        domain = person.get("email", "").split("@")[-1].lower() if "@" in person.get("email", "") else ""
        if domain and domain not in PERSONAL_EMAIL_DOMAINS and domain not in companies:
            slug = company_slug(domain)
            companies[domain] = existing(slugify(slug)) or existing(slugify(slug.replace("-", "")))
    return people, companies


def participant_line(person: dict, people: dict) -> str:
    slug = people.get(person["name"])
    name = f"[[{slug}|{person['name']}]]" if slug else person["name"]
    org = person.get("org") or (person.get("email", "").split("@")[-1] if "@" in person.get("email", "") else "")
    return f"{name} ({org})" if org else name


# --- rendering ---------------------------------------------------------------

SOURCE_LABELS = {
    "granola": "Granola", "fireflies": "Fireflies", "otter": "Otter", "fathom": "Fathom",
    "google-drive": "Google Drive", "google-meet": "Google Meet", "slack": "Slack", "gmail": "Gmail",
}


def source_label(source: str) -> str:
    return SOURCE_LABELS.get(source, source.replace("-", " ").title())


def render_frontmatter(fields: list[tuple[str, object]]) -> str:
    lines = ["---"]
    for key, value in fields:
        if value in ("", None, []):
            continue
        lines.append(f"{key}: {yaml_value(value)}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def render_raw(item: Item, content_hash: str, fetched: str, redactions: int, truncated: bool) -> str:
    people = [
        f"{p['name']} ({p.get('org') or p['email'].split('@')[-1]})" if (p.get("org") or p.get("email")) else p["name"]
        for p in item.participants
    ]
    header = render_frontmatter([
        ("title", item.title),
        ("source", item.source),
        ("source_id", item.key),
        ("kind", item.kind),
        ("date", item.date),
        ("start", item.start),
        ("updated", item.updated),
        ("url", item.url),
        ("participants", ", ".join(people)),
        ("fetched", fetched),
        ("content_hash", content_hash),
        ("redactions", redactions or ""),
    ])
    note = (
        f"\n\n_Truncated by ARC at {MAX_BODY_CHARS:,} characters. Open the source for the rest._"
        if truncated else ""
    )
    return f"{header}\n# {item.title}\n\n{item.body}{note}\n"


def render_article(item: Item, content_hash: str, raw_rel: str, people: dict, companies: dict, today: str) -> str:
    label = source_label(item.source)
    related = [slug for slug in list(people.values()) + list(companies.values()) if slug]
    related_lines = "\n".join(f"- [[{slug}]]" for slug in dict.fromkeys(related)) or (
        f"{FILL_MARKER} link 2 or more existing articles: the people, the company, the project. -->"
    )
    source_line = f"[Open in {label}]({item.url})" if item.url else label
    if item.kind == "doc":
        title = item.title
        fields = [
            ("title", title), ("type", "source"), ("created", today), ("updated", today),
            ("source", "import"), ("source_id", item.key), ("source_hash", content_hash),
            ("source_url", item.url), ("raw", raw_rel), ("modified", item.date),
            ("tags", ["source", item.source]),
        ]
        intro = f"Summary of a {label} document{', last modified ' + item.date if item.date else ''}. {source_line}. Raw copy: \x60{raw_rel}\x60."
        sections = (
            f"## Summary\n\n{FILL_MARKER} 3 to 6 sentences: what this is, who it is for, what it concludes. -->\n\n"
            f"## Key points\n\n{FILL_MARKER} the facts, numbers, decisions and open questions worth keeping. -->\n"
        )
    else:
        title = f"{item.title} ({item.date})"
        names = [p["name"] for p in item.participants]
        fields = [
            ("title", title), ("type", "meeting" if item.kind == "meeting" else "digest"),
            ("created", today), ("updated", today), ("source", "import"),
            ("source_id", item.key), ("source_hash", content_hash), ("source_url", item.url),
            ("raw", raw_rel), ("date", item.date), ("participants", names),
            ("tags", [item.kind, item.source]),
        ]
        who = ""
        if item.participants:
            who = "\n\n## Participants\n\n" + "\n".join(
                f"- {participant_line(p, people)}" for p in item.participants
            )
        what = "Meeting" if item.kind == "meeting" else "Digest"
        intro = f"{what} on {item.date}. {source_line}. Raw copy: \x60{raw_rel}\x60.{who}"
        sections = (
            f"## Summary\n\n{FILL_MARKER} 2 to 4 sentences on what this was about and where it landed. -->\n\n"
            f"## Decisions\n\n{FILL_MARKER} one line per decision, or 'None recorded'. -->\n\n"
            f"## Action items\n\n{FILL_MARKER} '- [ ] Owner: task (due date if stated)', or 'None recorded'. -->\n\n"
            f"## Notes\n\n{FILL_MARKER} anything else worth keeping, linked to existing articles. -->\n"
        )
    return f"{render_frontmatter(fields)}\n# {title}\n\n{intro}\n\n{sections}\n## Related\n\n{related_lines}\n"


# --- dedupe ------------------------------------------------------------------

def scan_known(ws: Workspace) -> dict[str, dict]:
    """source_id -> what is already on disk, for items the state file doesn't
    know (a second computer, or a deleted state file). Raw copies carry
    content_hash; wiki notes carry source_hash."""
    known: dict[str, dict] = {}
    for directory in ws.raw_dirs():
        if directory.exists():
            for path in directory.rglob("*.md"):
                meta = read_frontmatter(path)
                if meta.get("source_id"):
                    known.setdefault(meta["source_id"], {})
                    known[meta["source_id"]].update(raw=ws.rel(path), hash=meta.get("content_hash", ""))
    for directory in ws.concept_dirs():
        if directory.exists():
            for path in directory.glob("*.md"):
                meta = read_frontmatter(path)
                if meta.get("source_id"):
                    entry = known.setdefault(meta["source_id"], {})
                    entry["article"] = ws.rel(path)
                    entry.setdefault("hash", meta.get("source_hash", ""))
                    entry["article_hash"] = meta.get("source_hash", "")
    return known


def _article_done(ws: Workspace, record: dict, key: str) -> str | None:
    article = record.get("article", "")
    if not article:
        return None
    paths = [ws.root / article]
    if article.startswith("private/"):
        paths.append(ws.root / article[len("private/"):])
    for path in paths:
        if path.exists():
            text = path.read_text(encoding="utf-8")
            meta, _ = parse_frontmatter(text)
            if meta.get("source_id") == key and meta.get("source_hash") == record.get("hash") and FILL_MARKER not in text:
                return ws.rel(path)
    return None


def reconcile(ws: Workspace, state: dict) -> tuple[list[dict], bool]:
    """Mark staged items whose wiki note is finished as ingested; return the rest."""
    pending, changed = [], False
    for key, record in sorted(state["items"].items()):
        if record.get("status") != "staged":
            continue
        done = _article_done(ws, record, key)
        if done:
            record.update(status="ingested", article=done)
            changed = True
        else:
            pending.append({"key": key, "title": record.get("title", ""), "raw": record.get("raw", ""), "article": record.get("article", "")})
    return pending, changed


# --- commands ----------------------------------------------------------------

def status(ws: Workspace, now: datetime | None = None) -> dict:
    now = now or datetime.now().astimezone()
    config, config_path, warnings = load_config(ws)
    state = load_state(ws)
    pending, changed = reconcile(ws, state)
    if changed:
        save_state(ws, state)
    sources = []
    for source in config["sources"]:
        source_state = state["sources"].get(source["name"], {})
        entry = {
            "name": source["name"],
            "label": source["label"],
            "kind": source["kind"],
            "watch": source["watch"],
            "enabled": source["enabled"],
            "transcripts": source["transcripts"],
            "last_run": source_state.get("last_run"),
            "since": fetch_window(source_state, config["backfill_days"], now),
        }
        if source["kind"] == "digest":
            entry["digest_days"] = digest_days(entry["since"], now)
        sources.append(entry)
    return {
        "mode": ws.mode,
        "lands_in": ws.rel(ws.tier) if ws.company else ".",
        "config": ws.rel(config_path or ws.config_file),
        "config_exists": config_path is not None,
        "backfill_days": config["backfill_days"],
        "sources": sources,
        "pending": pending,
        "errors": config["errors"],
        "warnings": warnings,
        "state": ws.rel(ws.state_file),
        "inbox": ws.rel(ws.inbox),
        "raw_dir": ws.rel(ws.raw_dir),
        "notes_dir": ws.rel(ws.concepts_dir),
        "now": iso_z(now),
    }


def stage(
    ws: Workspace,
    source: str,
    raw_items: list[dict],
    *,
    pre_skipped: list[dict] | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
) -> dict:
    now = now or utc_now()
    source = slugify(source)
    config, _, warnings = load_config(ws)
    source_config = next((s for s in config["sources"] if s["name"] == source), None)
    if config["sources"] and source_config is None:
        warnings.append(f"{source} isn't in the sources config; staging it anyway")
    default_kind = source_config["kind"] if source_config else None
    state = load_state(ws)
    known = scan_known(ws)
    today = now.astimezone().date().isoformat()
    fetched = iso_z(now)

    results, skipped = [], list(pre_skipped or [])
    counts = {"new": 0, "updated": 0, "unchanged": 0, "skipped": len(skipped)}
    seen_keys: set[str] = set()

    for raw in raw_items:
        item = normalize_item(raw, source, default_kind)
        reason = skip_reason(item)
        if reason:
            skipped.append({"key": item.key, "title": item.title, "reason": reason})
            counts["skipped"] += 1
            continue
        if item.key in seen_keys:
            continue
        seen_keys.add(item.key)

        item.title, title_redactions = redact(item.title)
        item.body, redactions = redact(item.body)
        redactions += title_redactions
        truncated = len(item.body) > MAX_BODY_CHARS
        if truncated:
            item.body = item.body[:MAX_BODY_CHARS].rstrip()
        content_hash = short_hash(item.title + "\n" + item.body)

        record = state["items"].get(item.key) or {}
        on_disk = known.get(item.key, {})
        previous_hash = record.get("hash") or on_disk.get("hash")
        if previous_hash == content_hash:
            if not record:
                state["items"][item.key] = {
                    "title": item.title, "kind": item.kind, "date": item.date, "hash": content_hash,
                    "raw": on_disk.get("raw", ""), "article": on_disk.get("article", ""),
                    "status": "ingested" if on_disk.get("article_hash") == content_hash else "staged",
                    "first_seen": fetched,
                }
            counts["unchanged"] += 1
            results.append({"key": item.key, "status": "unchanged", "title": item.title})
            continue

        status_label = "updated" if previous_hash else "new"
        counts[status_label] += 1
        raw_rel = record.get("raw") or on_disk.get("raw")
        article_rel = record.get("article") or on_disk.get("article")
        shared_article = None
        if ws.company:
            if raw_rel and not raw_rel.startswith("private/"):
                raw_rel = None
            if article_rel and not article_rel.startswith("private/"):
                shared_article, article_rel = article_rel, None  # promoted: update privately first
        other_tier = [ws.root / "wiki" / "concepts"] if ws.company else []
        stem = base_name(item)
        raw_path = ws.root / raw_rel if raw_rel else free_path(ws.raw_dir / item.source, stem, item.key)
        article_path = ws.root / article_rel if article_rel else free_path(ws.concepts_dir, stem, item.key, other_tier)

        people, companies = suggest_links(ws, item.participants)
        result = {
            "key": item.key,
            "status": status_label,
            "kind": item.kind,
            "title": item.title,
            "date": item.date,
            "url": item.url,
            "raw": ws.rel(raw_path),
            "article": ws.rel(article_path),
            "article_exists": article_path.exists(),
            "shared_article": shared_article,
            "possible_duplicate": possible_duplicate(ws, item, article_path) if status_label == "new" else None,
            "source_hash": content_hash,
            "people": people,
            "companies": companies,
            "redactions": redactions,
            "truncated": truncated,
        }
        results.append(result)
        if dry_run:
            continue

        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(render_raw(item, content_hash, fetched, redactions, truncated), encoding="utf-8")
        if not article_path.exists():
            article_path.parent.mkdir(parents=True, exist_ok=True)
            article_path.write_text(
                render_article(item, content_hash, ws.rel(raw_path), people, companies, today),
                encoding="utf-8",
            )
        state["items"][item.key] = {
            **record,
            "title": item.title,
            "kind": item.kind,
            "date": item.date,
            "updated": item.updated,
            "hash": content_hash,
            "raw": ws.rel(raw_path),
            "article": ws.rel(article_path),
            "status": "staged",
            "first_seen": record.get("first_seen", fetched),
            "last_staged": fetched,
        }

    if not dry_run:
        source_state = state["sources"].setdefault(source, {})
        source_state["last_run"] = fetched
        source_state["runs"] = int(source_state.get("runs", 0)) + 1
        save_state(ws, state)

    return {
        "source": source,
        "mode": ws.mode,
        "dry_run": dry_run,
        "counts": counts,
        "items": results,
        "skipped": skipped,
        "warnings": warnings,
    }


def _within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ARC ingest-sources helper")
    parser.add_argument("--root", default=str(PROJECT_ROOT), help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="mode, config, fetch windows, unfinished notes")
    stage_parser = sub.add_parser("stage", help="dedupe, redact and file fetched items")
    stage_parser.add_argument("--source", required=True, help="connector name, as in the config")
    stage_parser.add_argument("--from", dest="fmt", default="items", choices=["items", "granola", "google-drive"])
    stage_parser.add_argument("--input", help="file or folder with the fetched items (omit when nothing changed)")
    stage_parser.add_argument("--dry-run", action="store_true")
    stage_parser.add_argument("--keep-input", action="store_true", help="keep inbox files after staging")
    args = parser.parse_args(argv)

    ws = Workspace.at(Path(args.root))
    if args.command == "status":
        print(json.dumps(status(ws), indent=2))
        return 0

    items, pre_skipped, input_path = [], [], None
    if args.input:
        input_path = Path(args.input)
        if not input_path.is_absolute():
            input_path = ws.root / input_path
        if not input_path.exists():
            print(json.dumps({"error": f"input not found: {args.input}"}))
            return 2
        try:
            items, pre_skipped = read_input(input_path, args.fmt)
        except (ValueError, json.JSONDecodeError) as exc:
            print(json.dumps({"error": str(exc)}))
            return 2
    result = stage(ws, args.source, items, pre_skipped=pre_skipped, dry_run=args.dry_run)
    if input_path and not args.dry_run and not args.keep_input and _within(input_path, ws.inbox):
        targets = sorted(input_path.rglob("*"), reverse=True) + [input_path] if input_path.is_dir() else [input_path]
        for target in targets:
            if target.is_file():
                target.unlink()
            elif target.is_dir() and target != ws.inbox and not any(target.iterdir()):
                target.rmdir()
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
