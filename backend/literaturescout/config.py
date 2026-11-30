"""
Configuration: one TOML file, every key optional. Without `[folders] path` the
app keeps the notes and digests in its own data folder; with it, in two
subfolders of that external folder (one an Obsidian vault, for example).

Lookup order for the file:
  1. LITERATURESCOUT_APP_CONFIG environment variable (path)
  2. <local>/app/config.toml, where <local> is LITERATURESCOUT_LOCAL or the
     per-OS app-data folder (%LOCALAPPDATA%/LiteratureScout on Windows)
  3. literaturescout.toml in the current working directory or up to three
     parents above it (dev: the repo root, found from backend/)

Formats are standardised (contracts/), locations and names are configured here.
Secrets never live in the config: only the *names* of environment variables.
"""

from __future__ import annotations

import os
import platform
import tomllib
from pathlib import Path
from typing import Any
from urllib.parse import quote

from pydantic import BaseModel, Field, field_validator, model_validator


def _default_local() -> Path:
    system = platform.system()
    if system == "Windows":
        base = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
        return Path(base) / "LiteratureScout"
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "LiteratureScout"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "literaturescout"


ENV_PREFIXES = ("LITERATURESCOUT_",)


def env_var(suffix: str) -> str:
    """`LITERATURESCOUT_<suffix>` when set, else ""."""
    for prefix in ENV_PREFIXES:
        val = os.environ.get(prefix + suffix, "").strip()
        if val:
            return val
    return ""


class Paths(BaseModel):
    vault: Path | None = None            # older name for [folders] path (read with the old 01-Feeds / 02-Papers layout)
    local: Path | None = None            # default: per-OS app data / LiteratureScout
    app_state: Path | None = None        # default: <local>/app

    def resolved_local(self) -> Path:
        return Path(env_var("LOCAL") or self.local or _default_local())

    def resolved_app_state(self) -> Path:
        return self.app_state or (self.resolved_local() / "app")


OLD_NOTES, OLD_DIGESTS = "02-Papers", "01-Feeds"  # the subfolders of an install that set `paths.vault`
OBSIDIAN_LINK = "obsidian://open?vault={folder}&file={file}"  # with no link set, the vault is found (Config.note_link)
VSCODE_LINK = "vscode://file/{path}"
# The run time Paper notes gets when it is switched on with no times of its own:
# an hour after the default fetch, so a Screened digest's model calls are done.
# A schedule that already names papernotes (even with no times) is left as is.
PAPERNOTES_DEFAULT_TIME = "09:00"
# The same for Autocommit: in the evening, after the day's digest and notes are
# written (a run missed while the app was off is caught up at the next start).
AUTOCOMMIT_DEFAULT_TIME = "21:00"


class Folders(BaseModel):
    """Where the notes and the digests live: one folder, two subfolders.
    Changed from Settings → Notes folder (it moves the files), not by a plain save."""

    path: Path | None = None             # an external folder (Obsidian, Logseq, ...); none = in the app (<app_state>/data)
    notes: str = "Papers"                # subfolder names inside an external folder
    digests: str = "Digests"
    lists_in_digests: bool = False       # the feed list and the seen list inside the digests subfolder (an older `vault` install)

    @field_validator("notes", "digests")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip().strip("/\\")
        if not v or v in (".", ".."):
            raise ValueError("Enter a name for each subfolder.")
        if any(c in v for c in '/\\:*?"<>|'):
            raise ValueError('A subfolder name cannot contain / \\ : * ? " < > |.')
        return v


class Server(BaseModel):
    host: str = "127.0.0.1"
    port: int = 14242
    instance: str = ""  # a second install's own name (names.py): its autostart entry, shortcut and app folder
    poll_seconds: int = 30


class Feeds(BaseModel):
    backups_keep: int = 50               # an `allow_write` key from before 2026-11-29 (a lock on the feed list) is ignored


HIGHLIGHTS = ("off", "note", "pdf")  # zotero.highlights


