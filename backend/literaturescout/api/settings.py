"""/api/settings: the Settings pages.

Reads and updates the editable sections through `SettingsStore`; the
language-model and embeddings pages get their Test / List / key store /
Download / Preview actions here. No endpoint returns a key.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from literaturescout_pipeline.autocommit import (
    AutocommitError,
    AutocommitSettings,
    git_available,
    resolve,
    run_autocommit,
)
from literaturescout_pipeline.email import PRESETS as EMAIL_PRESETS
from literaturescout_pipeline.email import (
    EmailError,
    EmailSettings,
    error_text,
    preview,
    send_digest,
    send_test,
)
from literaturescout_pipeline.embeddings import INTEREST_EXAMPLES
from literaturescout_pipeline.embeddings import (
    EmbedderError,
    EmbeddingSettings,
    Theme,
    make_embedder,
    rank_pool,
)
from literaturescout_pipeline.embeddings import models as model_store
from literaturescout_pipeline.embeddings import store as embed_store
from literaturescout_pipeline.embeddings.base import dot, normalise
from literaturescout_pipeline.embeddings.local import available as local_available
from literaturescout_pipeline.embeddings.settings import PRESETS as EMBED_PRESETS
from literaturescout_pipeline.llm import PRESETS as LLM_PRESETS
from literaturescout_pipeline.llm import LLMError, LLMSettings, make_llm
from literaturescout_pipeline.llm.cli_adapter import MODEL_LISTS, TEMPLATES
from literaturescout_pipeline.llm.keys import KeyStoreUnavailable, key_source, remove_key, store_key
from literaturescout_pipeline.llm.settings import CLI_NAMES
from literaturescout_pipeline.llm.settings import NAMES as PROVIDER_NAMES
from literaturescout_pipeline.scout.prompts import TEST_PROMPT

from ..config import APP_NAME, AUTOCOMMIT_DEFAULT_TIME, PAPERNOTES_DEFAULT_TIME
from ..services.settings_store import SECTIONS, SettingsError, SettingsStore
from ..services import setup_state

log = logging.getLogger(__name__)
router = APIRouter(prefix="/settings")

TEST_TIMEOUT = 180


def _store(request: Request) -> SettingsStore:
    svc = getattr(request.app.state, "settings", None)
    if svc is None:
        svc = SettingsStore(request.app.state.config)
        request.app.state.settings = svc
    return svc


# ---- sections -------------------------------------------------------------
@router.get("")
async def get_settings(request: Request):
    return _store(request).effective()


@router.put("/{section}")
async def put_section(section: str, patch: dict[str, Any], request: Request):
    store = _store(request)
    if section not in SECTIONS:
        raise HTTPException(404, f"Unknown settings section {section}")
    was_on = _is_on(request, section)
    try:
        new = store.update(section, patch)
    except SettingsError as e:
        raise HTTPException(422, str(e)) from e
    _after_update(request, section)
    if section in DEFAULT_TIMES and new.enabled and not was_on:
        _default_time(request, store, section)
    return new.model_dump(mode="json")


# A job switched on from its settings section, and the time it gets when it has none
DEFAULT_TIMES = {"notes": ("papernotes", PAPERNOTES_DEFAULT_TIME), "autocommit": ("autocommit", AUTOCOMMIT_DEFAULT_TIME)}


def _is_on(request: Request, section: str) -> bool:
    return bool(getattr(getattr(request.app.state.config, section, None), "enabled", False))


def _default_time(request: Request, store: SettingsStore, section: str) -> None:
    """Paper notes or Autocommit just switched on: give the job a run time if
    it has never had one, so it doesn't wait for a time nobody set. A schedule
    that names the job, even with no times, was set on Jobs and is kept."""
    job, time_ = DEFAULT_TIMES[section]
    cfg = request.app.state.config
    if job in cfg.jobs.schedule:
        return
    store.update("jobs", {"schedule": {**cfg.jobs.schedule, job: [time_]}})
    _after_update(request, "jobs")


@router.delete("/{section}")
async def reset_section(section: str, request: Request, keys: str | None = None):
    store = _store(request)
    if section not in SECTIONS:
        raise HTTPException(404, f"Unknown settings section {section}")
    was_on = _is_on(request, section)
    try:
        new = store.reset(section, keys.split(",") if keys else None)
    except SettingsError as e:
        raise HTTPException(422, str(e)) from e
    _after_update(request, section)
    if section in DEFAULT_TIMES and new.enabled and not was_on:
        _default_time(request, store, section)
    return new.model_dump(mode="json")


class Welcome(BaseModel):
    digest: str  # fetch (off) | embeddings (Ranked) | model (Screened)
    notes: bool


@router.post("/welcome")
async def welcome(body: Welcome, request: Request):
    """The first-open welcome: which parts to use, applied like the switches on
    Settings → General. Answered once; closing it sends the current choice."""
    store = _store(request)
    was_on = _is_on(request, "notes")
    try:
        store.update("scout", {"mode": body.digest})
        _after_update(request, "scout")
        new = store.update("notes", {"enabled": body.notes})
        _after_update(request, "notes")
    except SettingsError as e:
        raise HTTPException(422, str(e)) from e
    if new.enabled and not was_on:
        _default_time(request, store, "notes")
    setup_state.update(request.app.state.config, welcomed=True)
    return {"digest": body.digest, "notes": body.notes}


def _job_runner(request: Request):
    """The in-app JobRunner when the app runs the jobs itself, else None."""
    sched = getattr(request.app.state, "scheduler", None)
    runner = getattr(sched, "runner", None)
    return runner if hasattr(runner, "specs") else None


def _after_update(request: Request, section: str) -> None:
    """Apply what can be applied without a restart."""
    cfg = request.app.state.config
    if section == "notes":
        # folder or mode changed: the cached services rebuild from the config on the next request
        for name in ("notes", "papers", "digests", "feeds"):
            if hasattr(request.app.state, name):
                delattr(request.app.state, name)
        # paper notes on or off: the paper-notes job joins or leaves the running scheduler
        runner = _job_runner(request)
        if runner is not None and "papernotes" in runner.specs:
            from ..services.pipeline_jobs import notes_job

            runner.specs["papernotes"].run = notes_job(cfg) if cfg.notes.enabled else None
    if section == "jobs":
        runner = _job_runner(request)
        if runner is not None:
            for key, spec in runner.specs.items():
                if spec.after:
                    continue  # the digest has no time of its own
                if key in cfg.jobs.schedule or key in ("fetch", "papernotes", "autocommit"):
                    spec.times = list(cfg.jobs.schedule.get(key, []))
            runner.catch_up = cfg.jobs.catch_up
            if "check" in runner.specs:
                from ..services.pipeline_jobs import HOURLY

                runner.specs["check"].times = list(HOURLY) if cfg.jobs.check_hourly else []
    if section == "scout":
        # Digest Off / Ranked / Screened: the Digest job joins or leaves the running scheduler;
        # Off clears the papers waiting for it (turning it on starts from the next fetch)
        from ..services.pipeline_jobs import clear_waiting, digest_job, digest_on

        runner = _job_runner(request)
        if runner is not None and "digest" in runner.specs:
            runner.specs["digest"].run = digest_job(cfg) if digest_on(cfg) else None
        if not digest_on(cfg):
            clear_waiting(cfg)
    if section == "zotero":
        from literaturescout_pipeline.categories import set_highlight_tag

        set_highlight_tag(cfg.zotero.highlight_tag)
    if section == "autocommit":
        # switch the optional job on or off in the running scheduler (the daily mail rides on the digest run)
        runner = _job_runner(request)
        if runner is not None and "autocommit" in runner.specs:
            from ..services.pipeline_jobs import autocommit_job

            runner.specs["autocommit"].run = autocommit_job(cfg) if cfg.autocommit.enabled else None


# ---- interests --------------------------------------------------------------
class PromptPreviewBody(BaseModel):
    kind: str  # scoring | notes
    text: str | None = None  # the on-screen template while editing; None = the saved one


def _prompt_info(default: str, text: str | None, source: str, system: str, schema: dict, fixed_extra: str = "") -> dict:
    import difflib
    import json

    from literaturescout_pipeline.templates import placeholders

    effective = text or default
    diff = "" if source == "default" else "".join(difflib.unified_diff(default.splitlines(keepends=True), effective.splitlines(keepends=True), fromfile="default", tofile=source, n=1))
    changed = sum(1 for line in diff.splitlines() if line[:1] in "+-" and not line.startswith(("+++", "---")))
    return {
        "source": source,
        "text": effective,
        "default": default,
        "placeholders": placeholders(default),
        "diff": diff,
        "changed_lines": changed,
        "fixed": f"Opening line:\n{system}\n\nAnswer format (JSON schema):\n{json.dumps(schema, indent=1)}{fixed_extra}",
    }


@router.get("/prompts")
async def prompts_view(request: Request):
    """The two instruction templates as they stand: source, text, default, placeholders, the fixed layer."""
    from literaturescout_pipeline.notes import prompts as note_prompts
    from literaturescout_pipeline.scout import prompts as scout_prompts

    from ..services import tag_merge
    from ..services.pipeline_jobs import notes_prompt, scout_prompt

    cfg = request.app.state.config
    s_text, s_src = scout_prompt(cfg)
    n_text, n_src = notes_prompt(cfg)
    t_text, t_src = tag_merge.merge_prompt(cfg)
    return {
        "scoring": _prompt_info(scout_prompts.INSTRUCTIONS, s_text, s_src, scout_prompts.SYSTEM, scout_prompts.SCORING_SCHEMA),
        "notes": _prompt_info(note_prompts.INSTRUCTIONS, n_text, n_src, note_prompts.system_for([t.name for t in cfg.embeddings.themes]), note_prompts.NOTE_SCHEMA, "\n\nPassages request (fixed):\n" + note_prompts.PASSAGES_INSTRUCTIONS),
        "tags": _prompt_info(tag_merge.INSTRUCTIONS, t_text, t_src, tag_merge.SYSTEM, tag_merge.SCHEMA),
    }


@router.post("/prompts/preview")
async def prompts_preview(body: PromptPreviewBody, request: Request):
    """The prompt as the model would receive it: the scoring one with the latest stored day's
    first papers (or a sample paper), the note one with the real concept and topic lists and a
    stand-in for the paper. Uses the on-screen text when given, else the saved one."""
    import json

    from literaturescout_pipeline.templates import check

    from ..services.pipeline_jobs import notes_prompt, scout_prompt, scout_rubric

    cfg = request.app.state.config
    if body.kind == "scoring":
        from literaturescout_pipeline.scout import prompts as scout_prompts
        from literaturescout_pipeline.scout.scoring import build_prompt

        tpl = body.text or scout_prompt(cfg)[0] or scout_prompts.INSTRUCTIONS
        why = check(tpl, scout_prompts.INSTRUCTIONS)
        if why:
            raise HTTPException(422, f"Screening prompt: {why}")
        loaded = embed_store.load(cfg.embeddings_dir, "latest")
        papers = [p for p in ((loaded[0].get("papers") if loaded else None) or [])][:3]
        if not papers:
            papers = [{"title": "An example paper", "journal": "Journal of Examples", "abstract": "(a sample abstract: the stored days hold the real ones)", "abstract_status": "ok"}]
        rubric, _ = scout_rubric(cfg)
        tags = scout_prompts.digest_tags(cfg.digests_dir) or cfg.scout.starting_tags
        return {"text": build_prompt(papers, rubric, tpl, tags), "system": scout_prompts.SYSTEM, "n": len(papers)}
    if body.kind == "notes":
        from literaturescout_pipeline.notes import prompts as note_prompts
        from literaturescout_pipeline.notes.writer import existing_concepts, topics_for_prompt

        tpl = body.text or notes_prompt(cfg)[0] or note_prompts.INSTRUCTIONS
        why = check(tpl, note_prompts.INSTRUCTIONS)
        if why:
            raise HTTPException(422, f"Note prompt: {why}")
        try:
            concepts = ", ".join(existing_concepts(cfg.notes_dir, 200)) or "(no notes yet)"
            topics = topics_for_prompt(cfg.notes_dir, 150)
        except Exception:  # noqa: BLE001 - a missing notes folder is not an error here
            concepts, topics = "(no notes yet)", ""
        metadata = json.dumps({"title": "(the paper's title from Zotero)", "authors": ["(authors)"], "year": "(year)", "journal": "(journal)", "doi": "(doi)"}, ensure_ascii=False)
        text = tpl.format(metadata=metadata, concepts=concepts, topics=topics, paper="[page 1]\n(the paper's text, up to the token budget on the Zotero page)")
        return {"text": text, "system": note_prompts.system_for([t.name for t in cfg.embeddings.themes]), "n": 1}
    if body.kind == "tags":
        from ..services import tag_merge
        from . import status as status_api

        tpl = body.text or tag_merge.merge_prompt(cfg)[0] or tag_merge.INSTRUCTIONS
        why = check(tpl, tag_merge.INSTRUCTIONS)
        if why:
            raise HTTPException(422, f"Tag merge prompt: {why}")
        lines, n = tag_merge.tag_lines(status_api._notes(request).all())
        shown = lines[:40] + ([f"... and {len(lines) - 40} more"] if len(lines) > 40 else [])
        return {"text": tag_merge.build_prompt(shown, n, tpl, total=len(lines)), "system": tag_merge.SYSTEM, "n": len(lines)}  # one call's shape; a large vocabulary is decided in slices
    raise HTTPException(422, "kind must be scoring, notes or tags")


@router.get("/scout/rubric")
async def scout_rubric_view(request: Request):
    """The scoring instructions the model would receive now, where they come from,
    the text made from the interests (where own instructions start), and the tags
    the user's own digests use (when there are any, the starting tags are not used)."""
    from literaturescout_pipeline.scout.prompts import digest_tags, rubric_from_themes

    from ..services.pipeline_jobs import scout_rubric

    cfg = request.app.state.config
    text, source = scout_rubric(cfg)
    return {"text": text, "source": source, "from_interests": rubric_from_themes(cfg.embeddings.themes), "digest_tags": digest_tags(cfg.digests_dir)}


