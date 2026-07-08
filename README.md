# chat-archive-toolkit

[![standard-readme compliant](https://img.shields.io/badge/readme%20style-standard-brightgreen.svg)](https://github.com/RichardLitt/standard-readme)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> Export iMessage, Android SMS/MMS/RCS, and Instagram DM history into browsable HTML and portable PDF, with photos and videos embedded.

Chat apps aren't archives. Phones get replaced, apps drop old history, and
cloud sync services silently cap how far back they backfill. This toolkit
turns a raw local backup or data export (iPhone backup / Android SMS export
/ Instagram "download your information") into chat-bubble-style HTML you
can browse in any browser, plus a PDF per conversation for viewing on any
device — static files you own outright, with nothing running and nothing
to keep paying for.

## Table of Contents

- [Background](#background)
- [Install](#install)
- [Usage](#usage)
- [Known limitations](#known-limitations)
- [Maintainers](#maintainers)
- [Contributing](#contributing)
- [License](#license)

## Background

Cloud-bridge approaches to chat history (e.g. syncing Google Messages
through a third-party bridge instead of going through the phone) turned out
to be unreliable while building this: in testing, one 1:1 conversation had
over 17,000 messages going back three years in the phone's own on-device
SMS/MMS database, while a bridge synced barely 100 messages from the last
few months. Bridges sync from a cloud backend, not the phone, and the
backfill isn't trustworthy. This toolkit instead works from a full local
backup, or the platform's own official data export, for each platform:

| Source | Folder | Input |
|---|---|---|
| iMessage | [`imessage/`](imessage/) | Local iPhone backup (via Apple Devices / Finder) |
| Android SMS/MMS/RCS | [`google-messages/`](google-messages/) | [SMS Backup & Restore](https://play.google.com/store/apps/details?id=com.riteshsahu.SMSBackupRestore) XML export |
| Instagram DMs | [`instagram/`](instagram/) | Instagram "Download your information" export (HTML format) |

Each pipeline produces the same shape of output — `export/html/<conversation>/chat.html`
(plus an `attachments/` folder for media) and `export/pdf/<conversation>.pdf`
— via the shared converter in [`common/html2pdf.ps1`](common/html2pdf.ps1).

## Install

Requirements:

- **Python 3.9+**
- **PowerShell 7+** (`pwsh`, not Windows PowerShell 5.1 — `ForEach-Object
  -Parallel` isn't available in 5.1 and will fail with a confusing
  "parameter set cannot be resolved" error)
- **Google Chrome or Microsoft Edge** (for the headless PDF conversion step)
- iMessage only: [imessage-exporter](https://github.com/ReagentX/imessage-exporter)
  (third-party Rust CLI) and [ImageMagick](https://imagemagick.org/) for HEIC photos

Everything here is plain Python and PowerShell — no accounts, API keys, or
paid services required. Clone the repo and you're set up:

```
git clone https://github.com/agopalareddy/chat-archive-toolkit.git
cd chat-archive-toolkit
```

## Usage

Pick the guide for your platform and follow it end to end — each is a
self-contained, step-by-step walkthrough from raw backup to finished PDF:

- [`imessage/README.md`](imessage/README.md) — iPhone backup → HTML → PDF
- [`google-messages/README.md`](google-messages/README.md) — Android SMS/MMS backup → HTML → PDF
- [`instagram/README.md`](instagram/README.md) — Instagram DM export → HTML → PDF

Both end with the same conversion step, run directly if you already have
HTML exports in the expected `<conversation>/chat.html` layout:

```
pwsh common/html2pdf.ps1 -SrcDir ./export/html -OutDir ./export/pdf
```

## Known limitations

- **PDF conversion struggles with very media-heavy single chats.** A chat
  embedding a few hundred MB of local photos/videos in one page can make
  Chrome hang or fail to print, even with a generous time budget —
  independent of message count. Each platform's README covers the fix
  (splitting the chat into smaller chunks first).
- **Repeatedly retrying failed PDF conversions can leave orphaned headless
  browser processes behind**, which then makes *further* conversions fail
  silently (no error text, just no output file) from resource exhaustion —
  see the troubleshooting note in [`common/html2pdf.ps1`](common/html2pdf.ps1).
- The junk/spam filter (OTP codes, bank alerts, marketing shortcodes) is a
  simple heuristic: anything not sent from what looks like a real phone
  number is excluded by default. Pass `--include-junk` to any export script
  to disable it and keep everything.
- Instagram only: Meta sometimes splits a large account's export into
  multiple separate download batches, and unzipping can split those further
  into numbered parts. `instagram/export.py` handles this (pass `--in`
  once per folder) — see [`instagram/README.md`](instagram/README.md).
- Windows-focused. The Python scripts themselves are cross-platform, but
  `html2pdf.ps1` and the iMessage backup step assume Windows paths/tools;
  porting to macOS/Linux should be straightforward (swap the backup
  location and drop the PowerShell script for a shell equivalent) but
  hasn't been done here.

## Maintainers

[@agopalareddy](https://github.com/agopalareddy)

## Contributing

PRs and issues welcome. This started as a personal archival project and is
shared as-is — if you hit a platform-specific quirk (different phone OS
version, different backup tool version), please open an issue with details
rather than assuming it's just you.

## License

MIT © [Aadarsha Gopala Reddy](https://github.com/agopalareddy) — see [LICENSE](LICENSE).
