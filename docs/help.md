# LiteratureScout help

LiteratureScout fetches the new papers from the journals you follow and
helps you find the ones worth reading. It is free and open source, and runs
on your own computer. Nothing leaves your computer unless you choose a cloud
model or have your digests sent by e-mail. See Privacy.

It has three modules:

- **Feeds**, always on: once a day, Fetch feeds collects the new papers from
  your journal feeds and fills in missing abstracts. The Feeds tab shows
  them.
- **Digest**, optional: it picks the papers that fit your interests best.
  In a screened digest, a language model also reads their abstracts and
  marks each paper Kept, Maybe or Dropped, with a reason. Digests are on
  the Digests tab.
- **Paper notes**, optional: for each paper you tag in Zotero, a language
  model writes a note from its PDF, with a summary, an assessment and
  highlights. It runs once a day. Notes are on the Papers tab.

The first time you open the app, it asks whether you want a digest and
paper notes. Until you choose, it only fetches the feeds. You can change
this later in Settings → General. Paper notes works with or without the
digest.

## Getting started

### Opening the app

LiteratureScout runs in the background on your computer, and you use it in
your web browser. To open it, use the LiteratureScout shortcut (in the
Start menu on Windows, the Applications folder in your home folder on
macOS, or the applications menu on Linux). Closing the browser window
doesn't stop it.

The daily jobs run only while LiteratureScout is running. If you let it
start when you sign in (either when you installed it or by changing this
option in Settings → General), it is always running, and the jobs run on
time. If not, it starts when you first open it and keeps running until you
quit it or shut down the computer. A job it missed in the meantime runs
soon after you open it.

### First steps

When you first open the app, it asks which modules you want and then lists
what to set up.

![The welcome on a new install: whether you want a digest, and which kind, and paper notes. Continue lists what each needs.](help-images/welcome.webp)

After that, Home shows the same steps until everything is set up. Each step
links to its page. The steps you see depend on the modules you chose:

1. **Feeds** (Settings → Feeds): click <kbd>Add feed</kbd>, paste a
   journal's web address or ISSN and pick one of the feeds it finds. If the
   app finds no feed, see Finding feeds in Settings → Feeds.
2. **Interests** (Settings → Interests), for a digest: add your research
   interests, a sentence or two each. The app uses them to rank and screen
   the papers for the daily digest.
3. **Ranking** (Settings → Ranking), for a digest: choose where the ranking
   model runs: on this computer or with a cloud account. On this computer,
   Ollama is the easiest. Install it from ollama.com, then run `ollama pull
   qwen3-embedding:8b` once. For a smaller model, run `ollama pull
   embeddinggemma` instead.
4. **Language model** (Settings → Language model), for a screened digest
   or paper notes: choose where the language model runs. It can run on this
   computer through Ollama or LM Studio. It can also use a cloud account,
   such as OpenAI or Anthropic, or a command-line tool such as Claude Code.
   With Ollama, run `ollama pull qwen3:14b` once. For a smaller model, run
   `ollama pull qwen3:8b` instead. Then click <kbd>Test</kbd>.
5. **Zotero** (Settings → Zotero), for paper notes, or to see which papers
   are already in your library: enter your Zotero user ID and API key.

![Home on a new install: the setup list, each step with what it needs and a link to its page.](help-images/first-run.webp)

Then wait for the first scheduled run, or start it now. In Settings → Jobs,
click <kbd>Run now</kbd> on Fetch feeds, then on Digest if it is on. The
first run takes longer, because every paper in every feed is new.

### Stop, restart, reset or uninstall

These are at the end of Settings → General, under Control:

- <kbd>Start when you sign in</kbd>: see Opening the app.
- <kbd>Quit</kbd>: stops the app until you next open it with the shortcut.
- <kbd>Restart</kbd>: restarts the app, for example after you changed the
  config file.
- <kbd>Reset</kbd>: asks you to confirm, then deletes everything the app
  wrote in the app folder, including the settings you made in the app. The
  app then restarts as if newly installed. Your config file stays. Your own
  notes folder is never touched.
- <kbd>Uninstall</kbd>: asks you to confirm, then removes the app's
  shortcuts and stops it starting when you sign in. Your settings, notes and
  logs stay. To delete them too, select the box that deletes the app folder.

Tags the app added in Zotero stay in every case.

Settings → About shows the app's address and its config file. The app uses
port 14242 unless you chose another when installing. To change it, edit
`port` under `[server]` in the config file. Then click <kbd>Restart</kbd> in
Settings → General. You can also run `install.ps1 -Restart` in the program
folder, or `install.sh restart` on macOS and Linux.

## The tabs

### Home

Home shows how the latest runs went and what came in.