# ---- language model ---------------------------------------------------------
def _llm_settings(request: Request, overrides: dict[str, Any] | None = None) -> LLMSettings:
    data = request.app.state.config.llm.model_dump()
    data.update({k: v for k, v in (overrides or {}).items() if v is not None})
    try:
        return LLMSettings.from_mapping(data)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


class LLMTestResult(BaseModel):
    ok: bool
    label: str
    reply: str | None = None
    model: str | None = None
    seconds: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    error: str | None = None


@router.get("/llm/options")
async def llm_options():
    return {
        "presets": _named(LLM_PRESETS),
        "cli_commands": {k: {"template": v, "models": MODEL_LISTS.get(k, []), "name": CLI_NAMES.get(k, k)} for k, v in TEMPLATES.items()},
        "modes": ["local", "api", "cli"],
        "json_modes": ["auto", "schema", "prompt"],
    }


@router.post("/llm/test", response_model=LLMTestResult)
async def llm_test(request: Request, overrides: dict[str, Any] | None = None):
    s = _llm_settings(request, overrides)
    s.timeout_seconds = min(s.timeout_seconds, TEST_TIMEOUT)

    def run() -> LLMTestResult:
        try:
            llm = make_llm(s)
        except LLMError as e:  # a custom command without a template
            return LLMTestResult(ok=False, label=CLI_NAMES.get(s.command, "Custom command") if s.mode == "cli" else s.provider, error=str(e))
        try:
            r = llm.complete("You are a terse assistant.", TEST_PROMPT)
        except LLMError as e:
            return LLMTestResult(ok=False, label=llm.label, error=str(e))
        return LLMTestResult(ok=True, label=llm.label, reply=r.text[:500], model=r.model, seconds=r.seconds, prompt_tokens=r.prompt_tokens, completion_tokens=r.completion_tokens)

    result = await asyncio.to_thread(run)
    if result.ok:  # Home ticks the model once these settings have answered
        setup_state.update(request.app.state.config, llm_tested=setup_state.llm_fingerprint(s))
    return result


