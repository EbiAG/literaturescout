"""
The in-app pipeline jobs, built from the app config.

Fetch feeds always runs; the Digest runs after each scheduled fetch while the
Digest setting is Ranked or Screened; paper notes and autocommit run when they
are switched on in Settings. A job that is off is listed with `run` None. The jobs run against the
folders the config describes (the app's own, or an external notes folder).

Each job returns an `Outcome` built from its run report (the *_outcome
functions): warnings for what a later run puts right or what went wrong in
one part only, failures for a run that could not do its work.
"""

from __future__ import annotations

import logging
from pathlib import Path

from literaturescout_pipeline.autocommit import AutocommitError, AutocommitSettings, run_autocommit
from literaturescout_pipeline.email import EmailSettings, error_text, send_digest
from literaturescout_pipeline.email import outcome as email_outcome
from literaturescout_pipeline.embeddings import EmbeddingSettings
from literaturescout_pipeline.embeddings.settings import OLLAMA_URL
from literaturescout_pipeline.jobs import JobRunner, JobSpec, Outcome, Warn, rename_state
from literaturescout_pipeline.llm import LLMSettings
from literaturescout_pipeline.notes import NotesContext, NoteSettings, run_notes
from literaturescout_pipeline.scout.fetch import FetchSettings, load_waiting
from literaturescout_pipeline.scout.prompts import rubric_from_themes
from literaturescout_pipeline.scout.run import ScoutAborted, ScoutContext, run_digest, run_fetch
from literaturescout_pipeline.settings import PipelineSettings
from literaturescout_pipeline.zotero import make_client

from ..config import Config

log = logging.getLogger(__name__)

# the banner names in the job logs ("Starting Fetch feeds at ...")
JOB_LABELS = {"fetch": "Fetch feeds", "digest": "Digest", "papernotes": "Paper notes", "autocommit": "Autocommit"}


def pipeline_settings(config: Config) -> PipelineSettings:
    """The app's folders: notes, digests and attachments where the config
    puts them (its own data folder or an external one), state and staging
    under the local folder."""
    common = {
        "notes_dir": config.notes_dir,
        "attachments_dir": config.attachments_dir,
        "feeds_dir": config.digests_dir,
        "excluded_collections": list(config.zotero.excluded_collections),
        "tag_queue": config.zotero.tag_queue,
        "tag_claimed": config.zotero.tag_claimed,
        "tag_done": config.zotero.tag_done,
        "tag_failed": config.zotero.tag_failed,
        "highlight_tag": config.zotero.highlight_tag,
    }
    return PipelineSettings.for_app_folder(
        config.data_dir,
        state_dir=config.state_dir,
        staging_dir=config.local_dir / "staging",
        embed_root=config.folder,  # an external folder: image embeds relative to it (02-Papers/attachments/x.png), as a vault resolves them
        **common,
    )


RUBRIC_MAX = 20_000  # characters of own instructions


def rubric_file_path(config: Config) -> Path | None:
    """The config's rubric file (relative to the config file), or None."""
    if not config.scout.rubric_file:
        return None
    p = Path(config.scout.rubric_file)
    if not p.is_absolute() and config.source is not None:
        p = config.source.parent / p
    return p


def scout_rubric(config: Config) -> tuple[str, str]:
    """(text, source) of the model's scoring instructions: the stored own
    text (Settings → Interests), else the config's rubric file, else built
    from the interests, else the generic fallback. The stored text wins over
    the file; a missing or empty file falls through to the interests."""
    if config.scout.rubric.strip():
        return config.scout.rubric.strip() + "\n", "custom"
    p = rubric_file_path(config)
    if p is not None:
        try:
            text = p.read_text(encoding="utf-8")
            if text.strip():
                return text, "file"
        except OSError as e:
            log.warning("rubric file %s unreadable (%s); using the interests", p, e)
    themes = config.embeddings.themes
    return rubric_from_themes(themes), ("themes" if themes else "generic")


def adopt_rubric_file(config: Config) -> bool:
    """One-time move at start: when the config names a rubric file that exists
    and has text, and no own text is stored, the file's text becomes the
    stored own text (the settings overlay, as the Settings pages write it).
    The config file is left as it is; the stored text wins from then on, so
    the model is told the same. True when the text was copied."""
    if config.scout.rubric.strip():
        return False
    p = rubric_file_path(config)
    if p is None or not p.is_file():
        return False
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as e:
        log.warning("rubric file %s unreadable (%s)", p, e)
        return False
    if not text.strip():
        return False
    from .settings_store import SettingsStore

    SettingsStore(config).store_raw("scout", {"rubric": text})
    log.info("Interests: the instructions file's text is now your own instructions in Settings → Interests")
    return True


