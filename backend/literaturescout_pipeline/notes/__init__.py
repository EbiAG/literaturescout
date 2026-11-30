"""
Paper notes: the note as a JSON schema from any model, rendered through
the shared note layout.
"""

from .run import NotesContext, find_pdf, run_notes
from .writer import NoteError, NoteResult, NoteSettings, write_note

__all__ = ["NoteError", "NoteResult", "NoteSettings", "NotesContext", "find_pdf", "run_notes", "write_note"]