@router.post("/llm/models")
async def llm_models(request: Request, overrides: dict[str, Any] | None = None):
    s = _llm_settings(request, overrides)

    def run() -> dict:
        try:
            llm = make_llm(s)
        except LLMError as e:
            return {"ok": False, "label": s.provider, "models": [], "error": str(e)}
        try:
            return {"ok": True, "label": llm.label, "models": llm.list_models()}
        except LLMError as e:
            return {"ok": False, "label": llm.label, "models": [], "error": str(e)}

    return await asyncio.to_thread(run)


def _named(presets: dict[str, dict]) -> dict[str, dict]:
    """The presets with their proper names, for the Provider lists."""
    return {k: {**v, "name": PROVIDER_NAMES.get(k, k)} for k, v in presets.items()}


class KeyStatus(BaseModel):
    found: bool
    source: str
    env_name: str
    provider: str
    description: str
    store_available: bool


def _key_status(s: LLMSettings) -> KeyStatus:
    src = key_source(s.api_key_env, s.provider)
    try:
        from literaturescout_pipeline.llm.keys import _keyring

        _keyring()
        store_ok = True
    except KeyStoreUnavailable:
        store_ok = False
    return KeyStatus(found=src.found, source=src.source, env_name=src.env_name, provider=src.provider, description=src.describe(), store_available=store_ok)


