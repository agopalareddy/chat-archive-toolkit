# Instagram DM Archive

Export your Instagram direct message history into browsable HTML and
portable PDF, one file per conversation — including photos, videos, voice
notes, and reactions.

## 1. Request your data from Instagram

In the Instagram app or on instagram.com: **Settings → Accounts Center →
Your information and permissions → Export your information**. Choose:

- **Format: HTML** (not JSON — this toolkit parses the HTML format)
- **Date range: All time**
- Under "Information categories," you can select just **Messages** if you
  don't need the rest of your data export.

Meta emails you a download link once it's ready, which can take anywhere
from a few minutes to a day or two for a large account.

> **Gotcha:** once your message history gets large, Meta may split it into
> more than one export request/download (each landing in its own folder
> with a random-looking suffix), and whatever tool you use to unzip a large
> download may split it further into numbered parts. This is normal — see
> step 2.

## 2. Export to HTML

```
python export.py --in "path/to/instagram-yourname-2026-07-07-JnoVplL1" --out ./export
```

If your download arrived as multiple separate folders (per the gotcha
above), pass `--in` once per folder — the script finds every
`your_instagram_activity/messages` folder underneath each path you give it
and merges them automatically:

```
python export.py --in ./export_part1 --in ./export_part2 --in ./export_part3 --out ./export
```

It auto-detects your own display name (whichever sender shows up in the
most conversations is almost certainly you) and writes one `chat.html` per
conversation into `./export/html/`. Message requests (declined/pending DMs)
are included by default; pass `--skip-requests` to exclude them.

Useful flags:

- `--me-name "Your Name"` — override display-name auto-detection if it
  picks the wrong one
- `--skip-requests` — exclude the message-requests folder, export inbox
  conversations only

## 3. Convert to PDF

```
pwsh ../common/html2pdf.ps1 -SrcDir ./export/html -OutDir ./export/pdf
```

Instagram threads can run to tens of thousands of messages (Meta's own
export splits a single conversation at ~10,000 messages per file, which
export.py merges back into one `chat.html`), and a large or media-dense one
can make Chrome hang or fail to print even with a generous time budget —
this is the same PDF-conversion limit noted in the top-level README, just
hit more often here since Instagram conversations tend to run longer. If
you see `FAIL` for a chat:

```
python split_large_chat.py "./export/html/<that chat>/chat.html"
```

This splits it into `chat_part001.html`, `chat_part002.html`, etc.
alongside the original (which is untouched and still fine for browsing —
this is purely a PDF-conversion workaround). Re-run `html2pdf.ps1` and it
will pick up the parts automatically and produce one PDF per part instead
of the whole chat.

## Known limitations specific to this exporter

- **Some shared posts/Reels have no local media file.** Instagram's export
  only includes media Meta actually stored a local copy of; a forwarded
  Reel or post is often just a caption/link with the message text "so-and-so
  sent an attachment" and no image — this isn't a bug, there's nothing to
  recover from the export itself.
- Only the HTML export format is supported. Meta's JSON export format has a
  documented text mis-encoding bug (non-ASCII characters need re-decoding
  as UTF-8-from-Latin-1); the HTML format used here doesn't have that
  problem, which is part of why this toolkit parses it instead.
