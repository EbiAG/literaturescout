"""
Command line for trying the pipeline without the app (including a dry run
that scores a saved batch).

    python -m literaturescout_pipeline llm test            one-line prompt: reply, latency, tokens
    python -m literaturescout_pipeline llm models          what the backend offers
    python -m literaturescout_pipeline llm key status      where the API key would come from
    python -m literaturescout_pipeline llm key set         store a key (typed, never an argument)
    python -m literaturescout_pipeline llm key remove
    python -m literaturescout_pipeline score-batch daily_batch.json --out digest.md
    python -m literaturescout_pipeline score-batch --from-digest Daily_Digest_2026-10-21.md --limit 6

Settings come from the `[llm]` table of the app config (LITERATURESCOUT_APP_CONFIG
or --config), then flags. Nothing here writes outside --out.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tomllib
from datetime import date
from pathlib import Path

from .embeddings import EmbedderError, EmbeddingSettings, make_embedder, rank_pool
from .llm import LLMError, LLMSettings, make_llm
from .llm.keys import KeyStoreUnavailable, key_source, remove_key, store_key
from .scout import prompts, render_digest, score_papers


def _config_from_env():
    """LITERATURESCOUT_APP_CONFIG."""
    for name in ("LITERATURESCOUT_APP_CONFIG",):
        if os.environ.get(name):
            return Path(os.environ[name])
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m literaturescout_pipeline", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, help="app config.toml (default: LITERATURESCOUT_APP_CONFIG)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    llm_p = sub.add_parser("llm", help="language model access")
    llm_sub = llm_p.add_subparsers(dest="llm_cmd", required=True)
    _llm_flags(llm_sub.add_parser("test", help="send a one-line prompt"))
    _llm_flags(llm_sub.add_parser("models", help="list the backend's models"))
    key_p = llm_sub.add_parser("key", help="API key in the credential store")
    _llm_flags(key_p)
    key_p.add_argument("action", choices=["status", "set", "remove"])
    key_p.add_argument("--provider", help="credential entry name (default: host of base_url)")

    sb = sub.add_parser("score-batch", help="score a saved batch and write a digest")
    _llm_flags(sb)
    sb.add_argument("batch", nargs="?", type=Path, help="daily_batch.json (list of papers)")
    sb.add_argument("--from-digest", type=Path, help="build the batch from an existing digest instead")
    sb.add_argument("--limit", type=int, default=0, help="score only the first N papers")
    sb.add_argument("--out", type=Path, help="write the digest here (default: print)")
    sb.add_argument("--date", default=date.today().isoformat())
    sb.add_argument("--rubric", type=Path, help="text file replacing the default rubric")
    sb.add_argument("--max-batch", type=int, default=0, help="papers per call (default: by context_tokens)")
    sb.add_argument("--json", action="store_true", help="also print the scores as JSON lines")

    em = sub.add_parser("embed", help="the embedding prefilter")
    em_sub = em.add_subparsers(dest="embed_cmd", required=True)
    for name, help_ in (("test", "embed two sentences and report time and dimension"), ("models", "curated and installed models"), ("rank", "rank a saved pool with the themes")):
        p = em_sub.add_parser(name, help=help_)
        _embed_flags(p)
        if name == "rank":
            p.add_argument("pool", nargs="?", type=Path, help="enriched_pool.json or daily_batch.json (list of papers)")
            p.add_argument("--from-digest", type=Path, help="build the pool from an existing digest instead")
            p.add_argument("--store", type=Path, help="save vectors and fits here (<app_state>/embeddings)")
            p.add_argument("--date", default=date.today().isoformat())
            p.add_argument("--json", action="store_true", help="print the ranking as JSON")
    for name, help_ in (("download", "download a local model into the models folder"), ("remove", "delete a downloaded model")):
        p = em_sub.add_parser(name, help=help_)
        _embed_flags(p)
        p.add_argument("repo_id", help="Hugging Face id, e.g. BAAI/bge-small-en-v1.5")

    nt = sub.add_parser("notes", help="paper notes from PDFs")
    nt_sub = nt.add_subparsers(dest="notes_cmd", required=True)
    nw = nt_sub.add_parser("write", help="write one note from a PDF (Zotero optional)")
    nw.add_argument("--pdf", type=Path, required=True)
    nw.add_argument("--citekey", help="note stem (default: from the file name)")
    nw.add_argument("--out", type=Path, help="folder for the note (default: the config's notes folder)")
    nw.add_argument("--doi", help="look the item up in Zotero by DOI for metadata (read-only)")
    nw.add_argument("--force", action="store_true", help="overwrite an existing note")
    nw.add_argument("--max-paper-tokens", type=int, default=0)
    nr = nt_sub.add_parser("run", help="the queue: every item tagged with the queue tag")
    nr.add_argument("--dry-run", action="store_true", help="list what would be processed; no model call, no Zotero change")
    nr.add_argument("--limit", type=int, default=0)
    nr.add_argument("--force", action="store_true")
    for p in (nw, nr):
        _llm_flags(p)

    sc = sub.add_parser("scout", help="the whole nightly scout")
    sc_sub = sc.add_subparsers(dest="scout_cmd", required=True)
    sr = sc_sub.add_parser("run", help="fetch, prefilter, score, write the digest and the run report (uses the config's paths)")
    sr.add_argument("--limit", type=int, default=0, help="score only the first N candidates (testing)")
    sr.add_argument("--no-embeddings", action="store_true", help="skip the prefilter this run")
    sr.add_argument("--mode", choices=["fetch", "embeddings", "model"], default=None, help="override scout.mode for this run")

    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # titles carry Greek letters; Windows consoles default to cp1252
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    try:
        if args.cmd == "embed":
            return _embed(args)
        if args.cmd == "scout":
            return _scout_run(args)
        if args.cmd == "notes":
            return _notes(args)
        settings = _settings(args)
        if args.cmd == "llm":
            return _llm(args, settings)
        return _score_batch(args, settings)
    except (LLMError, EmbedderError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


# ---------------------------------------------------------------- settings --
def _llm_flags(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("llm overrides")
    g.add_argument("--mode", choices=["local", "api", "cli"])
    g.add_argument("--base-url")
    g.add_argument("--model")
    g.add_argument("--api-key-env")
    g.add_argument("--json-mode", choices=["auto", "schema", "prompt"])
    g.add_argument("--command", choices=["claude", "codex", "gemini", "custom"])
    g.add_argument("--cli-model")
    g.add_argument("--context-tokens", type=int)
    g.add_argument("--timeout", type=int, dest="timeout_seconds")
    g.add_argument("--preset", help=", ".join(sorted(__import__("literaturescout_pipeline.llm.settings", fromlist=["PRESETS"]).PRESETS)))


def _settings(args) -> LLMSettings:
    path = args.config or _config_from_env()
    table: dict = {}
    if path and path.is_file():
        with open(path, "rb") as f:
            table = tomllib.load(f).get("llm") or {}
    for key in ("preset", "mode", "base_url", "model", "api_key_env", "json_mode", "command", "cli_model", "context_tokens", "timeout_seconds"):
        val = getattr(args, key, None)
        if val is not None:
            table[key] = val
    if "preset" in table and args.preset is not None:
        # a preset given on the command line wins over the file's base_url/model
        from .llm.settings import PRESETS

        table.update({k: v for k, v in PRESETS.get(str(table.pop("preset")).lower(), {}).items() if getattr(args, k, None) is None})
    return LLMSettings.from_mapping(table)


# --------------------------------------------------------------------- llm --
def _llm(args, settings: LLMSettings) -> int:
    if args.llm_cmd == "key":
        return _key(args, settings)
    llm = make_llm(settings)
    print(f"{settings.mode} mode: {llm.label}")
    if settings.needs_key:
        print(f"key: {key_source(settings.api_key_env, settings.provider).describe()}")
    if args.llm_cmd == "models":
        names = llm.list_models()
        print("\n".join(names) if names else "(the backend did not list any models)")
        return 0
    reply = llm.complete("You are a terse assistant.", prompts.TEST_PROMPT)
    print(f"reply: {reply.text.strip()[:200]!r}")
    print(f"model: {reply.model}  time: {reply.seconds}s  tokens: {reply.prompt_tokens} in / {reply.completion_tokens} out")
    return 0


def _key(args, settings: LLMSettings) -> int:
    provider = args.provider or settings.provider
    if args.action == "status":
        print(key_source(settings.api_key_env, provider).describe())
        return 0
    try:
        if args.action == "set":
            import getpass

            key = getpass.getpass(f"API key for {provider} (not echoed): ") if sys.stdin.isatty() else sys.stdin.readline()
            store_key(provider, key)
            print(f"stored in the system credential store ({provider}).")
        else:
            print("removed." if remove_key(provider) else "there was no stored key.")
    except KeyStoreUnavailable as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


# ------------------------------------------------------------- score-batch --
def _score_batch(args, settings: LLMSettings) -> int:
    if args.from_digest:
        papers = papers_from_digest(args.from_digest.read_text(encoding="utf-8"))
    elif args.batch:
        papers = json.loads(args.batch.read_text(encoding="utf-8"))
    else:
        print("error: give a batch file or --from-digest", file=sys.stderr)
        return 2
    if args.limit:
        papers = papers[: args.limit]
    rubric = args.rubric.read_text(encoding="utf-8") if args.rubric else prompts.DEFAULT_RUBRIC
    llm = make_llm(settings, task="scoring")
    kw = {"max_batch": args.max_batch} if args.max_batch else {}
    run = score_papers(llm, papers, rubric=rubric, context_tokens=settings.context_tokens, log=lambda s: print(f"  {s}", file=sys.stderr), **kw)
    if args.json:
        for s in sorted(run.scored, key=lambda s: -s.score):
            print(json.dumps({"score": s.score, "bucket": s.bucket, "tags": s.tags, "title": s.paper.get("title"), "relevance": s.relevance}, ensure_ascii=False))
    text = render_digest(args.date, run, llm.label)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {args.out} ({run.counts})", file=sys.stderr)
    else:
        print(text)
    return 0


def _embed_flags(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("embeddings overrides")
    g.add_argument("--mode", dest="e_mode", choices=["off", "local", "endpoint"])
    g.add_argument("--model", dest="e_model")
    g.add_argument("--base-url", dest="e_base_url")
    g.add_argument("--device", dest="e_device", choices=["auto", "cpu", "cuda"])
    g.add_argument("--models-dir", dest="e_models_dir", type=Path)
    g.add_argument("--top-n", dest="e_top_n", type=int)
    g.add_argument("--audit", dest="e_audit_sample", type=int)


def _embed_settings(args) -> EmbeddingSettings:
    path = args.config or _config_from_env()
    table: dict = {}
    if path and path.is_file():
        with open(path, "rb") as f:
            table = tomllib.load(f).get("embeddings") or {}
    for key in ("mode", "model", "base_url", "device", "models_dir", "top_n", "audit_sample"):
        val = getattr(args, f"e_{key}", None)
        if val is not None:
            table[key] = val
    return EmbeddingSettings.from_mapping(table)


def _embed(args) -> int:
    from .embeddings import models as model_store

    s = _embed_settings(args)
    if args.embed_cmd == "models":
        for m in model_store.catalogue(s.models_dir):
            flag = "installed" if m["installed"] else f"{m['size_mb']} MB"
            gpu = f", GPU {m['vram_gb']:g} GB" if m["vram_gb"] else ", CPU"
            print(f"{m['repo_id']:<32} {flag:>10}  dim {m['dim']}{gpu}: {m['note']}")
        extra = [m for m in model_store.installed(s.models_dir) if m.curated is None]
        for m in extra:
            print(f"{m.repo_id:<32} {'installed':>10}  ({m.size_mb} MB, custom)")
        return 0
    if args.embed_cmd in ("download", "remove"):
        if s.models_dir is None:
            print("error: give --models-dir (the app uses <app_state>/models)", file=sys.stderr)
            return 2
        if args.embed_cmd == "download":
            model_store.download(s.models_dir, args.repo_id, progress=lambda m: print(m, file=sys.stderr))
        else:
            print("removed." if model_store.remove(s.models_dir, args.repo_id) else "not installed.")
        return 0
    emb = make_embedder(s)
    if args.embed_cmd == "test":
        import time

        t0 = time.monotonic()
        vecs = emb.embed(["Ant colonies allocate workers to tasks.", "A recipe for lemon cake."], kind="document")
        q = emb.embed(["division of labour in social insects"], kind="query")[0]
        from .embeddings.base import dot, normalise

        sims = [dot(normalise(q), normalise(v)) for v in vecs]
        print(f"{s.mode} mode: {emb.label}")
        print(f"dimension {len(vecs[0])}, {time.monotonic() - t0:.1f}s for 3 texts")
        print(f"similarity to 'division of labour in social insects': ants {sims[0]:.3f}, cake {sims[1]:.3f}")
        return 0
    # rank
    if args.from_digest:
        pool = papers_from_digest(args.from_digest.read_text(encoding="utf-8"))
    elif args.pool:
        pool = json.loads(args.pool.read_text(encoding="utf-8"))
    else:
        print("error: give a pool file or --from-digest", file=sys.stderr)
        return 2
    if not s.themes:
        print("error: no themes in the config; add [[embeddings.themes]] (or your interests in Settings → Interests)", file=sys.stderr)
        return 2
    ranking, vecs = rank_pool(emb, pool, s.themes, s.top_n, s.audit_sample, s.protect_title_only, s.batch_size)
    if args.store:
        from .embeddings import store

        print(f"stored {store.save(args.store, args.date, pool, vecs, ranking, emb.label)}", file=sys.stderr)
    if args.json:
        print(json.dumps({"model": emb.label, "top_n": ranking.top_n, "cutoff": ranking.cutoff, "kept": ranking.kept, "cut": ranking.cut, "audit": ranking.audit, "fits": [f.as_record(ranking.themes) for f in ranking.fits]}, ensure_ascii=False))
        return 0
    print(f"{emb.label}: {len(pool)} papers, {len(ranking.kept)} kept (top {ranking.top_n}{', ' + str(len(ranking.protected)) + ' title-only protected' if ranking.protected else ''}), {len(ranking.cut)} cut, cutoff {ranking.cutoff}")
    for i in ranking.kept:
        f = ranking.fits[i]
        print(f"  {f.score:.3f}  {ranking.themes[f.best_theme].name[:28]:<28}  {(pool[i].get('title') or '')[:70]}")
    if ranking.cut:
        print("  --- cut ---")
        for i in ranking.cut[:10]:
            f = ranking.fits[i]
            mark = " (audit)" if i in ranking.audit else ""
            print(f"  {f.score:.3f}  {ranking.themes[f.best_theme].name[:28]:<28}  {(pool[i].get('title') or '')[:70]}{mark}")
        if len(ranking.cut) > 10:
            print(f"  ... {len(ranking.cut) - 10} more")
    return 0


def _load_toml(args) -> tuple[dict, Path | None]:
    path = args.config or _config_from_env()
    if not path or not path.is_file():
        return {}, None
    with open(path, "rb") as f:
        return tomllib.load(f), path


def _paths_from(cfg: dict, path: Path | None):
    """PipelineSettings for the config's vault (None when there is no vault)."""
    from .settings import PipelineSettings

    paths_t = cfg.get("paths") or {}
    if not paths_t.get("vault"):
        return None, None

    def rel(key: str) -> Path | None:
        if not paths_t.get(key):
            return None
        p = Path(paths_t[key])
        return p if p.is_absolute() else (path.parent / p).resolve() if path else p.resolve()

    vault = rel("vault")
    zt = cfg.get("zotero") or {}
    kw = {k: zt[k] for k in ("tag_queue", "tag_claimed", "tag_done", "tag_failed", "excluded_collections") if k in zt}
    paths = PipelineSettings.for_vault(vault, rel("local"), **kw)
    app_state = rel("app_state") or (paths.state_dir.parent / "app")
    return paths, app_state