def scout_prompt(config: Config) -> tuple[str | None, str]:
    """(the scoring instruction template or None for the default, source: custom | file | default)."""
    from literaturescout_pipeline.scout import prompts as scout_prompts
    from literaturescout_pipeline.templates import resolve

    text, source = resolve(config.scout.prompt, config.scout.prompt_file, config.source.parent if config.source else None, scout_prompts.INSTRUCTIONS)
    return (None if source == "default" else text), source


def notes_prompt(config: Config) -> tuple[str | None, str]:
    """(the note instruction template or None for the default, source)."""
    from literaturescout_pipeline.notes import prompts as note_prompts
    from literaturescout_pipeline.templates import resolve

    text, source = resolve(config.notes.prompt, config.notes.prompt_file, config.source.parent if config.source else None, note_prompts.INSTRUCTIONS)
    return (None if source == "default" else text), source


def embeddings_mapping(config: Config, overrides: dict | None = None) -> dict:
    """The embeddings settings as the pipeline wants them: Ollama on this
    computer when no server is set (not the language model's server: that may
    be a cloud account or a command-line tool), the models folder."""
    data = {**config.embeddings.model_dump(), "models_dir": config.models_dir}
    data.update({k: v for k, v in (overrides or {}).items() if v is not None})
    if not (data.get("base_url") or "").strip():
        data["base_url"] = OLLAMA_URL
    return data


def scout_context(config: Config, log_fn, limit: int = 0) -> ScoutContext:
    paths = pipeline_settings(config)
    emb = EmbeddingSettings.from_mapping(embeddings_mapping(config))
    rubric, _ = scout_rubric(config)
    return ScoutContext(
        paths=paths,
        fetch=FetchSettings(
            feed_list=config.feed_list_path,
            tracker=config.seen_papers_path,
            contact_email=config.scout.contact_email,
            lookup_timeout=config.scout.lookup_timeout,
            lookup_skip_after=config.scout.lookup_skip_after,
            held_file=held_file(config),
            checks_file=checks_file(config),
        ),
        llm=LLMSettings.from_mapping(config.llm.model_dump()),
        embeddings=emb,
        mode=config.scout.mode,
        rubric=rubric,
        scoring_instructions=scout_prompt(config)[0],
        starting_tags=list(config.scout.starting_tags),
        embeddings_dir=config.embeddings_dir,
        pool_dir=config.pool_dir,
        pool_days=config.scout.pool_days,
        prune_days=config.scout.pool_days,  # run reports and vectors go with the pool
        limit=limit,
        log=log_fn,
    )


def held_file(config: Config) -> Path:
    """The papers the hourly checks set aside for the next Fetch feeds."""
    return config.state_dir / "feeds_held.json"


def checks_file(config: Config) -> Path:
    """Each feed's record for the hourly checks: first read, recent runs, a possible loss."""
    return config.state_dir / "feed_checks.json"


HOURLY = [f"{h:02d}:30" for h in range(24)]  # half past: away from the run times people choose


def check_job(config: Config):
    def run(log_fn) -> int:
        from literaturescout_pipeline.scout import checks

        ctx = scout_context(config, log_fn)
        checks.ensure_state(ctx.fetch.checks_file, ctx.report_dir)
        checks.check_feeds(ctx.fetch, ctx.fetch.held_file, ctx.fetch.checks_file, log=log_fn)
        return 0

    return run


def email_settings(config: Config) -> EmailSettings:
    return EmailSettings.from_mapping(config.email.model_dump())


def active_feeds(config: Config) -> int:
    """Feeds the scout would read: the list's active lines, 0 without a list."""
    from literaturescout_pipeline.scout.fetch import read_feed_urls

    path = config.feed_list_path
    return len(read_feed_urls(path)) if path.is_file() else 0


def waiting_file(config: Config) -> Path:
    """The list of papers waiting for the digest (`daily_batch.json`)."""
    paths = pipeline_settings(config)
    return (paths.staging_dir or paths.state_dir or Path(".")) / "daily_batch.json"


def waiting_count(config: Config) -> int:
    """Papers waiting for the digest; 0 without a list."""
    return len(load_waiting(waiting_file(config)))


def clear_waiting(config: Config) -> None:
    """Digest switched Off: the list goes; turning it on starts from the next fetch."""
    try:
        waiting_file(config).unlink(missing_ok=True)
    except OSError as e:
        log.warning("could not clear the digest's waiting list: %s", e)


def fetch_job(config: Config):
    def run(log_fn) -> int | Outcome:
        if not active_feeds(config):
            # a fresh install: the scheduler's first catch-up run must not fail
            # before the user has added a feed
            log_fn("No feeds yet: add journal feeds in Settings → Feeds. Nothing fetched.")
            return 0
        return fetch_outcome(run_fetch(scout_context(config, log_fn)), feed_names(config))

    return run


