"""
The literature scout: scoring with any model and the digest writer. The
feed fetch is in `fetch`, the whole nightly run in `run`.
"""

from .digest_write import digest_path_for, render_digest, write_digest
from .scoring import Scored, ScoreRun, build_prompt, make_batches, score_papers

__all__ = [
    "ScoreRun",
    "Scored",
    "build_prompt",
    "digest_path_for",
    "make_batches",
    "render_digest",
    "score_papers",
    "write_digest",
]