class Zotero(BaseModel):
    user_id_env: str = "ZOTERO_USER_ID"
    api_key_env: str = "ZOTERO_API_KEY"
    refresh_minutes: int = 15
    # The workflow tags (before 2026-11-22 the defaults were to-check, in-progress, skimmed and
    # note-failed, and the model's highlights were tagged claude: an older install saves its names).
    tag_queue: str = "note-queued"
    tag_claimed: str = "note-in-progress"
    tag_done: str = "note-done"
    tag_failed: str = "note-failed"
    highlight_tag: str = "model-highlight"  # on the highlights the model adds to a PDF in Zotero
    excluded_collections: list[str] = Field(default_factory=list)  # Zotero collections never shown or noted (e.g. teaching)
    local_api: bool = True  # read through the desktop app's local API while it is open (zotero/local.py); writes stay on zotero.org
    # The in-app note writer's Zotero writes. Tags: only the workflow tags above
    # are ever added or removed (off by default). Highlights (Settings → Zotero →
    # Workflow): "off" (the note has no Highlights section), "note" (the passages
    # are listed in the note) or "pdf" (also added to the PDF, tagged
    # `highlight_tag`; a re-run deletes only those without a comment of the reader's).
    write_tags: bool = False
    highlights: str = "note"

    @model_validator(mode="before")
    @classmethod
    def _older_highlights(cls, data: Any) -> Any:
        """Before 2026-11-29 two switches: `write_highlights` here and
        `notes.highlights` (Config._older_highlights reads both)."""
        if not isinstance(data, dict) or "write_highlights" not in data:
            return data
        data = dict(data)
        old = data.pop("write_highlights")
        data.setdefault("highlights", "pdf" if old else "note")
        return data

    @field_validator("highlights")
    @classmethod
    def _highlights(cls, v: str) -> str:
        if v not in HIGHLIGHTS:
            raise ValueError("Highlights must be Off, In the note, or In the note and on the PDF.")
        return v

    @property
    def highlights_in_note(self) -> bool:
        return self.highlights != "off"

    @property
    def highlights_on_pdf(self) -> bool:
        return self.highlights == "pdf"