![Home: the jobs along the top, today's digest on the left, and the note queue and a small Ranking map on the right.](help-images/home.webp)

- **Jobs**: how the latest run of each job went: Fetch feeds, Digest, Paper
  notes and Autocommit, if they are on. The <kbd>Logs</kbd> button
  opens a table of the jobs, each with its log. A run with warnings did its
  work, but one part went wrong or waits for the next run. For example, one
  feed could not be fetched. Jobs then says 2 warnings, and the log lists them.
  A warning shows in the logs for up to 2 runs in a row. After this, the
  warning is upgraded to a failure.
- **Today's digest**: the papers in the latest digest. <kbd>Open in
  Digests</kbd> takes you to the Digests tab.
- **Note queue**: how many papers are Queued, In progress or Failed, and
  how many have a note. A line about Zotero shows under it only when
  something needs attention, for example when the last check failed.
- **Ranking map**: a small map of the latest digest. Click it to open the
  Ranking map.
- **Feeds today**: one square per feed, green if it worked, red if it
  failed.
- **New today**: when the digest is off, this replaces Today's digest. It
  shows how many new papers each feed brought today. Click a feed to see its
  papers on
  the Feeds tab.

If something you switched on isn't set up yet, Home lists the remaining
steps, with a link to each page. For example, Paper notes needs Zotero.

![The Logs table opened on Home: each job's schedule, its last result, when it finished and how long it took, with a link to its log.](help-images/home-runs.webp)

### Feeds

The Feeds tab shows every paper Fetch feeds collected, one day at a time,
and what happened to each one. Use the arrows beside the date to move
between days. If a feed failed in the last run, a line at the top says so.

![The Feeds tab on one day: every paper fetched, the feed it came from and its result.](help-images/feeds.webp)

- <kbd>Result</kbd>: show the papers with one result.
- <kbd>Feed</kbd>: show the papers of one feed.
- <kbd>Search</kbd>: searches the titles and abstracts. On days with a
  screened digest, it also searches the language model's reasons.
- <kbd>Sort</kbd>: <kbd>Best first</kbd>, <kbd>Feed order</kbd> or
  <kbd>Title</kbd>. A day the digest ranked opens best first.

#### Results

| Result | Meaning |
|---|---|
| New | Not ranked yet: the digest is off or has not run. |
| Kept | In the digest: ranked among the best, or scored 7 or more by the language model. |
| Maybe | In the digest: the language model scored it 5 or 6. |
| Dropped | The language model scored it below 5. |
| Skipped | Ranked below the papers kept. |
| No answer | Sent to the language model, but its answer could not be read. |
| Spot check | A mark beside a result: ranked lower, but sent to the language model anyway to check the ranking. |

Skipped and Dropped papers stay on the Feeds tab, so you can check what
the ranking and the language model left out.

### Digests

The Digests tab shows one digest per day. It appears while the digest is
on, or while there are digests from earlier days. The calendar shows the
days with a digest and how many papers each one kept. Each day has three
views: <kbd>List</kbd>, <kbd>Ranking map</kbd> and <kbd>Export</kbd>.

#### The day's list

In a screened digest, the Kept papers come first, then the Maybe ones.
Each has the language model's reason, the abstract, a <kbd>Copy DOI</kbd>
button and a link to the paper. In a ranked digest, the papers are listed
best fit first, each with the interest it fits best.

![A screened digest: the calendar of digests on the left; on the right the papers the language model kept, each with its reason.](help-images/digest.webp)

- <kbd>Show</kbd>, <kbd>Journal or feed</kbd>, <kbd>Interest</kbd>,
  <kbd>Tag</kbd>, <kbd>Search</kbd>: narrow the list. The filters you see
  depend on the kind of digest. <kbd>Tag</kbd> uses the digest's own tags,
  which are broader than the tags in your paper notes. See Digest tags and
  note tags, under Papers.
- <kbd>Sort</kbd>: <kbd>Best first</kbd>, <kbd>Journal</kbd> or
  <kbd>Title</kbd>.

> **See everything that came in**
> <kbd>Everything fetched for this day</kbd> takes you to the same day on
> the Feeds tab. It shows every paper, kept or not.

#### Ranking map

The Ranking map shows how the day's papers relate to your interests. Each
interest is a corner. A paper sits near the interest it fits best. A paper
that fits two interests equally sits between them, and one that fits none in
particular sits in the middle. The legend under the map explains the
circles.

![The Ranking map of one day: each corner is an interest; filled circles are Kept papers, open ones Maybe, faint ones Dropped.](help-images/digest-map.webp)

- <kbd>Days</kbd>: <kbd>This day</kbd>, 7, 14, 30 or 90 days, or
  <kbd>Dates</kbd> to pick a start and an end date. The range ends on the
  day you're on. A paper from another day shows its day in the side panel.
- <kbd>Papers</kbd>: which papers are drawn: <kbd>All</kbd>, <kbd>Kept and
  Maybe</kbd>, <kbd>Kept</kbd> or <kbd>Maybe</kbd>. A single day starts with
  All. A range starts with Kept and Maybe.
- <kbd>Skipped papers</kbd>: when Papers is set to <kbd>All</kbd>, this
  switch also draws the papers the ranking skipped.
- <kbd>Pull to interests</kbd>: how strongly a paper is pulled to its
  closest interest.
- <kbd>Search</kbd>: finds a paper on the map by its title.

Under the map, Fit per day is a chart of how well the Kept, Maybe, Dropped
and Skipped papers fit your interests, day by day. Each point is the median
of the papers' best fit. When you view a single day, the chart shows the 30
days up to that day. When the lines stay apart, the ranking and the language
model agree. Click <kbd>Table</kbd> under the chart to see the numbers.

> **Map more days**
> Each digest maps its day as it runs. Older days are mapped when you open
> them, for example days from before you set up the digest, or days ranked
> with another ranking model. Mapping a day takes a minute or two. When you
> choose several days, a button maps the missing ones, for example <kbd>Map
> 2 more days</kbd>.

The map needs the ranking model (Settings → Ranking) and your interests.
Home shows a small map of the latest digest; click it to open this view.

#### Export

> **Download digests**
> Choose the days with <kbd>Days</kbd> and a <kbd>Format</kbd>, CSV or
> Markdown. Then click <kbd>Download</kbd>. The line under it says how many
> digests you'll get.

![The Export view: the days, the format and the Download button.](help-images/digest-export.webp)

The CSV file has one row per paper. Its columns are date, result (Kept or
Maybe), title, DOI, journal, tags, reason, score, fit, closest interest,
title only and link.

### Papers

The Papers tab lists your paper notes. It appears when Paper notes is
switched on (Settings → General). It has three views: <kbd>List</kbd>,
<kbd>Tags</kbd> and <kbd>Graph</kbd>.

#### How a paper gets a note

There are two ways to get a note for a paper:

- **Tag it in Zotero**: give the paper the Queued tag, `note-queued` unless you changed it. The app writes the note the next time Paper notes runs.
- **Select it in the app**: on the Papers tab, select papers and get their notes at once. See Get notes now, below.

Paper notes runs at 09:00 each day, unless you change the time in
Settings → Jobs. To start it now, click <kbd>Run now</kbd> there.

Each note takes about 2 minutes. The paper's status shows where it is:
Queued, In progress, then Has note. If something goes wrong it shows Failed,
with the reason.

#### The list

Each row is one paper that has a note or is waiting for one. Click a title
to open the note.

![The Papers list: the filters at the top, then each paper with its status: Queued, or the note's details and tags.](help-images/papers.webp)

- <kbd>Show</kbd>: which papers are listed: <kbd>All</kbd>, <kbd>Has
  note</kbd>, <kbd>Queued</kbd>, <kbd>In progress</kbd>, <kbd>Failed</kbd>,
  or <kbd>No note</kbd>. No note lists the papers in your Zotero library
  that have no note.
- <kbd>Summary</kbd>, <kbd>Tag</kbd>, <kbd>Collection</kbd>, <kbd>Year</kbd>:
  narrow the list.
- <kbd>Stars</kbd>: shown if you rate papers with star tags in Zotero.

> **Get notes now**
> To get notes without waiting for the next run:
>
> 1. Set <kbd>Show</kbd> to <kbd>No note</kbd>. The list now shows the
>    papers in your Zotero library that have no note, most recently changed
>    first. The search box, <kbd>Collection</kbd> and <kbd>Year</kbd> help
>    you find the ones you want.
> 2. Select up to 10 papers. You can't select a paper that has no PDF, or
>    one in a collection you excluded in Settings → Zotero. The list shows
>    the reason.
> 3. Click the <kbd>Write notes</kbd> button, next to the search box.
>
> ![Select papers on the Papers list: a box on each paper to select it, and Write notes and Export for the selected ones.](help-images/papers-select.webp)
>
> The app writes the notes one after another. A paper that is Queued or
> Failed also has its own <kbd>Write note</kbd> button.
>
> - Just added a paper to Zotero and it isn't listed? Wait for Zotero to
>   sync it, then click <kbd>Check now</kbd>. The button appears when
>   nothing matches your search.
> - <kbd>Highlight the PDF</kbd>, next to <kbd>Write notes</kbd>: when
>   selected, the language model's highlights are also added to the PDF in
>   Zotero. Deselect it to keep them in the note only. The box starts
>   selected when Highlights in Settings → Zotero is set to In the note and
>   on the PDF. When Highlights there is set to Off, the box doesn't appear.
> - Notes written this way don't count towards <kbd>Notes per run</kbd> in
>   Settings → Zotero.

> **Export notes**
> Choose a format under <kbd>Export</kbd>: <kbd>Markdown, as in the
> folder</kbd>, <kbd>Plain Markdown</kbd>, <kbd>HTML pages</kbd>, or
> <kbd>Zotero item keys, CSV</kbd>. Then click the download button. It
> downloads all the papers listed, or only the ones you selected after
> <kbd>Select papers</kbd>. The CSV lists each paper's Zotero key,
> citekey, note file, title and DOI.

> **When a citekey changes**
> A note's file is named after the paper's citekey, for example
> `smith2020.md`. The citekey can change in Zotero, for example when you
> correct the author or the year. It can also change when you merge two
> copies of a paper and keep the one with a different citekey. The note
> stays linked to the paper, but
> the file keeps its old name.
>
> When that happens, <kbd>Rename notes</kbd> appears above the list. Open it
> to see each old and new name. Then click the button below them, for
> example <kbd>Rename 3 notes</kbd>. Links to these notes in your other
> notes and digests are updated too.
>
> Under Important citations, a note can link to a paper that has no note of
> its own. When such a paper's citekey changes, Rename notes offers
> <kbd>Update links</kbd> to fix those links.

#### A note's page

![A note's page: the paper's details and buttons at the top, the contents on the left, then Key takeaways and the Highlights.](help-images/note.webp)

- You can edit Key takeaways, the tags and My notes. To edit the tags, click
  <kbd>Edit tags</kbd>. Everything else comes from Zotero or the
  language model.
- To correct the title, authors or other details, change them in Zotero.
  The note is updated the next time Paper notes runs.
- Important citations lists two or three works the paper builds on. A work
  in your Zotero library is linked by its citekey. Other works show their
  authors, year and title, with a link to the DOI when there is one.
- Highlights shows every highlight on the PDF in Zotero. Yours come with
  your comments, and the language model's are marked 🤖.
- Each result, and each claim under Claims, ends with the page it comes
  from. Click the page to open the PDF at that page in Zotero. The quoted
  sentences are in the Sources box under the section, which starts closed.
  If a sentence couldn't be found in the PDF, its item ends with "⚠ not
  found in the PDF". Check that item against the paper. The box title says
  how many were found, for example "Sources (5 of 6 found)". Older notes
  have no pages or Sources box until you rewrite them.

![The Claims in a note's Critical assessment: each claim, whether the paper's data support it, and the page it comes from.](help-images/note-claims.webp)

- <kbd>Cited by</kbd> opens Semantic Scholar's list of the papers that cite
  this one. The note file has the same link in its Info line, so you can use
  it in your notes app too.

You don't have to queue a paper to get a note. If you highlight a paper in
Zotero yourself and it has no note yet, the next run makes one with the
paper's details and your highlights. Later runs add any new highlights.
These notes don't use the language model, so they have no summary, and the
list marks them No summary. To list only these, set <kbd>Summary</kbd> to
<kbd>No summary</kbd>.

> **Add a summary to such a note**
> To have the language model fill in one of these notes, click <kbd>Write summary</kbd>. You'll find it on the note's row in the list and on its page. The language model reads the PDF and adds Key takeaways, What the paper reports, Critical assessment, and Keywords and References. It also adds tags and its own highlights. Anything you wrote in the note moves to My notes.

> **Rewrite a note**
> If a note came out poorly, or was written by an older model, click
> <kbd>Rewrite note</kbd> on its page. The language model writes the note
> again from the PDF. Your My notes section, highlights and comments stay.
> The Key takeaways section and the tags are written again too, unless you
> select <kbd>Keep the Key takeaways section and the tags as they are</kbd>.
>
> With <kbd>Highlight the PDF</kbd> selected, the language model's old
> highlights on the PDF are replaced by the new ones. A highlight you
> commented on stays.

<kbd>Write summary</kbd> and <kbd>Rewrite note</kbd> change a note that
already exists. Before they do, the app saves the old version in the
`replaced_notes` folder, in the app folder. It stays there for 30 days, in
case you want it back.

#### Tags

The <kbd>Tags</kbd> view lists the tags in your notes: how many notes have
each one, when it was last used, and which tags it often appears with. It
also points out tags that are probably the same, such as a singular and a
plural. Changes here affect only the tags in your notes, not the tags in
Zotero.

When the language model writes a note, the app shows it the tags you already
use. That way it reuses them instead of inventing new ones.

> **Digest tags and note tags**
> The digest and the paper notes have separate tags, on purpose. A digest
> gives each paper 2 or 3 broad tags, so you can scan a day's papers by
> topic. A note gives its paper 4 or 5 more specific tags, which describe
> what that paper is about. Each set grows from its own past tags: digest
> tags from your recent digests, note tags from your other notes. Both are
> written the same way, for example `division-of-labour`, so a topic in both
> has the same name. The <kbd>Tags</kbd> and <kbd>Graph</kbd> views show
> only note tags.

![The Tags view: each tag with how many notes have it, when it was last used, and the tags it often appears with.](help-images/tags.webp)

> **Rename, merge or remove a tag**
> Click <kbd>Rename</kbd> to give a tag a new name. Renaming it to a tag
> that already exists merges the two. <kbd>Remove</kbd> takes a tag off
> every note. Before anything changes, you see which notes will change.
> Recent changes lists the last ten changes, each with an <kbd>Undo</kbd>
> button.

> **Let the language model suggest merges**
> <kbd>Suggest merges</kbd> sends your tag list to the language model. It
> proposes groups of tags to merge, each with the name to keep and a
> reason. Accept or reject each group, or pick another name. Then click the
> button that applies them, for example <kbd>Apply 2 accepted groups</kbd>.
> Each merge appears under Recent changes, where you can undo it. Groups you
> reject aren't suggested again. The tag merge prompt is in Settings →
> Language model → Prompts.
>
> If you already have a list of merges, save it as `tag-merges.csv` in the
> app folder, with one `from,to` pair per row. Then click <kbd>Import
> merges</kbd>.

#### Graph

The <kbd>Graph</kbd> view draws your tags as a network. Each circle is a
tag, larger when more notes have it. A line joins two tags that appear on
the same notes. The more notes they share, the thicker the line, and the
closer the two tags sit. Tags that often appear together form groups.
The eight largest groups are coloured, and the side panel lists them all.
Nothing in this view changes your notes.

![The Graph view: tags as circles, joined by lines when they appear on the same notes; the controls are above it and the groups at the side.](help-images/graph.webp)

Click a tag to see its notes and the tags it shares notes with. Click a line
to see the notes that have both tags. You can also type a tag in the
search box and press Enter. <kbd>Colour groups</kbd> turns the colours on or
off.

Six numbers shape the drawing. Click <kbd>Layout</kbd> to show them:

- <kbd>Minimum notes</kbd>, <kbd>Minimum shared notes</kbd>: hide rare tags
  and weak links. They start at 3 and 2. The page says what is
  hidden.
- <kbd>Minimum overlap</kbd>: lines below this overlap are drawn faint and
  don't pull their tags together.
- <kbd>Spread</kbd>: pushes the tags apart.
- <kbd>Pull between tags</kbd>: pulls linked tags together.
- <kbd>Label threshold</kbd>: only tags on at least this many notes show
  their name.

The view's settings are kept in the page's address, so you can bookmark it.

## Settings

Each settings page is made of panels. A panel shows the saved values. To
change them, click <kbd>Edit</kbd>, then <kbd>Save</kbd>. <kbd>Cancel</kbd>
leaves them as they were. Switches above the panels turn a whole feature on
or off, and take effect at once. While a feature is off, its panels are
greyed out.

![A panel after clicking Edit: its values can be changed, then saved with Save or left as they were with Cancel.](help-images/settings-zotero-edit.webp)

Passwords and keys are saved as soon as you click <kbd>Store</kbd>. Some
panels have a <kbd>Test</kbd> button next to <kbd>Save</kbd>. It tests what
you entered before you save. Settings you make in the app override the
config file.

### General

![Settings → General: the switches for the digest and paper notes, and the other general settings.](help-images/settings-general.webp)

Under Modules: Feeds is always on. You turn the other two on or off here.

- <kbd>Digest</kbd>: picks the papers from your feeds by how well they fit
  your interests. While it is on, choose the <kbd>Kind of digest</kbd>:
  <kbd>Ranked</kbd> or <kbd>Screened</kbd>. In a ranked digest, each day's
  papers are ordered by how well they fit your interests, and the best form
  the daily digest. In a screened digest, a language model then reads the
  best papers' abstracts and marks each Kept, Maybe or Dropped. Both need
  the ranking model. Screened also needs the language model. The digest runs
  after each scheduled run of Fetch feeds.
- <kbd>Paper notes</kbd>: writes a note for each paper you tag in Zotero,
  using a language model. Switching it on adds the Papers tab and the Paper
  notes job. It needs Zotero and the language model. It works with or
  without the digest.

The other panels:

- <kbd>Theme</kbd>: <kbd>System</kbd>, <kbd>Light</kbd> or
  <kbd>Dark</kbd>, for this browser. The sun and moon in the header switch
  between light and dark.
- The Papers list panel: <kbd>Tags shown</kbd>, <kbd>Zotero tags never
  shown</kbd> and <kbd>Read ⭐ tags as a rating</kbd> set what the Papers tab
  shows.
- Control, at the end: <kbd>Start when you sign in</kbd>, and
  <kbd>Restart</kbd>, <kbd>Quit</kbd>, <kbd>Reset</kbd> and
  <kbd>Uninstall</kbd>. See Stop, restart, reset or uninstall.

#### Import and export

Use the Import and export panel to copy your interests, screening criteria,
prompts and tags to another computer, share them with a colleague, or start
from an example. Imported tags become your starting tags: the topic tags a
screened digest uses until it has tags of its own. They don't change the
tags in your paper notes.

> **Import settings**
> Under Import, click <kbd>Choose file</kbd> to pick a file exported from
> LiteratureScout. To start from the example, click <kbd>Preview</kbd>
> beside Example: Social insects. The preview lists each part and says
> whether it replaces yours. Select the parts you want. Then click the
> button that imports them, for example <kbd>Import 3 parts</kbd>.
>
> Nothing changes until you click that button. A part for a module that is
> off starts deselected, for example the screening criteria while the digest
> is not Screened. If you import it anyway, it is kept and used once the
> module is on. Starting tags also start deselected once your digests have
> tags of their own, because those are used instead.
>
> Imported text becomes yours. You can edit it like your own, and app
> updates never change it. Until you have changed every imported part, the
> panel says what you imported. <kbd>Undo</kbd> puts back what you had
> before.

![Import and export with the Social insects example open: each part with a box to select it, what it holds, and whether it replaces yours.](help-images/settings-templates.webp)

> **Export settings**
> Under Export, the <kbd>Export</kbd> button saves your interests, screening
> criteria, prompts and tags as a file. The tags are the ones your digests
> use, or your starting tags if your digests have none yet. Parts left at
> Default are not included. That way the other computer has its own
> defaults, which update with the app.

### Feeds

This page lists the feeds that Fetch feeds reads, grouped in sections. Each
row shows how the feed did in the last run. <kbd>Status</kbd> is OK or the
error code. <kbd>Entries</kbd> is how many items the feed had,
<kbd>New</kbd> how many of them were new papers, and <kbd>Last OK</kbd> when
it last worked.

The sections start closed, each with how many feeds it has and how many
failed. Click a section's name to open it. The app remembers which ones you
opened. While <kbd>Show</kbd> or <kbd>Search</kbd> narrows the list, every
section is open.

![Settings → Feeds: the feed list with its sections closed, each with its number of feeds and failures, and the Feed history and Look-ups panels below.](help-images/settings-feeds.webp)

- A feed's switch pauses it. Fetch feeds skips a paused feed. If you may
  want a feed back later, pause it instead of removing it.
- The pencil button renames a feed or moves it to another section. The bin
  button removes it.
- Click a number in the New column to see what that feed delivered over the
  last 7, 30 or 90 days.
- <kbd>Show</kbd> and the search box narrow the list. Show can be
  <kbd>All</kbd>, <kbd>Failing</kbd> or <kbd>Paused</kbd>.

> **If a feed is missing papers**
> A feed lists only the newest papers, for example the last 30. The journal
> sets this number, and the app can't change it. If the journal adds more
> than that to the feed between two checks, the oldest drop off before the
> app sees them. With <kbd>Check busy feeds every hour</kbd> on, busy and
> new feeds are checked every hour, so this is rare. See Jobs.
>
> When none of a feed's papers had been collected before, the app marks the
> feed in Settings → Feeds, and the Feeds tab says so.
>
> This also happens when a journal puts out a new issue: all its papers
> appear in the feed at once. Then nothing is missing. To check if this is
> the case, open the journal's website and compare its latest papers with
> the feed's papers on the Feeds tab. If papers from the days since the
> previous run are not on the Feeds tab, the feed missed them.
>
> A feed for a narrower topic misses fewer papers. For example, nature.com
> has a feed for each subject, such as Animal behaviour:
> `https://www.nature.com/subjects/animal-behaviour.rss`. For a feed from a
> PubMed search, narrow the search so that it finds fewer papers a day.

> **Add a feed**
> Click <kbd>Add feed</kbd>, paste a journal's web page, feed address or ISSN, and
> click <kbd>Find feed</kbd>. The app lists the feeds it finds at that
> address, with their titles, number of entries and newest entry. Pick one,
> choose a <kbd>Section</kbd>, and click <kbd>Add</kbd>.
>
> If the app finds no feed, see Finding feeds below.

![Add feed opened: the address box and Find feed.](help-images/settings-feeds-add.webp)

> **Undo a change**
> Every change to the feed list is kept as a version. The <kbd>History</kbd>
> button lists the changes, newest first. Each entry is the list as it was
> after that change. <kbd>Compare with current list</kbd> shows what
> differs. <kbd>Restore this version</kbd> puts that list back. The newest
> entry is the current list.

Two panels below the list set how the papers are fetched:

- <kbd>Feed history</kbd>: how many days the Feeds tab keeps each day's
  papers. Digests are never deleted.
- <kbd>Look-ups</kbd>: how the app fills in information missing from the
  feeds. When a feed gives no abstract, Fetch feeds asks Europe PMC, then
  OpenAlex. It asks Crossref for each paper's journal.
  - <kbd>Contact e-mail</kbd>: optional, but recommended. It is sent with
    each request to Europe PMC and OpenAlex. These services like to know
    who is asking.
  - <kbd>Wait for a look-up</kbd>: how long to wait for Crossref, Europe PMC
    or OpenAlex to answer. It starts at 10 seconds.
  - <kbd>Give up on slow services</kbd>: after this many failures in a row,
    the app stops using that service for the rest of the run. That way a
    slow service can't hold up the run. It starts at 3. The next run tries
    the service again. When this is off, the app keeps trying every service
    for every paper.

#### Finding feeds

A feed lists a journal's newest papers. Every morning, Fetch feeds collects
the new papers from all your feeds. Fetch feeds also looks up the abstracts
that a feed leaves out. If the digest is on, the digest then ranks the new
papers.

**1. Paste the journal's home page.** Click <kbd>Add feed</kbd>, paste the
address of the journal's home page and click <kbd>Find feed</kbd>. For
example, for `https://www.nature.com/ncomms` the app finds the feed of
Nature Communications. If the app finds more than one feed, choose the one
with the newest papers.

**2. If the app finds no feed on the home page, look on the journal's
website.** From the journal's home page, find the orange RSS icon, or a link
called **RSS**, **Feeds**, **Subscribe** or **Alerts**. Such links are often
at the bottom of the page. The link usually takes you to a page that lists
the journal's feeds. Paste the address of that page into Add feed, and the
app finds the feeds on that page.

Some sites block the app from their home page, but not from their other
pages. For example, the Journal of Experimental Biology blocks the app from
its home page. On the journal's website, click **Sign up for alerts**, then
**RSS**. Paste the address of that page into Add feed:
`https://journals.biologists.com/jeb/pages/rss`.

If the app can't open the page of feeds either, copy the link of one feed
instead. Right-click the feed's link and choose **Copy link**. Then paste
the link into Add feed.

**3. If the feed is blocked too, use Crossref.** Some publishers also block
apps from their feeds. The app then says that the feed blocks automated
fetches. For a feed already on your list, Fetch feeds shows an HTTP 403
error. You can fetch papers from such a journal through Crossref, which
registers paper DOIs.

Click <kbd>Add feed</kbd> and paste the journal's ISSN. For example, the
ISSN of the Annual Review of Ecology, Evolution, and Systematics is
`1545-2069`. You'll find the ISSN on the journal's website, usually under
About. The first time, Fetch feeds collects the papers of the last 60 days.
After that, each run collects all papers that are new since the one before.
If Crossref has no abstract for a paper, Fetch feeds looks one up, as for
any feed.

**4. To create your own feed for a topic, turn a PubMed search into a
feed.**

1. Search for your topic on pubmed.ncbi.nlm.nih.gov, for example social
   networks.
2. Click **Create RSS** under the search box.
3. Choose how many papers the feed lists under **Number of items
   displayed**. Base the number on how many papers on your topic come out
   in a day, up to the maximum of 100 that PubMed allows.
4. Click **Create RSS**, then **Copy**.
5. Paste the address into Add feed.

PubMed lists a paper a few days to a few weeks after the journal publishes
the paper.

**Other topic feeds.** Some publishers have a feed for each subject. For
example, nature.com has a feed for animal behaviour:
`https://www.nature.com/subjects/animal-behaviour.rss`. bioRxiv lists its
subject feeds at `https://www.biorxiv.org/alertsrss`. The app can't open
that page, so right-click the subject you want and choose **Copy link**.
Then paste the link into Add feed.

### Interests

The digest ranks papers by how well they fit your interests. Add each
interest as a short name and a sentence or two. A paper only has to fit one
interest well, so keep them broad.

![Settings → Interests: each interest with its name and statement, and the priority of one that counts less.](help-images/settings-interests.webp)

- <kbd>Examples from other fields</kbd>: shows one interest from each of
  five fields, as examples of how to write them.

![Examples from other fields opened while editing the interests: one interest from each of five fields, its name and its statement.](help-images/settings-interests-examples.webp)

- <kbd>Add an interest</kbd>: adds one, with a <kbd>Name</kbd>, a
  <kbd>Statement</kbd> and a <kbd>Priority</kbd>.
- <kbd>Priority</kbd>: <kbd>High</kbd>, <kbd>Normal</kbd> or <kbd>Low</kbd>.
  With High, papers that fit this interest a little less well still make the
  digest. With Low, a paper has to fit it more closely. In the ranking, the
  app multiplies a paper's fit to the interest by about 1.15 for High, 1 for
  Normal and 0.85 for Low. The priority changes only the ranking.

The Screening criteria panel holds what the language model looks for when it
screens papers. The app uses it only when the digest is Screened.

- <kbd>Criteria</kbd>: <kbd>Made from your interests</kbd> builds the
  criteria from your interests. <kbd>Custom</kbd> lets you edit the text.
  <kbd>Load from file</kbd> and <kbd>Save as file</kbd> let you work on the
  text as a .md or .txt file. Either way, your interests still decide the
  ranking.
- <kbd>Starting tags</kbd>: topic tags for the first digests, for example
  `division-of-labour`. If more than one, give a comma-separated list. If you
  leave it empty, the language model picks the first tags itself. Once your
  digests have tags of their own, those are used instead, and the panel says
  so. They are for the digest only. Paper notes have their own tags.
- <kbd>Screening prompt in use</kbd>: shows the full text the language
  model gets. It is the screening prompt from Settings → Language model →
  Prompts, with your criteria in it.

### Ranking

The ranking model orders each day's papers by how well they fit your
interests, and keeps the best for the digest. It is a small model made for
comparing texts, called an embedding model. It is not the language model.

![Settings → Ranking: where the ranking model runs, and how many papers the ranking keeps each day.](help-images/settings-ranking.webp)

The Ranking model panel:

- <kbd>Where it runs</kbd>: <kbd>On this computer</kbd> is the usual choice.
  It uses Ollama, LM Studio or another tool, on this computer or a server in
  your lab. It is free and private, and works offline. <kbd>Cloud
  account</kbd> uses a provider such as OpenAI instead, with an API key.
  Each day's titles and abstracts then go to the provider.
- <kbd>Provider</kbd>: on this computer, Ollama or LM Studio. With a cloud
  account, OpenAI, Mistral, Gemini or Voyage AI. Choosing one fills in the
  <kbd>Server address</kbd> and a default model. You can change the address,
  for example for Ollama on another computer. For another tool, choose
  <kbd>Custom</kbd> and enter its address, up to and including `/v1`.
- <kbd>Model</kbd>: the name of the embedding model. With Ollama, the
  recommended one is `qwen3-embedding:8b`. It needs about 5 GB. Get it once,
  in a terminal: `ollama pull qwen3-embedding:8b`. For a smaller model, use
  `embeddinggemma`. At OpenAI, use for example `text-embedding-3-small`.
- **API key**, with a cloud account: paste the key and click
  <kbd>Store</kbd>. Store saves it in your computer's password store, not in
  the app's files. On Windows that is Credential Manager, on macOS Keychain,
  and on Linux Secret Service. If you already stored a key for the same
  provider on the Language model page, the app uses it here too. To read the
  key from an environment variable instead, enter the variable's name under
  <kbd>Environment variable</kbd>.
- <kbd>Test</kbd>: next to <kbd>Save</kbd> while you edit. It compares
  "division of labour in social insects" with "ants" and with "lemon
  cake", and shows how long that took. Ants should score clearly higher
  than lemon cake. The first test also loads the ranking model, so it takes
  longer.

> **If Test fails**
>
> - "Could not reach" the server: start Ollama. Open the Ollama app, or run
>   `ollama serve` in a terminal. In LM Studio, start the local server: on
>   the Developer tab, click Start Server.
> - Ollama does not have the model: run `ollama pull` with its
>   name, for example `ollama pull qwen3-embedding:8b`.

The Papers kept panel:

- <kbd>Papers kept per day</kbd>: how many papers the ranking keeps each
  day, best fit first. Only papers with an abstract count. In a ranked
  digest, these papers are the digest. In a screened digest, the language
  model reads them next. Be generous here, because the language model sees
  only these.
- <kbd>Spot checks</kbd>: used only when the digest is Screened. Each day, a
  few papers ranked lower go to the language model anyway. They are marked
  Spot check on the Feeds tab. The digest's day line says how many were
  "found by spot checks". If spot checks often find papers, the ranking is
  missing papers you want.
- <kbd>Never skip title-only papers</kbd>: without an abstract, the ranking
  can't judge a paper well. When this is on, these papers go through too, on
  top of the number above. A Ranked digest lists them. In a Screened digest,
  the language model judges them by their title.

> **Try your interests on a past day**
> Under Preview on a past day, choose a <kbd>Day</kbd> and click
> <kbd>Preview ranking</kbd>. The app ranks that day's papers again with
> your current interests and settings. Nothing is saved. Use it to tune your
> interests against real papers. You can preview only days the digest has
> ranked.

#### When the ranking is slow

Ollama runs a model on the graphics card, the GPU, when it fits in the free
graphics memory. Otherwise it runs on the processor, the CPU, which is many
times slower. Programs left open, such as notebooks or an editor, can hold
that memory. The app can't free that memory, but Home tells you when the
ranking ran on the CPU and how much GPU memory was free. For example: "the
ranking ran on the CPU, 41 min; the GPU had 1.2 GB free". Close those
programs before the scheduled run, or choose a smaller model.

If the app can't reach the ranking model during a screened digest, the
language model reads the papers in the order they came in, up to <kbd>Papers
kept per day</kbd>. Home says when this happened.

### Language model

The language model screens the papers for the digest and writes paper
notes.

![Settings → Language model: where the language model runs, its name, and the Test button.](help-images/settings-llm.webp)

The Model panel:

- <kbd>Where it runs</kbd>:
  - <kbd>On this computer</kbd>: Ollama, LM Studio or another tool, on
    this computer or in your lab. It is free and private, and works
    offline.
  - <kbd>Cloud account</kbd>: a paid account with a provider such as
    OpenRouter, OpenAI or Anthropic. You paste its API key once, and it is
    kept on this computer.
  - <kbd>Command-line tool</kbd>: Claude Code, Codex or Gemini CLI,
    already signed in on this computer with your subscription.
- <kbd>Provider</kbd>: choosing one fills in the <kbd>Server address</kbd>
  and a default model. On this computer, you can choose Ollama, LM Studio or
  llama.cpp. With a cloud account, you can choose OpenRouter, Anthropic,
  OpenAI, Mistral, DeepSeek, Groq and Gemini. For another server, choose
  <kbd>Custom</kbd> and enter its address, up to and including `/v1`.
- <kbd>Model</kbd>: the name of the language model, for example
  `qwen3:14b` or `anthropic/claude-sonnet-4.5`. With Ollama, `qwen3:14b`
  is the recommended one, and `qwen3:8b` a smaller one. Get it
  once, in a terminal: `ollama pull qwen3:14b`. A small model is enough
  for screening. A note needs a model that can read a whole paper, with a
  context window of 32k tokens or more.
- **API key**, with a cloud account: as in Settings → Ranking. A key stored
  for the same provider is used on both pages.
- <kbd>Test</kbd>: next to <kbd>Save</kbd> while you edit. It sends a
  one-line prompt and shows the reply and how long it took. If it could
  not reach the server, start Ollama or LM Studio's local server, as for
  the ranking model.

With a command-line tool, choose the <kbd>Command</kbd>: <kbd>Claude
Code</kbd>, <kbd>Codex</kbd>, <kbd>Gemini CLI</kbd> or <kbd>Custom
command</kbd>. Then enter the <kbd>Model</kbd> the tool uses, for example
`sonnet`. The tool has to be installed and signed in on this computer. The
provider's terms of use apply when the app uses your subscription. When
`ANTHROPIC_API_KEY` is set on your computer, Claude Code bills that key
instead of your plan. So the app hides the key from Claude Code. To pay with
an API key instead, choose <kbd>Cloud account</kbd>, then Anthropic.

> **The commands the app runs**
> The prompt goes to the command's standard input:
>
> - Claude Code: `claude -p --output-format text --no-session-persistence
>   --tools "" --model {model} --system-prompt {system}`
> - Codex: `codex exec --model {model} --skip-git-repo-check -`
> - Gemini CLI: `gemini -m {model} -o text -p "Answer the request above."`
>
> For <kbd>Custom command</kbd>, enter the <kbd>Command template</kbd>
> with one argument per line. `{model}` is replaced by the <kbd>Model</kbd> and
> `{system}` by the opening instructions. The prompt goes to standard
> input, unless a line contains `{prompt}`. Without `{system}`, the opening
> instructions go before the prompt.

The Advanced panel:

- <kbd>Answer format</kbd>: the app needs the language model's answers in a
  fixed form. <kbd>Auto</kbd> asks the server to keep to that form. If the
  server refuses, Auto describes the form in the prompt instead. <kbd>In the
  prompt</kbd> only describes it, for servers that handle the first way
  badly. <kbd>Enforced</kbd> always asks the server and never falls back. If
  Test or screening fails with Unexpected answer, choose In the prompt.
- <kbd>Context window (tokens)</kbd>: must match the context window set on
  the server. The app doesn't change the server's setting. It uses the
  number to decide how many papers go into one screening request and how
  much of a paper a note gets.
- <kbd>Time limit (seconds)</kbd>: for each request to the language model.
  If screening a batch of papers takes longer, the app splits the batch in
  two and tries once more before marking those papers No answer.
- <kbd>Model for the digest</kbd>: optional. A different model for
  screening, for example a smaller, faster one. Leave it empty to use the
  <kbd>Model</kbd> above. The Model above always writes the notes.
- <kbd>Temperature</kbd>: how much the answers vary.

> **Change the prompts**
> The Prompts panel holds the <kbd>Screening prompt</kbd>, the <kbd>Note
> prompt</kbd> and the <kbd>Tag merge prompt</kbd>. Each is
> <kbd>Default</kbd>, the app's own text, or <kbd>Custom</kbd>. To change
> one, choose Custom, then click <kbd>Show text</kbd> to open the editor. It
> starts from the current text. Keep the placeholders in curly braces,
> because that is where the app puts the content. In the screening prompt,
> `{criteria}` is where your screening criteria from Settings → Interests
> go. To include a brace, write `{{` or `}}`. You can't change the first
> line or the answer format, because the app needs the answer in that
> format. <kbd>What stays fixed</kbd> shows them.
>
> <kbd>Reset to default</kbd> undoes your changes. <kbd>Load from file</kbd>
> and <kbd>Save as file</kbd> let you work on the text in your own editor.
> <kbd>Screening prompt in use</kbd> shows the whole prompt the language
> model would get, filled in with the latest day's papers. The other two
> prompts have the same button.

### Zotero

With Zotero connected, the app shows which papers are already in your
library, and finds the papers you tag for notes.

![Settings → Zotero: your library and when it was last checked, the note queue, the account, and the Workflow panel.](help-images/settings-zotero.webp)

> **Connect Zotero**
> On zotero.org, go to Settings → Security → Applications. Your user ID is
> at the top of that page. Click Create new private key to make an API key.
> Allow library access. Also allow write access if the app should change
> tags or add highlights. Enter the user ID and the key under Account, and
> click <kbd>Store</kbd> for each. Store saves them in your computer's
> password store, not in the app's files.

The top of the page shows your <kbd>Library</kbd>, when it was <kbd>Last
checked</kbd>, and the <kbd>Note queue</kbd>. The app checks your library in
the background, as often as <kbd>Automatic check</kbd> in the Library panel
says. <kbd>Check now</kbd> checks it at once. <kbd>Reload the whole
library</kbd> reads all of it again.

While the Zotero app is open on your computer, LiteratureScout reads your
library from it. This is faster and has no limit on requests. The <kbd>Read
from Zotero on this computer</kbd> switch controls this, and it starts on.
When Zotero is closed, the app reads your library on zotero.org instead. A
change you made in Zotero then shows up only after Zotero has synced it.
Tags and highlights are always written through zotero.org. Last checked says
which source was used.

> **If Zotero on this computer does not answer**
> The page says so under the switch. In Zotero, open Settings → Advanced
> and select <kbd>Allow other applications on this computer to communicate
> with Zotero</kbd>.

The Workflow panel sets how Paper notes uses your Zotero tags:

- <kbd>Queued</kbd>: the tag that asks for a note. It starts as
  `note-queued`. Tag a paper with it, and the next Paper notes run writes
  its note.
- <kbd>Move the workflow tags</kbd>: lets the app change a paper's tag in
  Zotero as its note is written, from Queued to <kbd>In progress</kbd>, then
  to <kbd>Has note</kbd> or <kbd>Failed</kbd>. These tags start as
  `note-in-progress`, `note-done` and `note-failed`, and you can rename them
  to match your own tags. The app never adds or removes any other tag. The
  switch starts off. While it is off, the app changes no tags, and the
  papers stay queued.
- <kbd>Highlights</kbd>: the passages the language model picks from the
  paper. <kbd>Off</kbd>: the note gets no highlights from the language
  model. <kbd>In the note</kbd>: they are listed in the note. <kbd>In the
  note and on the PDF</kbd>: they are also added to the PDF in Zotero, as
  coloured highlights. When a note is rewritten, the language model's
  highlights are replaced, except those someone commented on.
- <kbd>Highlight tag</kbd>: the tag on the highlights the language model
  adds to the PDF. It starts as `model-highlight`. The app uses it to tell
  those highlights from yours. If you change it here, rename the tag in
  Zotero too.

The Library panel:

- <kbd>Excluded collections</kbd>: papers that are only in these
  collections, or their subcollections, never get a note and don't appear in
  the app. A paper that is also in another collection still does. Enter a
  collection as Zotero shows it from the top, for example `Teaching` or
  `Projects/Old`. If more than one, give a comma-separated list.
- <kbd>Automatic check</kbd>: how often, in minutes, the app checks your
  library. When off, it checks only when you click <kbd>Check now</kbd>.

The Paper notes panel:

- <kbd>Notes per run</kbd>: the most notes a run writes. The rest wait for
  the next run.
- <kbd>Time to clear the queue</kbd>: how long the papers queued now will
  take.
- <kbd>Failure limit</kbd>: after this many failures, a paper gets the
  Failed tag.
- <kbd>Paper length sent (tokens)</kbd>: how much of the paper the language
  model gets. A longer paper loses its reference list first, then its end,
  which usually holds acknowledgements and funding. Set it about 8,000
  tokens below the language model's context window.

Paper notes works through the queue newest first, by when you added the
paper to Zotero. Each run time you set for Paper notes in Settings → Jobs is
one run. For example, four run times with <kbd>Notes per run</kbd> at 5
write up to 20 notes a day. Each note is one request to the language model
on your account or subscription. So these two settings decide how many
requests Paper notes makes.

If a run stops halfway, for example because the computer was switched off,
its paper goes back to Queued. This happens at the next run, once the paper
has been In progress for an hour.

#### Notes for papers already in your library

To get notes for papers you had before you started, give them the Queued tag
in Zotero. You can select many and drag them onto the tag. Or rename a tag
they share to the Queued tag's name, and let Zotero merge the two. New
papers go first, so the older ones fill whatever room each run has left. To
get through them faster, add more run times to Paper notes in Settings →
Jobs, for example 10:00, 13:00, 17:00 and 21:00. Remove them when the queue
is empty. For a few papers, Get notes now on the Papers tab is quicker.

### E-mail

<kbd>Send e-mails</kbd> sends each digest by e-mail as soon as it is
written. It is off on a new install. A digest with no papers isn't sent.

![Settings → E-mail: the switch, the provider, the e-mail address and the recipients.](help-images/settings-email.webp)

The Account details panel:

- <kbd>Provider</kbd>: for Gmail, choose <kbd>Gmail</kbd>. For another
  provider, choose <kbd>Other</kbd> and enter your provider's mail server:
  <kbd>Mail server</kbd>, <kbd>Port</kbd> and <kbd>Security</kbd>.
- <kbd>E-mail address</kbd>: the address that sends the digests and signs
  in to the mail server.
- <kbd>App password</kbd> (Gmail) or <kbd>Password</kbd>: enter it and click
  <kbd>Store</kbd>. For Gmail, use an app password, as described below.
  Other providers mostly take the account password.
- <kbd>Recipients</kbd>: who gets the digest. If more than one, give a
  comma-separated list. Empty sends it to the e-mail address above.

> **A Gmail app password**
> Gmail needs an app password, not your account password.
>
> 1. Turn on 2-step verification for the Google account that sends.
> 2. Open [Google Account → App passwords](https://myaccount.google.com/apppasswords)
>    and create an app password.
> 3. On this page, paste it in the App password field and click
>    <kbd>Store</kbd>.

> **Check it works**
> <kbd>Send a test e-mail</kbd>, next to <kbd>Save</kbd> while you edit,
> sends a test with the values you entered. <kbd>Show preview</kbd>, under
> Preview, shows an example e-mail built from the latest digest. <kbd>Send
> the latest digest</kbd> sends the latest digest now, for example after
> an e-mail failed.

The digest is sent from the <kbd>E-mail address</kbd> above. To send from
another address, set `from_address` under `[email]` in the config file. Then
click <kbd>Restart</kbd> in Settings → General. Do the same if your mail
server's sign-in name is not an e-mail address.

### Notes folder

This page sets where the paper notes and digests are kept.

![Settings → Notes folder: where the notes and digests are kept, and which app opens a note.](help-images/settings-notes-folder.webp)

The Folder panel:

- <kbd>Where</kbd>: <kbd>In the app</kbd>, where a new install starts, or
  <kbd>A folder of your own</kbd>. Choose your own folder if a notes app
  should read the notes too, such as Obsidian, Logseq, Zettlr, Typora or VS
  Code. Notion can't read a folder. For Notion, use Export on the Papers tab
  instead.
- <kbd>Folder</kbd>: the full path of your own folder.
- <kbd>Digests subfolder</kbd>, <kbd>Paper notes subfolder</kbd>: the names
  of the two subfolders.
- <kbd>Move the current notes and digests to the new folder</kbd>: appears
  when you change the folder. When on, the app moves your notes and digests
  there. Switch it off if the new folder already has them, for example
  because you copied them there yourself.

To change the folder, click <kbd>Edit</kbd>, then <kbd>Save</kbd>. The page
says what will happen. Then click <kbd>Move and restart</kbd>, or
<kbd>Switch and restart</kbd>, to move the files and restart the app. If a
job is running, the app waits for it to finish first.

With the <kbd>Editing notes</kbd> switch on, you can edit Key takeaways, the
tags and My notes in the app. The rest of a note comes from Zotero and the
language model.

> **Open notes in another app**
> <kbd>Notes app</kbd>, in the Open in panel, adds a button to each paper
> that opens its note in another app:
>
> - <kbd>Default app</kbd>: the app your computer opens `.md` files with.
> - <kbd>Linked app</kbd>: an app that opens a note from a link.
>   <kbd>Obsidian</kbd> and <kbd>VS Code</kbd> need nothing more. For
>   Obsidian, the app finds the vault your folder is in and shows it on the
>   page. For <kbd>Other</kbd>, enter the app's link in <kbd>Link</kbd>. It
>   must start with the app's own scheme, such as `obsidian://` or
>   `vscode://`. The app fills in these placeholders for each note. `{file}`
>   is the note's path inside the folder without `.md`, for example
>   `Papers/smith.etal_2024`. `{path}` is the note's full path, and
>   `{folder}` the folder's name. For example, Obsidian's link is
>   `obsidian://open?vault={folder}&file={file}` and VS Code's is
>   `vscode://file/{path}`. The other app's documentation says what its
>   links look like.

The notes use Obsidian's style of markdown: folded boxes for highlights,
`[[links]]` between notes, and `%%` around the parts the app rewrites. Other
apps show these as plain text, which still reads fine. Two optional plugins
help. In Obsidian, List Callouts colours each highlight by the symbol at its
start, such as `$`, `?` or `!`. In Zotero, MarkDB-Connect links each paper
to its note.

#### Autocommit

The Autocommit panel, at the bottom of the page, commits and pushes the
digests and notes folders to their git repository once a day. The job starts
off. Switch on <kbd>Schedule the Autocommit job</kbd> to add the job to the
schedule. It then runs at 21:00, unless you change the time in Settings →
Jobs.

![The Autocommit panel in Settings → Notes folder: the switch, the repository and the folders it commits, and the branch.](help-images/settings-autocommit.webp)

The panel shows where git is, the repository the notes folder is in, and
the folders it commits.

- <kbd>Branch</kbd>: commits only while this branch is checked out.
  Nothing is committed on any other branch.
- <kbd>Push after committing</kbd>, <kbd>Remote</kbd>: also send the
  commits to a remote. A failed push is reported, and the commits go out
  with the next push.

<kbd>Show what would be committed</kbd> lists what a run would commit,
without committing. Each commit message counts what changed, for example
"Auto 2026-11-08: 2 new notes, 1 updated notes, 1 digests (4 files)". Only
those folders are committed. Anything else in the repository is left as it
is.

Three settings are only in the config file, under `[autocommit]`:

- `repo`: the repository. Empty uses the one the notes folder is in.
- `paths`: the folders to commit, relative to the repository. If more than
  one, give a comma-separated list. Empty commits the digests and notes
  folders.
- `message_prefix`: the word each commit message starts with. It starts as
  `Auto`.

After changing the config file, click <kbd>Restart</kbd> in Settings →
General.

### Jobs

This page lists the jobs the app runs, and when they run:

- **Fetch feeds**: collects the new papers from your feeds. It starts with a
  run time of 08:00.
- **Digest**: runs after each scheduled Fetch feeds, while the digest is on.
  It ranks every paper fetched since the last digest, and screens them for a
  screened digest. It then writes the digest, e-mails it if that is on, and
  gives each paper its result on the Feeds tab. If a digest fails, its
  papers wait for the next one, so none are lost.
- **Paper notes**: writes notes for the queued papers. When you switch
  Paper notes on, it gets a run time of 09:00. If you remove its times, no
  notes are written until you add one or click <kbd>Run now</kbd>.
- **Autocommit**: when you switch on <kbd>Schedule the Autocommit job</kbd>
  in Settings → Notes folder, it gets a run time of 21:00. As with Paper
  notes, if you remove its times it doesn't run until you add one.

![Settings → Jobs: each job's switch, when it last ran and runs next, and Run now; below, the run times.](help-images/settings-jobs.webp)

Under Schedule, enter one or more times per job, in local time, for example
08:00, 20:00. They apply when you save. <kbd>Run now</kbd> starts a job at
once, after you confirm with <kbd>Run</kbd>. <kbd>Run now</kbd> on Fetch
feeds doesn't start a digest. To make a digest of whatever is waiting, click
<kbd>Run now</kbd> on Digest.

A job's switch takes it off the schedule. Its schedule then says Switched
off. A job that is on but has no run time says Not scheduled. Before its
first run, its last run says Not run yet.

The jobs run inside the app, on Windows, macOS and Linux alike. They run
while the app is running, even with the browser closed. With <kbd>Catch up
missed runs</kbd> on, if the computer was off or asleep at a run time, the
job runs as soon as the app is running again.

The app can check busy feeds every hour, between runs of Fetch feeds.
Fewer papers then drop off a feed before Fetch feeds collects them. The
<kbd>Check busy feeds every hour</kbd> switch under Schedule controls this,
and it starts on. A feed is busy when, on at least 4 of the last 7 days, it
had half or more as many new papers as it lists. New feeds are also checked
every hour, for their first 7 days.

A check sets the new papers aside. Fetch feeds collects them all together
at its next run. The checks don't change the Feeds tab or start a digest.
Settings → Feeds marks the feeds checked every hour with Checked every
hour.

- If a digest's e-mail didn't go out, Last run says 1 warning (e-mail
  failed), and the log says why. <kbd>Send the latest digest</kbd> in
  Settings → E-mail
  sends it once the problem is fixed.
- <kbd>Run now</kbd> on Paper notes first asks Zotero how many papers are
  queued. If none are, it says so instead of starting. A tag you added a
  moment ago counts only after Zotero has synced it. <kbd>Run
  anyway</kbd> runs it regardless.

## Your files

Everything the app writes is in one folder, the app folder. Settings → About
shows where it is. On Windows it is `%LOCALAPPDATA%\LiteratureScout`, on
macOS `~/Library/Application Support/LiteratureScout`, and on Linux
`~/.local/share/literaturescout`.

| | In the app folder |
|---|---|
| Your settings | `settings.json` |
| Notes and digests | `data`, or the folder you chose in Settings → Notes folder |
| Feed list | `data/feeds` |
| Fetched papers | `pool`, one file per day |
| Logs | `local/logs`, `local/state` |

Notes and digests are plain markdown files you can open with any text
editor.

## Privacy

This page lists each service the app can contact. For each one, it says what
the service receives, and whether it can tell the request comes from you.

### Journal feeds

Once a day, the publishers of your feeds see a request from your computer's
internet address, as with any feed reader. The app sends no account, name or
e-mail.

### Abstract and journal look-ups

When a feed gives no abstract for a paper, Fetch feeds asks Europe PMC, then
OpenAlex, using the paper's DOI or title. It asks Crossref for each paper's
journal. ScienceDirect feeds have no DOIs, so for those papers it also asks
Crossref for the DOI. For a Crossref feed, Fetch feeds asks Crossref for the
journal's newest papers. Find feed asks Crossref for a journal's ISSN, using
the journal's name. These services see which paper or journal was asked
about, your internet address, and the contact e-mail, if you entered one in
Settings → Feeds. They don't see your interests. All three are free public
services for research literature, with no account needed.

### Cited by

Nothing is sent until you click <kbd>Cited by</kbd> on a note, or its link
in the note file. Your browser then opens Semantic Scholar's page for that
paper. Semantic Scholar sees the paper's DOI and your internet address, as
with any visit to their site.

### The language model

- **On this computer**: nothing leaves.
- **Cloud account or Command-line tool**: each day, the provider receives
  the titles and abstracts of the papers it screens, and your screening
  criteria, which describe your interests. For a paper note, it also
  receives the full text of that paper and the list of tags you use. All of
  this goes through your account, so the provider knows it is you. The
  provider's rules on data retention apply.

### The ranking model

On this computer, nothing leaves. With a cloud account, or a server on
another computer, that server receives each day's titles and abstracts, and
your interests.

### Zotero

If you connect Zotero, the app reads your library from zotero.org with your
API key, which is tied to your account. While the Zotero app is open on your
computer, the app reads from it instead. Nothing leaves your computer for
those reads. With <kbd>Move the workflow tags</kbd> on, it also changes the
workflow tags of the papers you queued. With <kbd>Highlights</kbd> set to
<kbd>In the note and on the PDF</kbd>, it adds highlights to their PDFs.
Both always go through zotero.org. Nothing else is sent to Zotero.

### E-mail

If you switch on <kbd>Send e-mails</kbd>, each digest is sent from your mail
account to the recipients you listed, through your mail provider. The e-mail
holds the digest's papers and their abstracts. A screened digest also has
the language model's reasons.

### Nothing else

The app doesn't have any account or login features. It also doesn't track
how you use it, check for updates or send crash reports. The app writes only
to the app folder and, if you chose one, to your notes folder.

## Costs and limits

LiteratureScout is free, and so are the services it uses to fetch papers and
fill in abstracts. You pay only for a service you choose to connect:

- A cloud account or a subscription bills the requests the app makes, and
  the provider's terms apply, including any limits on automated use. Check
  the prices and terms before you switch it on. Notes per run in Settings →
  Zotero and the run times in Settings → Jobs set how many requests Paper
  notes makes.
- A model on your own computer or on a server, for example in Ollama or LM
  Studio, uses that machine's processor, graphics card, memory and power.
  The app only sends it requests and checks that it answers. It doesn't
  start, stop or manage the model or the server.

The summaries, assessments, highlights and screening decisions come from a
language model and can be wrong. Check anything important against the paper.

LiteratureScout is provided as is, without any warranty. The licence says
this in full.

## If something is off

- **The app doesn't open in the browser**: the app isn't running. Open the
  LiteratureScout shortcut to start it.
- **A feed shows red**: in Settings → Feeds, hover over its Last OK time to
  see why. HTTP 403 means the publisher blocks automated readers. Try
  another address for that journal, or pause the feed. <kbd>Find feed</kbd>
  often finds another address. "0 entries" means the feed answered but had
  nothing in it that day.
- **No digest today**: Jobs on Home shows how Fetch feeds and Digest went.
  <kbd>Logs</kbd>, also on Home, has the details. There is no digest when
  the digest is off, or when no new papers came in since the last one. If
  the digest couldn't reach the language model or the ranking model, or you
  have no interests yet, its papers wait. Settings → Jobs shows how many are
  waiting. The next digest takes them all, or click <kbd>Run now</kbd> on
  Digest to make one now.
- **No notes are written**: check that Paper notes has a run time in
  Settings → Jobs, that Zotero is connected, and that Zotero has synced the
  tags you added.
- **Zotero says not connected**: enter your user ID and API key in Settings
  → Zotero.
- **Too many title-only papers**: in Settings → Ranking, switch off
  <kbd>Never skip title-only papers</kbd>. They then count towards
  <kbd>Papers kept per day</kbd> like any other paper, so only the
  best-fitting ones go through.