def _notes(args) -> int:
    from .notes import NotesContext, NoteSettings, run_notes, write_note
    from .settings import PipelineSettings
    from .zotero import ZoteroWriter, make_client

    cfg, path = _load_toml(args)
    paths, _app_state = _paths_from(cfg, path)
    zt = cfg.get("zotero") or {}
    nt = cfg.get("notes") or {}
    ns = NoteSettings(**{k: v for k, v in nt.items() if k in NoteSettings.__dataclass_fields__ and k != "highlights"})
    # zotero.highlights: off | note | pdf (before 2026-11-29: notes.highlights and zotero.write_highlights)
    hl = zt.get("highlights") or ("off" if nt.get("highlights") is False else "pdf" if zt.get("write_highlights") else "note")
    ns.highlights = hl != "off"
    llm_settings = _settings(args)
    log = lambda s: print(s, file=sys.stderr)
    zot = make_client(zt.get("user_id_env", "ZOTERO_USER_ID"), zt.get("api_key_env", "ZOTERO_API_KEY"), local=bool(zt.get("local_api", True)))

    if args.notes_cmd == "run":
        if paths is None:
            print("error: the queue run needs paths.vault in the config", file=sys.stderr)
            return 2
        ctx = NotesContext(paths=paths, llm=llm_settings, notes=ns, zot=zot, write_tags=bool(zt.get("write_tags")), write_highlights=hl == "pdf", dry=args.dry_run, force=args.force, limit=args.limit, log=log)
        report = run_notes(ctx)
        print(json.dumps({k: report.get(k) for k in ("started", "finished", "counts", "model", "error", "note")}, ensure_ascii=False, indent=1))
        return 1 if report.get("counts", {}).get("failed") else 0

    # write one note from a PDF
    pdf = args.pdf
    if not pdf.is_file():
        print(f"error: {pdf} not found", file=sys.stderr)
        return 2
    out_dir = args.out or (paths.notes_dir if paths else pdf.parent)
    settings = paths or PipelineSettings.for_app_folder(out_dir.parent, notes_dir=out_dir)
    if args.max_paper_tokens:
        ns.max_paper_tokens = args.max_paper_tokens
    citekey = args.citekey or re.sub(r"[^A-Za-z0-9._-]+", "_", pdf.stem)[:60].strip("_")
    meta: dict = {"citekey": citekey}
    item = lib = None
    att_key = None
    if args.doi and zot is not None:
        from .zotero_items import Library, item_metadata

        try:
            hits = zot.items(q=args.doi, qmode="everything", limit=5)
        except Exception as e:  # noqa: BLE001 - Zotero is optional here (rate limits, offline)
            log(f"Zotero lookup failed ({str(e).splitlines()[0][:100]}); metadata will come from the paper")
            hits = []
        item = next((h for h in hits if (h["data"].get("DOI") or "").lower().rstrip("/") == args.doi.lower().rstrip("/")), None)
        if item:
            lib = Library(zot, settings)
            meta = item_metadata(item, citekey, settings)
            log(f"metadata from Zotero item {item['key']}")
        else:
            log("no Zotero item with that DOI; metadata will come from the paper")
    llm = make_llm(llm_settings, task="notes")
    writer = ZoteroWriter(zot, settings, write_tags=False, write_highlights=hl == "pdf", log=log)
    try:
        res = write_note(llm, pdf, meta, settings, ns, item=item, zot=zot if item else None, lib=lib, att_key=att_key, writer=writer, out_dir=out_dir, force=args.force, log=log)
    except Exception as e:  # noqa: BLE001 - the CLI reports and exits
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(json.dumps({"note": str(res.path), "tags": res.tags, "seconds": res.seconds, "calls": res.calls, "tokens_in": res.prompt_tokens, "tokens_out": res.completion_tokens, "passages": res.passages, "located": res.located, "truncated": res.truncated, "model": res.model}, ensure_ascii=False, indent=1))
    return 0


