"""
Zotero access for the pipeline: the read side lives in `..zotero_items`;
this package holds the guarded write side and the client factory.
"""

from .client import make_client
from .polite import PoliteZotero, ZoteroBusy
from .writes import WriteEntry, ZoteroWriter

__all__ = ["PoliteZotero", "WriteEntry", "ZoteroBusy", "ZoteroWriter", "make_client"]
