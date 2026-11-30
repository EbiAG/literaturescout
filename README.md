<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="branding/svg/lockup-scout-dark.svg">
    <img src="branding/svg/lockup-scout-light.svg" alt="LiteratureScout" width="340">
  </picture>
</p>

Once a day, LiteratureScout collects the new papers from the journal feeds
you choose. Two optional modules add more: a daily digest of the papers that
fit your research interests best, and a note from the PDF of each paper you
tag in Zotero. It is free and open source. It runs on your own computer, and
you use it in your web browser.

![A screened digest: the calendar of digests on the left; on the right the papers the language model kept, each with its reason.](docs/help-images/digest.webp)

## What it does

- **Feeds**, always on: once a day, Fetch feeds collects the new papers from
  your journal feeds and fills in missing abstracts. The Feeds tab shows
  them.
- **Digest**, optional: it picks the papers that fit your interests best. In
  a screened digest, a language model also reads their abstracts and marks
  each paper Kept, Maybe or Dropped, with a reason. Digests are on the
  Digests tab.
- **Paper notes**, optional: for each paper you tag in Zotero, a language
  model writes a note from its PDF, with a summary, an assessment and
  highlights. It can also add the highlights to the PDF in Zotero. Notes are
  on the Papers tab.

Feeds is always on. You can add the digest, paper notes, or both. The notes
and digests are markdown files, so a notes app such as Obsidian can read
them.

![A note's page: the paper's details and buttons at the top, the contents on the left, then Key takeaways and the Highlights.](docs/help-images/note.webp)

## Install

Download `LiteratureScout-<version>.zip` from the [latest
release](https://github.com/EbiAG/literaturescout/releases/latest) and
unpack it. Then open a terminal in the unpacked folder and run:

```powershell
# Windows (PowerShell)
.\install.ps1 -Start
```

```sh
# macOS or Linux (Terminal)
bash install.sh --start
```

The installer downloads Python and the packages the app uses (through
[uv](https://docs.astral.sh/uv/)), then asks two questions:

- **Start the app when you sign in?** It then runs hidden, so the jobs run
  on time. Press Enter for yes.
- **Put a shortcut on the desktop too?** There is always one in the Start
  menu on Windows, in the Applications folder in your home folder on
  macOS, and in the applications menu on Linux. Press Enter for no.

Then it opens the app at <http://127.0.0.1:14242>.

You can add these options to the install command:

| Windows | macOS, Linux | What it does |
|---|---|---|
| `-NoAutostart` | `--no-autostart` | Don't start when you sign in. The jobs then run only while the app is running. A job it missed runs soon after you open it. You can change this later in Settings → General. |
| `-Folder <folder>` | `--folder <folder>` | Keep the notes and digests in a folder of your own, for example an Obsidian vault. You can also choose or change it later in Settings → Notes folder. |
| `-Port 14243` | `--port 14243` | Use a port other than 14242. |
| `-Yes` | `--yes` | Ask no questions. The app starts when you sign in, with no desktop shortcut. |

You can also get the app with git: run `git clone
https://github.com/EbiAG/literaturescout.git`, then the same install command
in the cloned folder.

To run it in Docker instead, run this in the `docker` folder, then open
<http://127.0.0.1:14242>:

```sh
cp .env.example .env && docker compose up -d --build
```

In Docker, the language model has to be reachable over the network, for
example Ollama on your computer or a cloud account. A command-line tool such
as Claude Code doesn't work there. `.env` holds your Zotero and API keys,
and is optional.

## First steps

The first time you open LiteratureScout, it asks which modules you want and
then lists what to set up. Home shows the same steps until everything is set
up. Each step links to its page. The steps you see depend on the modules you
chose:

1. **Feeds** (Settings → Feeds): click <kbd>Add feed</kbd>, paste a
   journal's web address and pick one of the feeds it finds.
2. **Interests** (Settings → Interests), for a digest: add your research
   interests, a sentence or two each. <kbd>Examples from other fields</kbd>
   shows how to write them.
3. **Ranking** (Settings → Ranking), for a digest: choose where the ranking
   model runs: on this computer or with a cloud account. On this computer,
   [Ollama](https://ollama.com) is the easiest. Install it, then run `ollama
   pull qwen3-embedding:8b` once. For a smaller model, run `ollama pull
   embeddinggemma` instead.
4. **Language model** (Settings → Language model), for a screened digest or
   paper notes: choose where the language model runs. It can run on this
   computer through Ollama or LM Studio. It can also use a cloud account,
   such as OpenAI or Anthropic, or a command-line tool such as Claude Code.
   With Ollama, run `ollama pull qwen3:14b` once. For a smaller model, run
   `ollama pull qwen3:8b` instead. Then click <kbd>Test</kbd>.
5. **Zotero** (Settings → Zotero), for paper notes, or to see which papers
   are already in your library: enter your Zotero user ID and API key.

You can change the modules later in Settings → General. Then wait for the
first scheduled run, or start it now. In Settings → Jobs, click <kbd>Run
now</kbd> on Fetch feeds, then on Digest if it is on.

The [help](docs/help.md) explains every page. It is also in the app, on the
Help tab.

## Privacy

Your feeds come from the publishers. Missing abstracts and journal names
come from Europe PMC, OpenAlex and Crossref. These services see which paper
was asked about, but not your interests. With the language model and the
ranking model on your computer, nothing else leaves it.

A cloud language model receives the titles and abstracts of the papers it
screens, and your screening criteria. For a paper note, it also receives the
full text of that paper and the list of tags you use. A cloud ranking model
receives each day's titles and abstracts, and your interests. Zotero and
e-mail are used only if you set them up.

The app doesn't have any account or login features. It also doesn't track
how you use it, check for updates or send crash reports. The help lists each
service and what it receives: [Privacy](docs/help.md#privacy).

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

## Uninstall

In Settings → General, under Control, click <kbd>Uninstall</kbd>. It asks
you to confirm, then removes the app's shortcuts and stops it starting when
you sign in. Your settings, notes and logs stay. To delete them too, select
the box that deletes the app folder. You can also uninstall from the program
folder: run `.\install.ps1 -Uninstall` on Windows, or `bash install.sh
uninstall` on macOS and Linux.

Everything the app writes is in one folder, the app folder. Settings → About
shows where it is. On Windows it is `%LOCALAPPDATA%\LiteratureScout`, on
macOS `~/Library/Application Support/LiteratureScout`, and on Linux
`~/.local/share/literaturescout`. Tags the app added in Zotero stay.

## Credits

LiteratureScout started from [SlateKore](https://github.com/imperativelabs/slatekore)
by Mir Sakib, a research setup for Obsidian with paper notes and a daily
digest. The layout of the paper notes started from templates that users
shared in the Obsidian forum thread
[Zotero Integration: Import Templates?](https://forum.obsidian.md/t/zotero-integration-import-templates/36310).
Thanks to everyone who posted there.

Missing abstracts and journal details come from [Europe PMC](https://europepmc.org),
[OpenAlex](https://openalex.org) and [Crossref](https://www.crossref.org),
which are free to use for research.

## Licence

LiteratureScout is free software under the
[GNU Affero General Public License, version 3 or later](LICENSE). You may
use it for any purpose, change it and share it. If you share a copy, or run
a changed version that others use over a network, you must make its full
source available to them under the same licence, with this copyright
notice kept and your changes marked. The release zip lists the licences of
the code and fonts it includes in `THIRD-PARTY-NOTICES.txt`.

The licence covers the code, not the name. If you publish a changed
version, please give it a name of its own.

Copyright © 2026 Ebi Antony George.
