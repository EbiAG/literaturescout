import { marked } from "marked";
import { useEffect, useMemo, useState } from "react";
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import helpSource from "../../../../docs/help.md?raw";
import { PageHeader } from "@/components/PageHeader";
import { TextInput } from "@/components/Form";
import { TwoColumn } from "@/components/layout/TwoColumn";
import { cn } from "@/lib/utils";

/**
 * Help (its own tab): docs/help.md rendered in the app, so the same text
 * serves offline here and as the website's help page. Each "##" section is a
 * page of its own (/help/<section>); the text before the first "##" is the
 * Overview at /help. The contents list on the left shows every section with
 * its "###" headings, marks the page and the heading in view, and links
 * straight to a heading (/help/settings#zotero). An old link /help#zotero
 * goes to the section that has the heading.
 *
 * Search, above the contents, finds the passages that have every word typed
 * (under any heading of any section) and lists them in place of the
 * contents; the words stay in the address (?q=) and are marked on the page.
 *
 * The kinds of text are told apart by their look: a view is plain text under
 * its heading; settings and controls are name lists (below); an action is a
 * quote that opens with the task in bold ("> **Get notes now**"), shown as an
 * indented box; a table sits in an indented panel. Words as they appear on
 * the screen (buttons, menus and their choices, switches, views) are written
 * <kbd>Write notes</kbd> and shown as small keys, so they stand out from the
 * text around them; places in the app are paths, Settings → Jobs.
 *
 * A bullet list whose every item opens with a bold name ("- **Theme**: ..."
 * or "- **Modules.** ...") is shown as a list of names, each on its own line
 * with its text below.
 *
 * Screenshots: ![what it shows](help-images/<name>.webp) in help.md, taken
 * from a demo install by scripts/help_shots.py. They are bundled with the
 * app (the same relative path works on the website), framed, and open full
 * size when clicked; the sentence is the image's text for screen readers.
 */
const IMAGES = import.meta.glob("../../../../docs/help-images/*.webp", { eager: true, query: "?url", import: "default" }) as Record<string, string>;
const imageUrl = (src: string) => IMAGES[`../../../../docs/help-images/${src.replace(/^\.?\/?help-images\//, "")}`];

const slug = (s: string) =>
  s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/(^-|-$)/g, "");

