"""
LiteratureScout pipeline as a package.

No machine-specific parts: every path, tag name and folder comes from a
`PipelineSettings` instance, nothing is read from the module's location or from environment
variables at import time, and the heavy optional dependencies (PyMuPDF,
requests, pyzotero) are imported where they are used.

Modules
    settings      PipelineSettings: folders, tag names, Zotero locations
    textfiles     atomic file writes, frontmatter split, wikilink rewriting
    categories    highlight colour categories, symbols, the Claude marker
    zotero_items  item metadata, citekeys, collection tree, attachments
    highlights    passages located in a PDF; Zotero highlight writes
    layout        the shared note layout: frontmatter, generated blocks, refresh
    reading       reading notes and refreshes from Zotero alone
    digest_render digests merged and rendered as text, HTML or a vault note

llm/, scout/, notes/ and jobs.py build on top of these.
"""

__version__ = "0.1.0"