@router.get("/llm/key", response_model=KeyStatus)
async def llm_key_status(request: Request, provider: str | None = None, api_key_env: str | None = None):
    s = _llm_settings(request)
    if api_key_env:
        s.api_key_env = api_key_env
    if provider:
        return _key_status(_with_provider(s, provider))
    return _key_status(s)


class KeyBody(BaseModel):
    key: str
    provider: str | None = None


@router.put("/llm/key", response_model=KeyStatus)
async def llm_key_set(body: KeyBody, request: Request):
    """Store a key in the OS credential store. One POST over loopback; the
    key is never written to a file, logged, or returned."""
    s = _llm_settings(request)
    provider = body.provider or s.provider
    try:
        store_key(provider, body.key)
    except KeyStoreUnavailable as e:
        raise HTTPException(503, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return _key_status(_with_provider(s, provider))


@router.delete("/llm/key", response_model=KeyStatus)
async def llm_key_remove(request: Request, provider: str | None = None):
    s = _llm_settings(request)
    provider = provider or s.provider
    try:
        remove_key(provider)
    except KeyStoreUnavailable as e:
        raise HTTPException(503, str(e)) from e
    return _key_status(_with_provider(s, provider))


def _with_provider(s: LLMSettings, provider: str) -> LLMSettings:
    # the provider id is the host of base_url; a bare host is accepted as-is
    s2 = LLMSettings.from_mapping(s.__dict__)
    s2.base_url = provider if "://" in provider else f"https://{provider}"
    # a key belongs to a server: in command-line mode `provider` would name the command instead
    s2.mode = "api"
    return s2


# ---- embeddings -------------------------------------------------------------
def _embed_settings(request: Request, overrides: dict[str, Any] | None = None) -> EmbeddingSettings:
    cfg = request.app.state.config
    from ..services.pipeline_jobs import embeddings_mapping

    data = embeddings_mapping(cfg)
    data.update({k: v for k, v in (overrides or {}).items() if v is not None})
    data["models_dir"] = cfg.models_dir
    try:
        return EmbeddingSettings.from_mapping(data)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.get("/embeddings/options")
async def embeddings_options(request: Request):
    cfg = request.app.state.config
    return {
        "catalogue": model_store.catalogue(cfg.models_dir),
        "installed": [{"repo_id": m.repo_id, "size_mb": m.size_mb, "curated": m.curated is not None} for m in model_store.installed(cfg.models_dir)],
        "local_available": local_available(),
        "models_dir": str(cfg.models_dir),
        "interest_examples": INTEREST_EXAMPLES,
        "modes": ["off", "local", "endpoint"],
        "presets": _named(EMBED_PRESETS),
        "stored_days": embed_store.days(cfg.embeddings_dir),
    }


class EmbedTestResult(BaseModel):
    ok: bool
    label: str
    dim: int | None = None
    seconds: float | None = None
    similarity_ants: float | None = None
    similarity_cake: float | None = None
    error: str | None = None


@router.post("/embeddings/test", response_model=EmbedTestResult)
async def embeddings_test(request: Request, overrides: dict[str, Any] | None = None):
    s = _embed_settings(request, overrides)
    if s.mode == "off":
        return EmbedTestResult(ok=False, label="off", error="The ranking model is not set up: choose where it runs.")

    def run() -> EmbedTestResult:
        emb = make_embedder(s)
        t0 = time.monotonic()
        try:
            docs = emb.embed(["Ant colonies allocate workers to tasks.", "A recipe for lemon cake."], kind="document")
            q = normalise(emb.embed(["division of labour in social insects"], kind="query")[0])
        except EmbedderError as e:
            return EmbedTestResult(ok=False, label=emb.label, error=str(e))
        sims = [dot(q, normalise(v)) for v in docs]
        return EmbedTestResult(ok=True, label=emb.label, dim=len(docs[0]), seconds=round(time.monotonic() - t0, 2), similarity_ants=round(sims[0], 3), similarity_cake=round(sims[1], 3))

    return await asyncio.to_thread(run)


# -- download manager (one download at a time, polled by the page) --
class DownloadState(BaseModel):
    repo_id: str | None = None
    running: bool = False
    done: bool = False
    error: str | None = None
    lines: list[str] = []
    started: str | None = None


def _downloads(request: Request) -> DownloadState:
    st = getattr(request.app.state, "embed_download", None)
    if st is None:
        st = DownloadState()
        request.app.state.embed_download = st
    return st


@router.get("/embeddings/download", response_model=DownloadState)
async def download_status(request: Request):
    return _downloads(request)


class DownloadBody(BaseModel):
    repo_id: str


@router.post("/embeddings/download", response_model=DownloadState)
async def download_start(body: DownloadBody, request: Request):
    st = _downloads(request)
    if st.running:
        raise HTTPException(409, f"A download is already running ({st.repo_id}).")
    cfg = request.app.state.config
    repo_id = body.repo_id.strip()
    if "/" not in repo_id:
        raise HTTPException(422, "Give a Hugging Face id like BAAI/bge-small-en-v1.5")
    st.repo_id, st.running, st.done, st.error, st.lines = repo_id, True, False, None, []
    st.started = time.strftime("%Y-%m-%dT%H:%M:%S")

    def work() -> None:
        try:
            model_store.download(cfg.models_dir, repo_id, progress=lambda m: st.lines.append(m))
            st.done = True
        except Exception as e:  # noqa: BLE001 - shown on the page
            st.error = str(e)[:300]
        finally:
            st.running = False

    threading.Thread(target=work, name="embed-download", daemon=True).start()
    return st


@router.delete("/embeddings/models/{repo_id:path}")
async def remove_model(repo_id: str, request: Request):
    cfg = request.app.state.config
    removed = model_store.remove(cfg.models_dir, repo_id)
    return {"removed": removed, "catalogue": model_store.catalogue(cfg.models_dir)}


# -- preview: re-rank the stored pool with edited themes --
class PreviewBody(BaseModel):
    themes: list[dict] | None = None
    top_n: int | None = None
    date: str | None = None  # a stored day; default latest
    overrides: dict[str, Any] | None = None  # mode / model / base_url for the embedder


@router.post("/embeddings/preview")
async def embeddings_preview(body: PreviewBody, request: Request):
    cfg = request.app.state.config
    s = _embed_settings(request, body.overrides)
    themes = [Theme.from_mapping(t) for t in body.themes] if body.themes is not None else s.themes
    themes = [t for t in themes if t.text]
    if not themes:
        raise HTTPException(422, "No interests to rank against.")
    if s.mode == "off":
        raise HTTPException(422, "The ranking model is not set up: choose where it runs (On this computer or Cloud account) to preview.")
    loaded = embed_store.load(cfg.embeddings_dir, body.date or "latest")
    if loaded is None:
        raise HTTPException(404, "No day to preview yet: days appear here after the digest has run.")
    meta, vecs = loaded
    pool = meta["papers"]
    top_n = body.top_n or s.top_n

    def run() -> dict:
        emb = make_embedder(s)
        try:
            ranking, _ = rank_pool(emb, pool, themes, top_n, audit_sample=0, protect_title_only=s.protect_title_only, paper_vecs=vecs)
        except EmbedderError as e:
            raise HTTPException(502, str(e)) from e
        kept, cut = set(ranking.kept), set(ranking.cut)
        near = set(ranking.near_misses())
        rows = []
        for f in sorted(ranking.fits, key=lambda f: -f.score):
            p = pool[f.index]
            rows.append(
                {
                    "title": p.get("title"),
                    "journal": p.get("journal"),
                    "doi": p.get("doi"),
                    "title_only": f.title_only,
                    "score": round(f.score, 4),
                    "best_theme": themes[f.best_theme].name,
                    "fits": {t.name: round(x, 4) for t, x in zip(themes, f.sims, strict=False)},
                    "kept": f.index in kept,
                    "protected": f.index in ranking.protected,
                    "near_miss": f.index in near,
                }
            )
        scatter = _scatter(cfg, meta["date"])
        return {
            "date": meta["date"],
            "stored_model": meta.get("model"),
            "embedder": emb.label,
            "model_mismatch": bool(meta.get("model")) and meta.get("model") != emb.label,
            "pool": len(pool),
            "top_n": top_n,
            "kept": len(kept),
            "cut": len(cut),
            "cutoff": ranking.cutoff,
            "themes": [{"name": t.name, "weight": t.weight} for t in themes],
            "rows": rows,
            "histogram": ranking.histogram(20),
            "scatter": scatter,
        }

    return await asyncio.to_thread(run)


def _scatter(cfg, day: str) -> dict:
    """Embed score against model score from that day's sidecar, when it exists."""
    side = cfg.digests_dir / f"Daily_Digest_{day}.json"
    if not side.is_file():
        return {"points": [], "misses": None}
    try:
        import json

        data = json.loads(side.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"points": [], "misses": None}
    pts = [
        {"title": p.get("title"), "embed_score": p.get("embed_score"), "score": p.get("score"), "bucket": p.get("bucket")}
        for p in data.get("papers", [])
        if p.get("embed_score") is not None and p.get("score") is not None
    ]
    pf = data.get("prefilter") or {}
    return {"points": pts, "misses": pf.get("misses"), "audit": pf.get("audit", []), "model": data.get("model")}


# ---- credential store, any provider -------------------------------------------
@router.get("/keys/{provider:path}", response_model=KeyStatus)
async def key_status(provider: str, env: str = ""):
    """Where a secret for `provider` would come from (env var `env` first, then the store). Never the value."""
    src = key_source(env, provider)
    try:
        from literaturescout_pipeline.llm.keys import _keyring

        _keyring()
        store_ok = True
    except KeyStoreUnavailable:
        store_ok = False
    return KeyStatus(found=src.found, source=src.source, env_name=env, provider=provider, description=src.describe(), store_available=store_ok)


@router.put("/keys/{provider:path}", response_model=KeyStatus)
async def key_set(provider: str, body: KeyBody, env: str = ""):
    try:
        store_key(provider, body.key)
    except KeyStoreUnavailable as e:
        raise HTTPException(503, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return await key_status(provider, env)


@router.delete("/keys/{provider:path}", response_model=KeyStatus)
async def key_delete(provider: str, env: str = ""):
    try:
        remove_key(provider)
    except KeyStoreUnavailable as e:
        raise HTTPException(503, str(e)) from e
    return await key_status(provider, env)


# ---- e-mail --------------------------------------------------------------------
def _email_settings(request: Request, overrides: dict[str, Any] | None = None) -> EmailSettings:
    data = request.app.state.config.email.model_dump()
    data.update({k: v for k, v in (overrides or {}).items() if v is not None})
    try:
        return EmailSettings.from_mapping(data)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.get("/email/options")
async def email_options(request: Request):
    s = _email_settings(request)
    src = s.password_status()
    return {
        "presets": EMAIL_PRESETS,
        "missing": s.missing(),
        "password": {"found": src.found, "source": src.source, "env_name": s.password_env, "provider": s.key_provider, "description": src.describe()},
    }


@router.post("/email/test")
async def email_test(request: Request, overrides: dict[str, Any] | None = None):
    s = _email_settings(request, overrides)

    def run() -> dict:
        try:
            to = send_test(s)
            return {"ok": True, "to": to}
        except EmailError as e:
            return {"ok": False, "error": str(e)}

    return await asyncio.to_thread(run)


@router.post("/email/send-latest")
async def email_send_latest(request: Request):
    """Send the latest digest now: the nightly mail's call for that day, same
    recipients and settings. 409 when e-mail is off or the digest has no
    papers, 404 without a digest, 502 when sending failed."""
    from literaturescout_pipeline.digest_render import latest_day

    cfg = request.app.state.config
    s = _email_settings(request)
    if not s.enabled:
        raise HTTPException(409, "E-mail is off.")
    day = latest_day(cfg.digests_dir)
    if day is None:
        raise HTTPException(404, "No digest to send yet.")

    def run() -> dict | None:
        return send_digest(s, cfg.digests_dir, end=day, days=1, skip_empty=True, log=lambda line: log.info("send again: %s", line))

    try:
        built = await asyncio.to_thread(run)
    except (EmailError, OSError) as e:  # OSError: the digest file could not be read
        raise HTTPException(502, error_text(e)) from e
    if built is None:
        raise HTTPException(409, "The latest digest has no papers to send.")
    return {"sent": True, "recipients": len(s.to), "day": day.isoformat()}


@router.get("/email/preview")
async def email_preview(request: Request, days: int = 1, end: str | None = None):
    from datetime import date

    cfg = request.app.state.config
    try:
        built = preview(cfg.digests_dir, date.fromisoformat(end) if end else None, max(1, min(days, 31)), cfg.email.name if hasattr(cfg.email, "name") else APP_NAME)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e
    return {k: built[k] for k in ("kind", "subject", "text", "html", "summary", "n_files") if k in built} | {"start": str(built["start"]), "end": str(built["end"]), "keep": len(built["keep"]), "maybe": len(built["maybe"])}


# ---- autocommit ----------------------------------------------------------------
@router.get("/autocommit/status")
async def autocommit_status(request: Request):
    cfg = request.app.state.config
    s = AutocommitSettings.from_mapping(cfg.autocommit.model_dump())
    out: dict[str, Any] = {"git": git_available(), "enabled": s.enabled}
    try:
        root, paths = await asyncio.to_thread(resolve, s, cfg.notes_dir, cfg.digests_dir)
        out.update(repo=str(root), paths=paths)
    except AutocommitError as e:
        out["error"] = str(e)
    return out


@router.post("/autocommit/dry-run")
async def autocommit_dry_run(request: Request):
    cfg = request.app.state.config
    s = AutocommitSettings.from_mapping(cfg.autocommit.model_dump())
    lines: list[str] = []
    try:
        report = await asyncio.to_thread(run_autocommit, s, cfg.notes_dir, cfg.digests_dir, lines.append, True)
    except AutocommitError as e:
        raise HTTPException(422, str(e)) from e
    return {"status": report.get("status", ""), "repo": report.get("repo"), "paths": report.get("paths"), "lines": lines}


# ---- Settings → Notes folder ------------------------------------------------------


class NotesFolderBody(BaseModel):
    path: str | None = None  # empty: in the app
    notes: str = "Papers"
    digests: str = "Digests"
    move: bool = True


def _folder_plan(request: Request, body: NotesFolderBody):
    from ..services.notes_folder import FolderError, check

    try:
        return check(request.app.state.config, body.path, body.notes, body.digests, body.move)
    except FolderError as e:
        raise HTTPException(422, str(e)) from e


@router.post("/notes-folder/check")
async def notes_folder_check(body: NotesFolderBody, request: Request):
    """What a change of the notes folder would do (file counts, problems). Touches nothing."""
    plan = await asyncio.to_thread(_folder_plan, request, body)
    return plan.summary()


@router.post("/notes-folder")
async def notes_folder_apply(body: NotesFolderBody, request: Request):
    """Move the notes and digests (or point at what is there), store the
    folders, restart. Refused while a job runs; holds new runs meanwhile."""
    from ..services.notes_folder import FolderError, apply

    plan = await asyncio.to_thread(_folder_plan, request, body)
    if plan.problems:
        raise HTTPException(422, plan.problems[0])
    runner = _job_runner(request)
    if runner is not None:
        busy = runner.hold("the notes folder is being moved")
        if busy is not None:
            from ..services.logs import JOB_LABELS

            label = JOB_LABELS.get(busy, busy)
            raise HTTPException(409, f"{label} is running. Change the folder once it has finished.")
    try:
        notes = await asyncio.to_thread(apply, request.app.state.config, plan, runner)
    except FolderError as e:
        if runner is not None:
            runner.release()
        raise HTTPException(422, str(e)) from e
    ctl = getattr(request.app.state, "control", None)
    if ctl is not None:
        ctl.request("restart")  # services hold the old paths; jobs stay held until then
    elif runner is not None:
        runner.release()
    return {"ok": True, "restarting": ctl is not None, "notes": notes, **plan.summary()}