class Jobs(BaseModel):
    # The app runs the jobs itself (a cron-like schedule of its own). An older
    # config's `backend` ("none", the jobs outside the app, removed 2026-11-29, or
    # the Task Scheduler one) and `allow_toggle` (removed 2026-11-29) are ignored.
    backend: str = "auto"
    # internal backend: daily run times per job, local "HH:MM" (the digest has
    # none: it runs after each scheduled fetch); and whether a run missed while
    # the app was down starts at the next launch. `scout` is read as `fetch`.
    schedule: dict[str, list[str]] = Field(default_factory=lambda: {"fetch": ["08:00"]})
    catch_up: bool = True
    # between runs of Fetch feeds, read new and busy feeds every hour and set their new
    # papers aside for the next run (literaturescout_pipeline/scout/checks.py)
    check_hourly: bool = True

    @model_validator(mode="before")
    @classmethod
    def _scout_is_fetch(cls, data: Any) -> Any:
        """Before 2026-11-18 one job, `scout`, fetched and digested; its
        schedule is the Fetch feeds job's now."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        sched = data.get("schedule")
        if isinstance(sched, dict) and "scout" in sched:
            sched = dict(sched)
            old = sched.pop("scout")
            sched.setdefault("fetch", old)
            data["schedule"] = sched
        return data

    def resolved_backend(self) -> str:
        # always the app's own scheduler, whatever an older config says
        return "internal"


class LLM(BaseModel):
    """Language model access (contracts/llm.md).
    Keys never live here: `api_key_env` is the *name* of an environment
    variable; the alternative is the OS credential store."""

    mode: str = "local"                  # local | api | cli
    base_url: str = "http://localhost:11434/v1"
    model: str = "qwen3:14b"
    api_key_env: str = "LITERATURESCOUT_LLM_KEY"
    json_mode: str = "auto"              # auto | schema | prompt
    temperature: float = 0.0
    command: str = "claude"              # cli mode: claude | codex | gemini | custom
    cli_model: str = "sonnet"
    cli_template: list[str] = Field(default_factory=list)
    scoring_model: str = ""                # Model for the digest: another model for screening; empty = `model`
    notes_model: str = ""                  # before 2026-11-29; moved into `model` at start (services/older_settings.py)
    context_tokens: int = 32000
    timeout_seconds: int = 600


class Scout(BaseModel):
    # How far the nightly run goes. fetch = feeds only (the pool);
    # embeddings = rank by theme fit, no language model; model = prefilter + model scoring.
    mode: str = "fetch"                  # until the welcome on first open, or Settings → General, chooses a digest
    pool_days: int = 90                  # days of pool files kept under <app_state>/pool
    rubric: str = ""                     # own screening instructions, Settings → Interests (empty = made from the interests; at most 20,000 characters)
    rubric_file: str = ""                # a text file with them (config files only; `rubric` wins; at start its text is copied into `rubric` once)
    prompt: str = ""                     # the scoring instruction template, the user's own (Settings → Language model → Prompts); empty = the default
    prompt_file: str = ""                # a file with it (config files only; `prompt` wins when set)
    starting_tags: list[str] = Field(default_factory=list)  # digest tags to prefer until the user's own digests have some (a template's)
    contact_email: str = ""              # sent to Europe PMC / OpenAlex / Crossref as a polite identifier (optional)
    lookup_timeout: int = 10             # seconds per abstract/DOI lookup (Crossref, Europe PMC, OpenAlex)
    lookup_skip_after: int = 3           # a lookup service failing this many times in a row is skipped for the rest of the run (0 = never)

    @field_validator("mode")
    @classmethod
    def _mode(cls, v: str) -> str:
        if v not in ("fetch", "embeddings", "model"):
            raise ValueError("scout.mode must be fetch, embeddings or model")
        return v

    @field_validator("starting_tags")
    @classmethod
    def _starting_tags(cls, v: list[str]) -> list[str]:
        """Each tag as the digest writes them (tag_style: "Division of labour" ->
        division-of-labor), no repeats, at most 40."""
        from literaturescout_pipeline.tag_style import topic_tag

        out: list[str] = []
        for t in v:
            tag = topic_tag(t)
            if tag and tag not in out:
                out.append(tag)
        return out[:40]


class Notes(BaseModel):
    """In-app paper notes."""

    # Off hides the Papers page and leaves the paper-notes job out of the in-app scheduler.
    enabled: bool = False
    max_per_run: int = 10                # model runs per Paper notes run (each run time)
    max_fails: int = 3                   # failed runs before an item is tagged failed
    max_paper_tokens: int = 24000        # paper text sent to the model (the rest is cut)
    # How a note opens outside the app (the folder itself: [folders]).
    open_in: str = ""                    # none | default (the system's app for .md) | link (open_link); "" = link with a folder of your own, else none
    open_link: str = ""                  # a link with {file}, {path}, {folder}; empty = Obsidian, the vault found by itself
    allow_write: bool = True             # Key takeaways, topics and My notes can be edited in the app
    prompt: str = ""                     # the note instruction template, the user's own (Settings → Language model → Prompts); empty = the default
    prompt_file: str = ""                # a file with it (config files only; `prompt` wins when set)

    @model_validator(mode="before")
    @classmethod
    def _older_keys(cls, data: Any) -> Any:
        """Before 2026-11-19: `mode` (app = none, obsidian = the Obsidian link,
        auto = the default), `open_in = "obsidian"`, and `obsidian_vault` (a
        vault name other than the folder's: written into the link)."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        if "mode" in data:
            data.setdefault("open_in", {"app": "none", "obsidian": "link"}.get(data.pop("mode"), ""))
        if data.get("open_in") == "obsidian":
            data["open_in"] = "link"
        vault = data.pop("obsidian_vault", "")
        if vault and not data.get("open_link"):
            data["open_link"] = OBSIDIAN_LINK.replace("{folder}", quote(vault, safe=""))
        return data

    @field_validator("open_in")
    @classmethod
    def _open_in(cls, v: str) -> str:
        if v not in ("", "none", "default", "link"):
            raise ValueError("notes.open_in must be none, default or link")
        return v

    @field_validator("open_link")
    @classmethod
    def _open_link(cls, v: str) -> str:
        v = v.strip()
        if v and ("://" not in v or v.split(":", 1)[0].lower() in ("javascript", "data", "file", "vbscript")):
            raise ValueError("The link must start with the app's own scheme, such as obsidian:// or vscode://.")
        return v


class EmbeddingTheme(BaseModel):
    name: str
    text: str
    weight: float = 1.0


class Embeddings(BaseModel):
    """The embedding prefilter (contracts/embeddings.md)."""

    mode: str = "off"                    # off | endpoint (Settings → Ranking: on this computer or a cloud account) | local (in the app: an add-on, not offered yet)
    model: str = "qwen3-embedding:8b"
    device: str = "auto"                 # local: auto | cpu | cuda
    base_url: str = "http://localhost:11434/v1"  # endpoint: Ollama on this computer; empty = the same
    api_key_env: str = "LITERATURESCOUT_EMBED_KEY"
    timeout_seconds: int = 300
    batch_size: int = 16
    top_n: int = 100
    audit_sample: int = 5
    protect_title_only: bool = True
    themes: list[EmbeddingTheme] = Field(default_factory=list)  # a `preset` key from before 2026-11-22 is ignored


class Email(BaseModel):
    """Optional digest e-mail. The password is
    never here: `password_env` names an environment variable, else the
    credential store entry `email:<username>`."""

    enabled: bool = False
    provider: str = "gmail"              # gmail | outlook | smtp
    host: str = "smtp.gmail.com"
    port: int = 465
    security: str = "ssl"                # ssl | starttls | none
    username: str = ""
    from_address: str = ""                 # config file only (not on the page): another sender than `username`
    password_env: str = "GMAIL_APP_PASSWORD"
    recipients: list[str] = Field(default_factory=list)
    daily: bool = True                   # before 2026-11-29 a second switch; folded into `enabled` at start (services/older_settings.py)


class Autocommit(BaseModel):
    """Optional git autocommit of the digests and notes folders."""

    enabled: bool = False
    repo: str = ""                       # repository root; default: the notes folder's repository
    paths: list[str] = Field(default_factory=list)  # relative to the repo; default: digests and notes folders
    branch: str = "main"
    push: bool = True
    remote: str = "origin"
    message_prefix: str = "Auto"


class Papers(BaseModel):
    """How the Papers list and the note header show tags."""

    stars: bool = False                  # read "⭐⭐⭐"-style Zotero tags as a rating (badge + Stars filter); off = ordinary tags
    tags: str = "both"                   # topics | both: the model's topic tags alone, or with the Zotero tags
    hidden_zotero_tags: list[str] = Field(default_factory=list)  # housekeeping tags never shown; the workflow tags and the highlight tag are always hidden


class Tags(BaseModel):
    """The model-assisted tag merge: its instruction template, editable on the Prompts panel."""

    merge_prompt: str = ""               # the user's own instructions; empty = the default
    merge_prompt_file: str = ""          # a file with them (config files only; `merge_prompt` wins when set)


class Logs(BaseModel):
    fetch: str = "fetch.log"
    digest: str = "digest.log"
    scout: str = "scout.log"             # the combined job before 2026-11-18: read as Fetch feeds history
    papernotes: str = "papernotes.log"
    autocommit: str = "autocommit.log"


APP_NAME = "LiteratureScout"  # fixed; an old `[app]` table in a config file is ignored


class Config(BaseModel):
    paths: Paths = Field(default_factory=Paths)
    folders: Folders = Field(default_factory=Folders)
    server: Server = Field(default_factory=Server)
    feeds: Feeds = Field(default_factory=Feeds)
    zotero: Zotero = Field(default_factory=Zotero)
    jobs: Jobs = Field(default_factory=Jobs)
    llm: LLM = Field(default_factory=LLM)
    scout: Scout = Field(default_factory=Scout)
    embeddings: Embeddings = Field(default_factory=Embeddings)
    notes: Notes = Field(default_factory=Notes)
    email: Email = Field(default_factory=Email)
    papers: Papers = Field(default_factory=Papers)
    tags: Tags = Field(default_factory=Tags)
    autocommit: Autocommit = Field(default_factory=Autocommit)
    logs: Logs = Field(default_factory=Logs)

    source: Path | None = Field(default=None, exclude=True)
    overlay: Path | None = Field(default=None, exclude=True)  # <app_state>/settings.json, when present

    # ---- older configs ---------------------------------------------------
    @model_validator(mode="before")
    @classmethod
    def _older_highlights(cls, data: Any) -> Any:
        """Before 2026-11-29 the highlights were two switches: `notes.highlights`
        (ask for passages, the note's Highlights section) and
        `zotero.write_highlights` (also on the PDF). Now one choice,
        `zotero.highlights`; an explicit one wins over the old switches."""
        if not isinstance(data, dict):
            return data
        notes, zotero = data.get("notes"), data.get("zotero")
        old_notes = isinstance(notes, dict) and "highlights" in notes
        old_zotero = isinstance(zotero, dict) and "write_highlights" in zotero
        if not (old_notes or old_zotero):
            return data
        data = dict(data)
        n = dict(notes) if isinstance(notes, dict) else {}
        z = dict(zotero) if isinstance(zotero, dict) else {}
        asked = bool(n.pop("highlights", True))
        on_pdf = bool(z.pop("write_highlights", False))
        z.setdefault("highlights", "off" if not asked else "pdf" if on_pdf else "note")
        if isinstance(notes, dict):
            data["notes"] = n
        data["zotero"] = z
        return data

    @model_validator(mode="before")
    @classmethod
    def _older_vault_table(cls, data: Any) -> Any:
        """The `[vault]` table (before 2026-11-18): its folder names become the
        subfolder names, its vault name the notes' Obsidian vault name."""
        if not isinstance(data, dict) or not isinstance(data.get("vault"), dict):
            return data
        data = dict(data)
        old = data.pop("vault")
        folders = dict(data.get("folders") or {})
        if old.get("papers_dir"):
            folders.setdefault("notes", old["papers_dir"])
        if old.get("feeds_dir"):
            folders.setdefault("digests", old["feeds_dir"])
        data["folders"] = folders
        if old.get("obsidian_vault"):
            notes = dict(data.get("notes") or {})
            notes.setdefault("open_link", OBSIDIAN_LINK.replace("{folder}", quote(old["obsidian_vault"], safe="")))
            data["notes"] = notes
        return data

    @model_validator(mode="after")
    def _older_vault_path(self) -> Config:
        """`paths.vault` (before 2026-11-18) is the external folder with the old
        layout: 02-Papers, 01-Feeds, the feed list inside 01-Feeds. A folder set
        under [folders] (or from Settings) wins."""
        given = self.folders.model_fields_set
        if self.paths.vault is not None and "path" not in given:  # an explicit empty path (In the app) wins too
            self.folders.path = self.paths.vault
            if "notes" not in given:
                self.folders.notes = OLD_NOTES
            if "digests" not in given:
                self.folders.digests = OLD_DIGESTS
            if "lists_in_digests" not in given:
                self.folders.lists_in_digests = True
        return self

    # ---- data layout: the external folder when one is set,
    # else the app-owned folder <app_state>/data ------------------------------
    @property
    def data_dir(self) -> Path:
        return self.app_state_dir / "data"

    @property
    def folder(self) -> Path | None:
        """The external folder, or None (in the app)."""
        return self.folders.path

    @property
    def external(self) -> bool:
        return self.folders.path is not None

    @property
    def notes_dir(self) -> Path:
        return self.folders.path / self.folders.notes if self.folders.path else self.data_dir / "notes"

    @property
    def papers_dir(self) -> Path:  # older name for notes_dir
        return self.notes_dir

    @property
    def attachments_dir(self) -> Path:
        return self.notes_dir / "attachments"

    @property
    def digests_dir(self) -> Path:
        return self.folders.path / self.folders.digests if self.folders.path else self.data_dir / "digests"

    @property
    def feeds_dir(self) -> Path:  # older name for digests_dir
        return self.digests_dir

    @property
    def lists_dir(self) -> Path:
        """The feed list and the seen list: the app's own, or (an older install) the digests subfolder."""
        return self.digests_dir if self.external and self.folders.lists_in_digests else self.data_dir / "feeds"

    @property
    def feed_list_path(self) -> Path:
        return self.lists_dir / "rss_feeds_list.txt"

    @property
    def seen_papers_path(self) -> Path:
        return self.lists_dir / "seen_papers.json"

    @property
    def open_in(self) -> str:
        """none | default | link. Unset: the link with a folder of your own (an
        older vault install had Open in Obsidian), else none."""
        return self.notes.open_in or ("link" if self.external else "none")

    @property
    def open_link(self) -> str:
        """The Linked app pattern; empty = Obsidian, found by itself (`note_link`)."""
        return self.notes.open_link

    def obsidian_root(self) -> Path | None:
        """The Obsidian vault the notes folder belongs to: the folder itself or the
        nearest one above it that holds Obsidian's `.obsidian` folder."""
        root = self.folders.path or self.data_dir
        for d in (root, *root.parents):
            try:
                if (d / ".obsidian").is_dir():
                    return d
            except OSError:
                return None
        return None

    def note_link(self, path: Path) -> str | None:
        """The Linked app link for a note file. No link set: Obsidian, with the
        vault found by `obsidian_root` (else the folder taken as the vault) and
        the note's place inside it. A link set: {file} the note inside the
        folder without .md, {path} its full path, {folder} the folder's name."""
        if self.open_in != "link":
            return None
        root = self.folders.path or self.data_dir
        if not self.open_link:
            vault = self.obsidian_root() or root
            return OBSIDIAN_LINK.replace("{folder}", quote(vault.name, safe="")).replace("{file}", quote(_inside(path, vault), safe="/"))
        return (
            self.open_link.replace("{file}", quote(_inside(path, root), safe="/"))
            .replace("{path}", quote(path.as_posix(), safe="/:"))
            .replace("{folder}", quote(root.name, safe=""))
        )

    @property
    def notes_writable(self) -> bool:
        """The app may edit notes (Key takeaways, topics, My notes) when
        `notes.allow_write` is on; the mtime check and the atomic write protect the file."""
        return self.notes.allow_write

    @property
    def local_dir(self) -> Path:
        return self.paths.resolved_local()

    @property
    def state_dir(self) -> Path:
        return self.local_dir / "state"

    @property
    def logs_dir(self) -> Path:
        return self.local_dir / "logs"

    @property
    def app_state_dir(self) -> Path:
        return self.paths.resolved_app_state()

    @property
    def app_log_path(self) -> Path:
        return self.app_state_dir / "app.log"

    @property
    def models_dir(self) -> Path:
        return self.app_state_dir / "models"

    @property
    def embeddings_dir(self) -> Path:
        return self.app_state_dir / "embeddings"

    @property
    def pool_dir(self) -> Path:
        return self.app_state_dir / "pool"

    def public_dict(self) -> dict[str, Any]:
        """Effective config for /api/config. Redacts anything that looks secret
        (there should be nothing, but the rule is enforced anyway)."""
        data = self.model_dump(mode="json")
        data["_source"] = str(self.source) if self.source else None
        data["_derived"] = {
            "local_dir": str(self.local_dir),
            "state_dir": str(self.state_dir),
            "logs_dir": str(self.logs_dir),
            "app_state_dir": str(self.app_state_dir),
            "app_log": str(self.app_log_path),
            "jobs_backend": self.jobs.resolved_backend(),
            "data_dir": str(self.data_dir),
            "notes_dir": str(self.notes_dir),
            "digests_dir": str(self.digests_dir),
            "feed_list": str(self.feed_list_path),
            "folder": str(self.folder) if self.folder else None,
            "open_in": self.open_in,
            "open_link": self.open_link,
            "obsidian_vault": str(vault) if (vault := self.obsidian_root()) else None,  # the vault Open in found (Settings)
            "notes_writable": self.notes_writable,
        }
        return _redact(data)


def _redact(obj: Any) -> Any:
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            kl = k.lower()
            if any(s in kl for s in ("key", "token", "secret", "password")) and not kl.endswith("_env"):
                out[k] = "***"
            else:
                out[k] = _redact(v)
        return out
    if isinstance(obj, list):
        return [_redact(v) for v in obj]
    return obj


def _inside(path: Path, root: Path) -> str:
    """The note's place under `root`, without .md (its bare name when outside)."""
    try:
        return path.relative_to(root).with_suffix("").as_posix()
    except ValueError:
        return path.stem


def _absolute_folder(cfg: Config, path: Path) -> None:
    """A relative external folder is relative to the config file."""
    p = cfg.folders.path
    if p is not None and not p.is_absolute():
        cfg.folders.path = (path.parent / p).resolve()


def find_config_file() -> Path | None:
    env = env_var("APP_CONFIG")
    if env:
        return Path(env)
    local = Path(env_var("LOCAL") or _default_local()) / "app" / "config.toml"
    if local.is_file():
        return local
    # Dev: the repo-root file, found from the cwd or up to three parents above it
    # (so `uv run` from backend/ and tests from backend/tests/ both find it).
    here = Path.cwd()
    for d in [here, *here.parents[:3]]:
        cand = d / "literaturescout.toml"
        if cand.is_file():
            return cand
    return None


def load_config(path: Path | None = None) -> Config:
    path = path or find_config_file()
    data: dict[str, Any] = {}
    if path is not None:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    cfg = Config.model_validate(data)
    cfg.source = path
    # Relative paths in a dev config are relative to the config file.
    if path is not None:
        for field in ("vault", "local", "app_state"):
            p = getattr(cfg.paths, field)
            if p is not None and not p.is_absolute():
                setattr(cfg.paths, field, (path.parent / p).resolve())
        _absolute_folder(cfg, path)
    # Settings edited in the app overlay the file's values.
    overlay = cfg.app_state_dir / "settings.json"
    if overlay.is_file():
        from .services.settings_store import deep_merge, read_overlay

        ov = read_overlay(overlay)
        if ov:
            merged = Config.model_validate(deep_merge(data, ov))
            merged.paths = cfg.paths
            merged.source = path
            if path is not None:
                _absolute_folder(merged, path)
            cfg = merged
    cfg.overlay = overlay
    return cfg