def _scout_run(args) -> int:
    """Build the run from the app config file (no import of the app package,
    so this works from a bare pipeline install too)."""
    from .scout.fetch import FetchSettings
    from .scout.run import ScoutAborted, ScoutContext, run_scout
    from .settings import PipelineSettings

    path = args.config or _config_from_env()
    if not path or not path.is_file():
        print("error: give --config (or set LITERATURESCOUT_APP_CONFIG); the scout needs paths.vault", file=sys.stderr)
        return 2
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    paths_t, vault_t = cfg.get("paths") or {}, cfg.get("vault") or {}
    if not paths_t.get("vault"):
        print("error: paths.vault is not set in the config", file=sys.stderr)
        return 2
    vault = Path(paths_t["vault"])
    if not vault.is_absolute():
        vault = (path.parent / vault).resolve()
    # relative paths in the config are relative to the config file, as in the app
    def rel(key: str) -> Path | None:
        if not paths_t.get(key):
            return None
        p = Path(paths_t[key])
        return p if p.is_absolute() else (path.parent / p).resolve()

    local = rel("local")
    paths = PipelineSettings.for_vault(vault, local)
    app_state = rel("app_state") or (paths.state_dir.parent / "app")
    emb_t = dict(cfg.get("embeddings") or {})
    emb_t.setdefault("models_dir", app_state / "models")
    if not (emb_t.get("base_url") or "").strip():  # the model's server unless another is given
        emb_t["base_url"] = (cfg.get("llm") or {}).get("base_url") or "http://localhost:11434/v1"
    if args.no_embeddings:
        emb_t["mode"] = "off"
    scout_t = cfg.get("scout") or {}
    emb_settings = EmbeddingSettings.from_mapping(emb_t)
    if (scout_t.get("rubric") or "").strip():
        rubric = scout_t["rubric"].strip() + "\n"
    elif scout_t.get("rubric_file"):
        rp = Path(scout_t["rubric_file"])
        rubric = (rp if rp.is_absolute() else path.parent / rp).read_text(encoding="utf-8")
    else:
        rubric = prompts.rubric_from_themes(emb_settings.themes)  # the Interests page's topics; generic without any
    ctx = ScoutContext(
        paths=paths,
        fetch=FetchSettings(
            feed_list=vault / vault_t.get("feed_list", "01-Feeds/rss_feeds_list.txt"),
            tracker=vault / vault_t.get("seen_papers", "01-Feeds/seen_papers.json"),
            contact_email=scout_t.get("contact_email", ""),
            lookup_timeout=int(scout_t.get("lookup_timeout", 10)),
            lookup_skip_after=int(scout_t.get("lookup_skip_after", 3)),
        ),
        llm=LLMSettings.from_mapping(cfg.get("llm")),
        embeddings=emb_settings,
        mode=args.mode or scout_t.get("mode", "model"),
        rubric=rubric,
        embeddings_dir=app_state / "embeddings",
        pool_dir=app_state / "pool",
        pool_days=int(scout_t.get("pool_days", 90)),
        limit=args.limit,
        log=lambda s: print(s, file=sys.stderr),
    )
    try:
        report = run_scout(ctx)
    except ScoutAborted as e:
        print(f"aborted: {e}", file=sys.stderr)
        return 1
    print(json.dumps({k: report.get(k) for k in ("started", "finished", "mode", "totals", "digest", "pool", "keep", "maybe", "unscored", "model", "prefilter")}, ensure_ascii=False, indent=1))
    return 0


def papers_from_digest(text: str) -> list[dict]:
    """A batch built from a digest's entries (for dry runs on known papers)."""
    from .digest_render import parse_digest

    keep, maybe = parse_digest(text)
    out = []
    for e in keep + maybe:
        abstract = e.get("abstract") or ""
        title_only = e.get("title_only") or not abstract
        out.append(
            {
                "title": e.get("title", ""),
                "journal": e.get("journal", ""),
                "doi": e.get("doi"),
                "link": e.get("link", ""),
                "abstract": "" if title_only else abstract,
                "abstract_status": "title-only" if title_only else "ok",
            }
        )
    return out


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
