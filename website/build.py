"""The website's pages, made from README.md and docs/help.md so the site, the README and the
in-app Help never differ. Writes website/build/docs and website/build/mkdocs.yml (which inherits
website/mkdocs.yml and adds the navigation), then runs MkDocs.

    uvx --with-requirements website/requirements.txt python website/build.py          # build/site
    uvx --with-requirements website/requirements.txt python website/build.py serve    # http://127.0.0.1:8008
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "build"
DOCS = OUT / "docs"
REPO = "https://github.com/EbiAG/literaturescout"

# help.md "##" sections: (heading in help.md, file, title on the site, split into one page per "###")
HELP_PAGES = [
    ("Getting started", "getting-started.md", "Getting started", False),
    ("The tabs", "tabs", "The tabs", True),
    ("Settings", "settings", "Settings", True),
    ("Your files", "your-files.md", "Your files", False),
    ("Privacy", "privacy.md", "Privacy", False),
    ("Costs and limits", "limits.md", "Costs and limits", False),
    ("If something is off", "troubleshooting.md", "If something is off", False),
]
FENCE = re.compile(r"^\s*(```|~~~)")


def sections(text: str, level: int) -> tuple[str, list[tuple[str, str]]]:
    """Text before the first heading of `level`, then (heading, body) per heading; code fences are skipped."""
    mark = "#" * level + " "
    head, parts, fenced = [], [], False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
        if not fenced and line.startswith(mark):
            parts.append((line[len(mark):].strip(), []))
        elif parts:
            parts[-1][1].append(line)
        else:
            head.append(line)
    return "\n".join(head).strip(), [(h, "\n".join(b).strip()) for h, b in parts]


def shift(text: str, by: int) -> str:
    """Headings `by` levels up (### to # for by=2), outside code fences."""
    out, fenced = [], False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
        m = None if fenced else re.match(r"^(#+) ", line)
        out.append("#" * max(1, len(m.group(1)) - by) + line[len(m.group(1)):] if m else line)
    return "\n".join(out)


def images(text: str, depth: int) -> str:
    """help-images/ paths as seen from a page `depth` folders down."""
    up = "../" * depth
    return re.sub(r"\]\((?:docs/)?help-images/", f"]({up}help-images/", text)


def repo_links(text: str) -> str:
    """README links into the repository, made absolute (the site has no copy of those files)."""
    text = text.replace("](LICENSE)", f"]({REPO}/blob/main/LICENSE)")
    text = re.sub(r"\]\(docs/help\.md#privacy\)", "](privacy.md)", text)
    text = re.sub(r"\]\(docs/help\.md\)", "](getting-started.md)", text)
    return text


def short(body: str) -> str:
    """Front matter that hides the list of the page's own headings (the ≡ in the phone menu, "On this
    page" on a computer) when the page has fewer than three: a list of one heading is no help."""
    headings = [ln for ln in body.splitlines() if re.match(r"^#{2,4} ", ln)]
    return "---\nhide:\n  - toc\n---\n\n" if len(headings) < 3 else ""


def write(rel: str, title: str, body: str) -> None:
    path = DOCS / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{short(body)}# {title}\n\n{body.strip()}\n", encoding="utf-8")


def build_pages() -> list:
    shutil.rmtree(OUT, ignore_errors=True)
    DOCS.mkdir(parents=True)
    shutil.copytree(ROOT / "docs" / "help-images", DOCS / "help-images")
    shutil.copytree(HERE / "assets", DOCS / "assets")
    for name in ("logo-mark.svg", "logo-mark-dark.svg", "lockup-scout-light.svg", "lockup-scout-dark.svg"):
        shutil.copy(ROOT / "branding" / "svg" / name, DOCS / "assets" / name)
    shutil.copy(ROOT / "frontend" / "public" / "favicon.svg", DOCS / "assets" / "favicon.svg")

    readme_intro, readme = sections((ROOT / "README.md").read_text(encoding="utf-8"), 2)
    readme = dict(readme)
    intro = re.sub(r"<p align=\"center\">.*?</p>", "", readme_intro, flags=re.S).strip()
    lockup = (  # the page's heading is the logo with the name, light or dark
        "# ![LiteratureScout](assets/lockup-scout-light.svg#only-light){ width=340 }"
        "![LiteratureScout](assets/lockup-scout-dark.svg#only-dark){ width=340 }\n\n"
    )
    home = lockup + intro + "\n\n## What it does\n\n" + readme["What it does"]
    (DOCS / "index.md").write_text(short(home) + repo_links(images(home, 0)) + "\n", encoding="utf-8")
    write("installation.md", "Installation", repo_links(readme["Install"] + "\n\n## Uninstall\n\n" + readme["Uninstall"]))
    write("about.md", "About", repo_links("## Credits\n\n" + readme["Credits"] + "\n\n## Licence\n\n" + readme["Licence"]
                                          + "\n\nThe site uses the IBM Plex fonts, under the SIL Open Font License."))

    _, help_parts = sections((ROOT / "docs" / "help.md").read_text(encoding="utf-8"), 2)
    help_parts = dict(help_parts)
    nav: list = [{"Home": "index.md"}, {"Installation": "installation.md"}]
    for heading, target, title, split in HELP_PAGES:
        body = help_parts.pop(heading)  # a renamed heading in help.md stops the build here, on purpose
        if not split:
            write(target, title, images(shift(body, 1), 0))
            nav.append({title: target})
            continue
        lead, subs = sections(body, 3)
        items: list = []
        if lead:  # a section with text of its own opens a page; one without is only a label in the sidebar
            write(f"{target}/index.md", title, images(lead, 1))
            items.append(f"{target}/index.md")
        for sub, sub_body in subs:
            slug = re.sub(r"[^a-z0-9]+", "-", sub.lower()).strip("-")
            write(f"{target}/{slug}.md", sub, images(shift(sub_body, 2), 1))
            items.append({sub: f"{target}/{slug}.md"})
        nav.append({title: items})
    if help_parts:
        sys.exit(f"help.md sections not on the site: {', '.join(help_parts)} (add them to HELP_PAGES)")
    nav.append({"About": "about.md"})
    return nav


def nav_yaml(nav: list, indent: int = 2) -> str:
    lines = []
    for item in nav:
        pad = " " * indent
        if isinstance(item, str):
            lines.append(f"{pad}- {item}")
            continue
        (title, value), = item.items()
        if isinstance(value, list):
            lines.append(f"{pad}- {title!r}:")
            lines.append(nav_yaml(value, indent + 4))
        else:
            lines.append(f"{pad}- {title!r}: {value}")
    return "\n".join(lines)


def main() -> None:
    nav = build_pages()
    (OUT / "mkdocs.yml").write_text(
        "INHERIT: ../mkdocs.yml\ndocs_dir: docs\nsite_dir: site\nnav:\n" + nav_yaml(nav) + "\n", encoding="utf-8"
    )
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    args = ["--dev-addr", "127.0.0.1:8008"] if cmd == "serve" else ["--strict"]
    subprocess.run([sys.executable, "-m", "mkdocs", cmd, "-f", str(OUT / "mkdocs.yml"), *args], check=True)


if __name__ == "__main__":
    main()
