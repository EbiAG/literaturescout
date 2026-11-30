"""Rename the old labels in the notes folder (notes written before 2026-11-21).

    python -m literaturescout.relabel_notes --config <config.toml>           # shows what would change
    python -m literaturescout.relabel_notes --config <config.toml> --apply   # changes the notes

With --apply, each changed note is first copied to
<app_state>/relabelled_notes/<date-time>/ and then rewritten in place. See
literaturescout_pipeline/notes/relabel.py for exactly what changes.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from literaturescout_pipeline.notes.relabel import relabel

from .config import load_config
from .services.pipeline_jobs import pipeline_settings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Rename the old labels in the notes folder.")
    ap.add_argument("--config", type=Path, help="the app's config file (default: the one the app finds)")
    ap.add_argument("--apply", action="store_true", help="change the notes (without it, only show what would change)")
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    notes_dir = Path(pipeline_settings(cfg).notes_dir)
    if not notes_dir.is_dir():
        print(f"No notes folder at {notes_dir}")
        return 1
    backup = cfg.app_state_dir / "relabelled_notes" / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    counts: Counter[str] = Counter()
    files = 0
    for path in sorted(notes_dir.glob("*.md")):
        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            print(f"  skipped (not UTF-8): {path.name}")
            continue
        new, changed = relabel(text)
        if not changed or new == text:
            continue
        files += 1
        counts.update(changed)
        if args.apply:
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup / path.name)
            path.write_bytes(new.encode("utf-8"))
    print(f"Notes folder: {notes_dir}")
    print(f"{files} notes {'changed' if args.apply else 'would change'}:")
    for name, n in counts.most_common():
        print(f"  {name}: {n}")
    if args.apply and files:
        print(f"The notes as they were are in {backup}")
    elif files:
        print("Nothing was changed. Run again with --apply to change them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