def feed_names(config: Config) -> dict[str, str]:
    """Feed URL -> the name Settings → Feeds shows (the user's, else the feed's title)."""
    import json

    try:
        meta = json.loads((config.app_state_dir / "feeds_meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {url: m.get("name") or m.get("last_title") for url, m in meta.items() if isinstance(m, dict) and (m.get("name") or m.get("last_title"))}


def fetch_outcome(report: dict, names: dict[str, str]) -> Outcome:
    """A feed that could not be fetched, or sent no papers: a warning. No feed fetched at all: failed."""
    from .feeds import name_from_url

    feeds = report.get("feeds") or []
    bad = [f for f in feeds if f.get("status") != 200 or f.get("error")]
    if feeds and len(bad) == len(feeds):
        return Outcome(failures=["No feed could be fetched. Check the internet connection."])
    out = Outcome()
    for f in bad:
        url = f.get("url") or ""
        name = names.get(url) or f.get("title") or name_from_url(url)
        err = f.get("error") or f"HTTP {f.get('status')}"
        text = f"{name}: the feed sent no papers." if err == "0 entries" else f"{name}: the feed could not be fetched ({err})."
        out.warnings.append(Warn(text, f"feed:{url}"))
    return out


def digest_job(config: Config):
    def run(log_fn) -> int:
        ctx = scout_context(config, log_fn)
        if config.email.enabled and config.email.daily:
            from datetime import date

            def after(digest_path, day: str) -> dict | None:
                """Send the day's digest; the outcome goes into the run report (None: nothing to send)."""
                settings = email_settings(config)
                try:
                    sent = send_digest(settings, config.digests_dir, end=date.fromisoformat(day), days=1, skip_empty=True, log=log_fn)
                except Exception as e:  # noqa: BLE001 - the digest is written; a failed mail is recorded, not raised
                    log_fn(f"  [!] E-mail not sent: {error_text(e)}")
                    return email_outcome(settings, None, e)
                return email_outcome(settings, sent)

            ctx.on_digest = after
        try:
            return digest_outcome(run_digest(ctx))
        except ScoutAborted:
            return 1

    return run


def digest_outcome(part: dict) -> Outcome:
    """The digest is written: an e-mail not sent, or papers the language model could not screen, are warnings."""
    out = Outcome()
    mail = part.get("email")
    if isinstance(mail, dict) and mail.get("sent") is False:
        out.warnings.append(Warn(f"The digest was written, but the e-mail was not sent: {mail.get('error') or 'no reason given'}", "email"))
    if n := part.get("unscored") or 0:
        papers = "1 paper" if n == 1 else f"{n} papers"
        out.warnings.append(Warn(f"The language model could not screen {papers}. They are listed at the end of the digest.", "unscored"))
    return out


def digest_on(config: Config) -> bool:
    return config.scout.mode != "fetch"


def autocommit_job(config: Config):
    def run(log_fn) -> int:
        if not config.autocommit.enabled:
            log_fn("The Autocommit job is switched off: nothing done.")
            return 0
        try:
            report = run_autocommit(AutocommitSettings.from_mapping(config.autocommit.model_dump()), config.notes_dir, config.digests_dir, log=log_fn)
        except AutocommitError as e:
            log_fn(str(e))
            return 1
        if report.get("error"):
            return 1
        if err := report.get("push_error"):
            return Outcome([Warn(f"The notes were committed, but the push failed ({str(err)[:160]}). The next push sends them.", "push")])
        return 0

    return run


def library_references(config: Config):
    """The library's papers from the app's Zotero copy, to match a note's important
    citations (literaturescout_pipeline/notes/references.py); None without a copy."""
    import json

    from literaturescout_pipeline.notes.references import LibraryPaper, References

    try:
        items = json.loads((config.app_state_dir / "zotero_index.json").read_text(encoding="utf-8"))["items"]
    except (OSError, ValueError, KeyError):
        return None
    import re

    def year(date: str | None) -> str:
        m = re.search(r"\b(1[6-9]|20)\d\d\b", date or "")  # Zotero dates: "2014", "2014-03-01", "March 2014"
        return m.group(0) if m else ""

    papers = [LibraryPaper(citekey=v.get("citekey") or "", title=v.get("title") or "", doi=v.get("doi") or "", year=year(v.get("date"))) for v in items.values()]
    return References(papers) or None


def notes_context(config: Config, log_fn, dry: bool = False, limit: int = 0) -> NotesContext:
    z = config.zotero
    return NotesContext(
        paths=pipeline_settings(config),
        llm=LLMSettings.from_mapping(config.llm.model_dump()),
        notes=NoteSettings(
            **{k: v for k, v in config.notes.model_dump().items() if k in NoteSettings.__dataclass_fields__ and k not in ("instructions", "highlights")},
            highlights=z.highlights_in_note,
            instructions=notes_prompt(config)[0] or "",
            interests=[t.name for t in config.embeddings.themes if t.name],
        ),
        zot=make_client(z.user_id_env, z.api_key_env, log=log_fn, local=z.local_api),
        refs=library_references(config),
        write_tags=z.write_tags,
        write_highlights=z.highlights_on_pdf,
        dry=dry,
        limit=limit,
        log=log_fn,
    )


def notes_job(config: Config):
    """The Paper notes job. A run started on the Papers page passes `keys`
    (the picked papers), `on_item` (their progress) and `on_finish` (called
    with the report, also when the run fails); `rewrite` writes the notes of
    papers that have one again (`keep_edits`: their Key takeaways and tags
    stay), `highlights` is the run's Highlight the PDF box: False keeps the
    passages off the PDF, True puts them there unless Highlights is Off."""

    def run(log_fn, keys: list[str] | None = None, on_item=None, on_finish=None, rewrite: bool = False, highlights: bool | None = None, keep_edits: bool = False) -> Outcome:
        report: dict = {}
        try:
            ctx = notes_context(config, log_fn)
            ctx.keys, ctx.on_item, ctx.rewrite = keys or None, on_item, bool(keys) and rewrite
            ctx.keep_edits = ctx.rewrite and keep_edits
            if highlights is not None:  # Highlight the PDF, this run only (the box shows unless Highlights is Off)
                ctx.write_highlights = highlights and config.zotero.highlights_in_note
            report = run_notes(ctx)
        finally:
            if on_finish is not None:
                on_finish(report)
        return notes_outcome(report, config.zotero.tag_failed, config.notes.max_fails)

    return run


def notes_outcome(report: dict, tag_failed: str, max_fails: int) -> Outcome:
    """Failed: the run stopped (no language model, Zotero not reached), or a
    paper failed `max_fails` times. Warnings: a note that failed and is tried
    again, what Zotero refused, a note the highlights pass could not refresh."""
    out = Outcome(failed=bool(report.get("error")))
    for row in report.get("items", []):
        if row.get("status") != "failed":
            continue
        ck = row.get("citekey") or row.get("key")
        if row.get("gave_up"):
            out.failures.append(f"{ck}: the note failed {row.get('tries', max_fails)} times. The paper is tagged {tag_failed} in Zotero.")
        else:
            err = str(row.get("error") or "no reason given")[:160]
            out.warnings.append(Warn(f"{ck}: the note could not be written ({err}). The next run tries again ({row.get('tries', 1)} of {max_fails} tries)."))
    for w in report.get("writes", []):
        if not w.get("error"):
            continue
        ck = w.get("citekey") or w.get("item")
        err = str(w["error"])[:160].rstrip(".")
        if w.get("action") == "highlights":
            why = err if err.startswith("Zotero refused") else f"the highlights were not added in Zotero ({err})"
            out.warnings.append(Warn(f"{ck}: {why}. The next run tries again.", f"highlights:{w.get('item')}"))
        elif w.get("action") == "tags":
            out.warnings.append(Warn(f"{ck}: Zotero refused the tag change ({err}).", f"tags:{w.get('item')}"))
    for p in report.get("problems", []):
        out.warnings.append(Warn(p["text"], p.get("key")))
    return out


def build_runner(config: Config, now=None) -> JobRunner:
    sched = config.jobs.schedule
    specs = [
        # no feeds yet: the 08:00 slot passes without a run (Run now still says why nothing was fetched)
        JobSpec("fetch", JOB_LABELS["fetch"], fetch_job(config), config.logs.fetch, list(sched.get("fetch", [])), ready=lambda: bool(active_feeds(config))),
        # every hour between runs: new and busy feeds; never beside Fetch feeds (they share the set-aside list)
        JobSpec("check", "Check busy feeds", check_job(config), "check.log", HOURLY if config.jobs.check_hourly else [],
                ready=lambda: bool(active_feeds(config)), not_with=("fetch",), keep_lines=400, hidden=True),
        JobSpec("digest", JOB_LABELS["digest"], digest_job(config) if digest_on(config) else None, config.logs.digest, [], after="fetch"),
        JobSpec("papernotes", JOB_LABELS["papernotes"], notes_job(config) if config.notes.enabled else None, config.logs.papernotes, list(sched.get("papernotes", []))),
        JobSpec("autocommit", JOB_LABELS["autocommit"], autocommit_job(config) if config.autocommit.enabled else None, config.logs.autocommit, list(sched.get("autocommit", []))),
    ]
    state_file = config.app_state_dir / "jobs_state.json"
    rename_state(state_file, {"scout": "fetch"})  # the combined job of before 2026-11-18
    kw = {"now": now} if now else {}
    return JobRunner(specs, config.logs_dir, state_file, catch_up=config.jobs.catch_up, **kw)