marked.use({
  gfm: true,
  renderer: {
    heading({ tokens, depth }) {
      const text = this.parser.parseInline(tokens);
      const plain = tokens.map((t) => ("text" in t ? (t as { text: string }).text : "")).join("");
      return `<h${depth} id="${slug(plain)}">${text}</h${depth}>`;
    },
    image({ href, text }) {
      const url = imageUrl(href);
      if (!url) return "";
      const alt = text.replace(/"/g, "&quot;");
      return `<a class="shot" href="${url}" target="_blank" rel="noreferrer"><img src="${url}" alt="${alt}" loading="lazy"></a>`;
    },
  },
});

type Heading = { id: string; label: string };
type Section = Heading & { path: string; md: string; children: Heading[] };

/** help.md cut at each "##": the Overview (the text before the first one), then one section per "##". */
function splitHelp(source: string): Section[] {
  const body = source.replace(/\r\n/g, "\n").replace(/^# .*\n/, "");
  const [intro, ...parts] = body.split(/^(?=## )/m);
  const sections: Section[] = [{ id: "overview", label: "Overview", path: "/help", md: "## Overview\n\n" + intro, children: [] }];
  for (const md of parts) {
    const label = md.slice(3, md.indexOf("\n")).trim();
    const id = slug(label);
    const children = [...md.matchAll(/^### (.+)$/gm)].map((m) => ({ id: slug(m[1]), label: m[1] }));
    sections.push({ id, label, path: `/help/${id}`, md, children });
  }
  return sections;
}

/** The name at the start of a list item: one or more bold or on-screen names
 *  (`<kbd>`) up to a colon ("**Theme**: ...", "<kbd>Spread</kbd>, <kbd>Pull</kbd>: ..."),
 *  or one bold name ending in a full stop ("**Modules.** ..."). Null when the
 *  item does not open that way. Nothing is changed here. */
function nameOf(li: Element): { holder: Element; nodes: ChildNode[]; colon: Text | null } | null {
  const first = [...li.childNodes].find((n) => n.nodeType !== Node.TEXT_NODE || n.textContent?.trim());
  const holder = first instanceof HTMLParagraphElement ? first : li;
  const nodes = [...holder.childNodes];
  const lead = nodes.findIndex((n) => n.nodeType !== Node.TEXT_NODE || n.textContent?.trim());
  const isName = (n: ChildNode) => n instanceof HTMLElement && (n.tagName === "STRONG" || n.tagName === "KBD");
  if (lead < 0 || !isName(nodes[lead])) return null;
  if (nodes[lead] instanceof HTMLElement && nodes[lead].tagName === "STRONG" && nodes[lead].textContent!.trim().endsWith(".")) {
    return { holder, nodes: [nodes[lead]], colon: null };
  }
  const name: ChildNode[] = [];
  for (const n of nodes.slice(lead)) {
    if (n.nodeType === Node.TEXT_NODE) {
      if (n.textContent!.includes(":")) return { holder, nodes: name, colon: n as Text };
      name.push(n);
    } else if (isName(n) || (n instanceof HTMLElement && n.tagName === "CODE")) name.push(n);
    else return null;
  }
  return null;
}

/** Bullet lists whose every item opens with a name become name lists (see above); works on the rendered HTML. */
function nameLists(html: string): string {
  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, "text/html");
  for (const ul of doc.querySelectorAll("ul")) {
    const items = [...ul.children].filter((c) => c.tagName === "LI");
    const names = items.map(nameOf);
    if (!items.length || names.some((n) => !n)) continue;
    ul.classList.add("names");
    items.forEach((li, i) => {
      const { holder, nodes, colon } = names[i]!;
      const name = doc.createElement("span");
      name.className = "name";
      name.append(...nodes);
      // "**Modules.**": the full stop goes; "Name: text": the text before the colon stays with the name
      const last = name.lastChild;
      if (!colon && last instanceof HTMLElement) last.innerHTML = last.innerHTML.replace(/\.\s*$/, "");
      if (colon) {
        const [before, ...rest] = colon.textContent!.split(":");
        if (before.trim()) name.append(doc.createTextNode(before));
        colon.textContent = rest.join(":");
      }
      // the text below the name starts with a capital
      const firstText = [...holder.childNodes].find((n) => n.nodeType !== Node.TEXT_NODE || n.textContent?.trim());
      if (firstText?.nodeType === Node.TEXT_NODE) firstText.textContent = firstText.textContent!.replace(/^\s*([a-z])/, (_, c: string) => c.toUpperCase());
      const text = doc.createElement("div");
      text.className = "name-text";
      text.append(...li.childNodes);
      li.append(name, text);
    });
  }
  // a quote that opens with a bold name is an action box: the button's name, then what it does
  for (const quote of doc.querySelectorAll("blockquote")) {
    const p = quote.firstElementChild;
    const strong = p?.firstChild;
    if (!(p instanceof HTMLParagraphElement) || !(strong instanceof HTMLElement) || strong.tagName !== "STRONG") continue;
    quote.classList.add("action");
    const title = doc.createElement("div");
    title.className = "action-title";
    title.innerHTML = strong.innerHTML;
    strong.remove();
    if (p.firstChild?.nodeType === Node.TEXT_NODE) p.firstChild.textContent = p.firstChild.textContent!.replace(/^\s+/, "");
    if (!p.textContent?.trim()) p.remove();
    quote.prepend(title);
  }
  // tables sit in an indented panel
  for (const table of doc.querySelectorAll("table")) {
    const panel = doc.createElement("div");
    panel.className = "table-panel";
    table.replaceWith(panel);
    panel.append(table);
  }
  return doc.body.firstElementChild!.innerHTML;
}

type Passage = { section: Section; id: string; label: string; text: string; at: number };

const plainText = (md: string) =>
  md
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/^>\s?/gm, "")
    .replace(/<\/?kbd>/g, "")
    .replace(/`([^`]*)`/g, "$1")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^\s*([-*]|\d+\.)\s+/gm, "")
    .replace(/^\|?[-| :]+\|?$/gm, "")
    .replace(/\|/g, " ")
    .replace(/\s+/g, " ")
    .trim();

/** Every heading's passage (up to the next heading), in page order. */
function passages(sections: Section[]): Passage[] {
  const out: Passage[] = [];
  for (const section of sections) {
    for (const block of section.md.split(/^(?=#{2,4} )/m)) {
      const m = block.match(/^#{2,4} (.+)\n/);
      if (!m) continue;
      out.push({ section, id: slug(m[1]), label: m[1], text: plainText(block.slice(m[0].length)), at: out.length });
    }
  }
  return out;
}

const words = (q: string) => q.toLowerCase().split(/\s+/).filter(Boolean);
const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Passages with every word, those with the words in their heading first. */
function search(all: Passage[], q: string): Passage[] {
  const ws = words(q);
  if (!ws.length) return [];
  const score = (p: Passage) => {
    const label = p.label.toLowerCase();
    const text = p.text.toLowerCase();
    if (!ws.every((w) => label.includes(w) || text.includes(w))) return -1;
    return ws.reduce((n, w) => n + (label.includes(w) ? 100 : 0) + text.split(w).length - 1, 0);
  };
  return all
    .map((p) => ({ p, s: score(p) }))
    .filter((r) => r.s >= 0)
    .sort((a, b) => b.s - a.s || a.p.at - b.p.at)
    .map((r) => r.p);
}

/** The first sentence of a passage with one of the words in it; in a long
 *  sentence, from the clause (or failing that, the word) a little before the
 *  match, so that two lines show it. */
function sentenceWith(text: string, ws: string[]): string {
  const sentences = text.split(/(?<=[.!?])\s+(?=[A-Z"“(])/);
  const s = (sentences.find((x) => ws.some((w) => x.toLowerCase().includes(w))) ?? sentences[0]).trim();
  const lower = s.toLowerCase();
  const at = Math.min(...ws.map((w) => lower.indexOf(w)).filter((i) => i >= 0));
  if (!Number.isFinite(at) || at < 60) return s;
  const clause = Math.max(s.lastIndexOf("; ", at), s.lastIndexOf(": ", at), s.lastIndexOf(", ", at));
  const from = clause >= 0 && at - clause < 70 ? clause + 2 : s.indexOf(" ", at - 40) + 1;
  const rest = s.slice(from);
  return rest.charAt(0).toUpperCase() + rest.slice(1);
}

function Marked({ text, ws }: { text: string; ws: string[] }) {
  if (!ws.length) return <>{text}</>;
  const parts = text.split(new RegExp(`(${ws.map(escapeRe).join("|")})`, "gi"));
  return <>{parts.map((part, i) => (i % 2 ? <mark key={i} className="rounded-sm bg-accent-soft text-accent-ink">{part}</mark> : part))}</>;
}

/** The words marked in the rendered page (text outside tags only). */
function markWords(html: string, ws: string[]): string {
  if (!ws.length) return html;
  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, "text/html");
  const re = new RegExp(`(${ws.map(escapeRe).join("|")})`, "gi");
  const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
  const nodes: Text[] = [];
  while (walker.nextNode()) nodes.push(walker.currentNode as Text);
  for (const node of nodes) {
    const parts = node.data.split(re);
    if (parts.length < 2) continue;
    node.replaceWith(
      ...parts.map((part, i) => {
        if (!(i % 2)) return doc.createTextNode(part);
        const mark = doc.createElement("mark");
        mark.textContent = part;
        return mark;
      }),
    );
  }
  return doc.body.firstElementChild!.innerHTML;
}

const PROSE =
  "text-body text-ink leading-relaxed [&>:first-child]:mt-0 " +
  "[&_h2]:text-page-title [&_h2]:font-semibold [&_h2]:mb-3 " +
  "[&_h3]:text-card-title [&_h3]:font-semibold [&_h3]:mt-9 [&_h3]:mb-2 [&_h3]:pt-5 [&_h3]:border-t [&_h3]:border-rule " +
  "[&_h4]:text-row-title [&_h4]:font-semibold [&_h4]:mt-6 [&_h4]:mb-1.5 " +
  "[&_h3]:scroll-mt-[calc(var(--spacing-header)+1rem)] [&_h4]:scroll-mt-[calc(var(--spacing-header)+1rem)] " +
  "[&_p]:my-2.5 [&_ul]:my-2.5 [&_ol]:my-2.5 [&_ul]:pl-5 [&_ol]:pl-5 [&_ul]:list-disc [&_ol]:list-decimal [&_li]:my-1 " +
  "[&_ul.names]:list-none [&_ul.names]:pl-0 [&_ul.names]:my-3 [&_ul.names>li]:my-3 " +
  "[&_.name]:block [&_.name]:font-semibold [&_.name]:text-ink [&_.name-text]:pl-4 [&_.name-text]:text-ink-2 " +
  "[&_code]:font-mono [&_code]:text-mono-small [&_code]:bg-bg [&_code]:px-1 [&_code]:py-0.5 [&_code]:rounded-sm " +
  "[&_kbd]:rounded-sm [&_kbd]:border [&_kbd]:border-rule [&_kbd]:bg-neutral-soft [&_kbd]:px-1.5 [&_kbd]:py-px [&_kbd]:font-sans [&_kbd]:text-[0.93em] [&_kbd]:font-medium [&_kbd]:text-ink [&_kbd]:whitespace-nowrap " +
  "[&_a.shot]:block [&_a.shot]:my-4 [&_a.shot>img]:w-full [&_a.shot>img]:h-auto [&_a.shot>img]:rounded-md [&_a.shot>img]:border [&_a.shot>img]:border-rule [&_a.shot>img]:shadow-sm " +
  "[&_strong]:font-semibold [&_a]:text-link [&_a]:underline [&_mark]:rounded-sm [&_mark]:bg-accent-soft [&_mark]:text-accent-ink " +
  "[&_blockquote.action]:ml-4 [&_blockquote.action]:my-4 [&_blockquote.action]:rounded-md [&_blockquote.action]:border [&_blockquote.action]:border-rule [&_blockquote.action]:bg-surface [&_blockquote.action]:px-4 [&_blockquote.action]:py-3 " +
  "[&_.action-title]:font-semibold [&_.action-title]:text-ink [&_.action-title]:mb-1 [&_blockquote.action_p]:my-2 [&_blockquote.action_p:last-child]:mb-0 [&_blockquote.action>p:nth-child(2)]:mt-0 " +
  "[&_.table-panel]:ml-4 [&_.table-panel]:my-4 [&_.table-panel]:rounded-md [&_.table-panel]:border [&_.table-panel]:border-rule [&_.table-panel]:bg-surface [&_.table-panel]:px-4 [&_.table-panel]:py-2 [&_.table-panel]:overflow-x-auto [&_.table-panel_tr:last-child_td]:border-b-0 [&_.table-panel_td:first-child]:whitespace-nowrap " +
  "[&_table]:text-label [&_th]:text-left [&_th]:font-medium [&_th]:pr-4 [&_th]:py-1 [&_th]:border-b [&_th]:border-rule [&_td]:pr-4 [&_td]:py-1 [&_td]:align-top [&_td]:border-b [&_td]:border-rule";

/** The "###" heading last scrolled past the top of the window, for the contents list. */
function useHeadingInView(ids: string[], key: string) {
  const [current, setCurrent] = useState<string | null>(null);
  useEffect(() => {
    let frame = 0;
    const measure = () => {
      frame = 0;
      const top = (parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--spacing-header")) || 56) + 80;
      let found: string | null = null;
      for (const id of ids) {
        const el = document.getElementById(id);
        if (el && el.getBoundingClientRect().top < top) found = id;
      }
      setCurrent(found);
    };
    const onScroll = () => {
      if (!frame) frame = requestAnimationFrame(measure);
    };
    measure();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      if (frame) cancelAnimationFrame(frame);
    };
  }, [ids, key]);
  return current;
}

export default function HelpPage() {
  const { section: sectionId } = useParams();
  const { hash } = useLocation();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const q = params.get("q") ?? "";
  const setQ = (v: string) => navigate({ search: v ? `?q=${encodeURIComponent(v)}` : "", hash }, { replace: true });
  const sections = useMemo(() => splitHelp(helpSource), []);
  const all = useMemo(() => passages(sections), [sections]);
  const found = useMemo(() => search(all, q), [all, q]);
  const ws = useMemo(() => words(q), [q]);
  const section = sectionId ? sections.find((s) => s.id === sectionId) : sections[0];
  const html = useMemo(() => (section ? markWords(nameLists(marked.parse(section.md) as string), ws) : ""), [section, ws]);
  const childIds = useMemo(() => section?.children.map((c) => c.id) ?? [], [section]);
  const inView = useHeadingInView(childIds, html);

  // a heading in the address goes into view; a new page starts at its top
  useEffect(() => {
    const id = decodeURIComponent(hash.slice(1));
    const el = id ? document.getElementById(id) : null;
    if (el) el.scrollIntoView();
    else window.scrollTo(0, 0);
  }, [section, hash]);

  // an old link to the one long page (/help#zotero) goes to the section with that heading
  if (!sectionId && hash) {
    const id = decodeURIComponent(hash.slice(1));
    const owner = sections.find((s) => s.id === id || s.children.some((c) => c.id === id));
    if (owner && owner !== sections[0]) return <Navigate to={owner.id === id ? owner.path : `${owner.path}#${id}`} replace />;
  }
  if (!section) return <Navigate to="/help" replace />;

  const at = sections.indexOf(section);
  const prev = sections[at - 1];
  const next = sections[at + 1];

  const searchBox = (
    <div className="mb-5 pl-2.5">
      <label className="block">
        <span className="block text-label text-muted-foreground mb-1">Search</span>
        <TextInput type="search" value={q} onChange={setQ} onKeyDown={(e) => e.key === "Escape" && setQ("")} />
      </label>
    </div>
  );
  const results = (
    <div className="text-label pl-2.5" aria-live="polite">
      <div className="text-muted-foreground mb-2">{found.length ? `${found.length} ${found.length === 1 ? "place" : "places"}` : "Nothing found."}</div>
      <ul className="space-y-3">
        {found.slice(0, 40).map((p) => (
          <li key={`${p.section.id}-${p.id}-${p.at}`}>
            <Link to={`${p.section.path}?q=${encodeURIComponent(q)}${p.id === p.section.id ? "" : `#${p.id}`}`} className="group no-underline">
              <span className="block text-muted-foreground">{p.section.label}</span>
              <span className="block text-link group-hover:underline">
                <Marked text={p.label} ws={ws} />
              </span>
              <span className="text-ink-2 line-clamp-2">
                <Marked text={sentenceWith(p.text, ws)} ws={ws} />
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
  const contents = (
    <nav aria-label="Contents" className="text-label">
      <div className="text-muted-foreground mb-2 pl-2.5">Contents</div>
      <ul className="space-y-1.5 pl-2.5">
        {sections.map((s) => {
          const here = s === section;
          return (
            <li key={s.id}>
              <Link
                to={s.path}
                aria-current={here ? "page" : undefined}
                className={cn("block -ml-2.5 border-l-2 pl-2 no-underline hover:text-link hover:underline", here ? "border-link text-ink font-medium" : "border-transparent text-ink")}
              >
                {s.label}
              </Link>
              {s.children.length ? (
                <ul className="mt-1 mb-1.5 ml-3 space-y-1 border-l border-rule pl-2.5">
                  {s.children.map((c) => {
                    const current = here && inView === c.id;
                    return (
                      <li key={c.id}>
                        <Link
                          to={`${s.path}#${c.id}`}
                          aria-current={current ? "location" : undefined}
                          className={cn("no-underline hover:text-link hover:underline", current ? "text-ink font-medium" : "text-muted-foreground")}
                        >
                          {c.label}
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              ) : null}
            </li>
          );
        })}
      </ul>
    </nav>
  );
  return (
    <div className="space-y-6">
      <PageHeader title="Help" />
      {/* contents on the left, as on the note page; from md up it stays in view while the text scrolls */}
      <TwoColumn
        side={
          <>
            {searchBox}
            {ws.length ? results : contents}
          </>
        }
        sideLabel="Help contents"
        collapsibleOnPhone="Contents"
        sideClassName="md:sticky md:top-[calc(var(--spacing-header)+1.5rem)] md:self-start md:max-h-[calc(100dvh-var(--spacing-header)-3rem)] md:overflow-y-auto"
      >
        {/* the text and the page links share one width, so Next ends where the text does */}
        <div className="max-w-[72ch] text-body">
          <article className={PROSE} dangerouslySetInnerHTML={{ __html: html }} />
          <nav aria-label="Help pages" className="mt-10 flex justify-between gap-6 border-t border-rule pt-4 text-label">
            {prev ? (
              <Link to={prev.path} className="no-underline group">
                <span className="block text-muted-foreground">Previous</span>
                <span className="text-link text-row-title group-hover:underline">{prev.label}</span>
              </Link>
            ) : (
              <span />
            )}
            {next ? (
              <Link to={next.path} className="no-underline text-right group">
                <span className="block text-muted-foreground">Next</span>
                <span className="text-link text-row-title group-hover:underline">{next.label}</span>
              </Link>
            ) : null}
          </nav>
        </div>
      </TwoColumn>
    </div>
  );
}
