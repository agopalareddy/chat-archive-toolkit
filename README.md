# chat-archive-toolkit

Export your iMessage and Android SMS/MMS/RCS history into browsable,
chat-bubble-style HTML — and portable PDF for viewing on any device — with
photos and videos embedded.

<p align="center">
  <em>iPhone/Android backup → HTML archive → PDF, one file per conversation</em>
</p>

## Why

Chat apps aren't archives. Phones get replaced, apps drop old history,
cloud sync services silently cap how far back they backfill (see the
[Google Messages gotcha](google-messages/README.md) below — this was found
the hard way). This toolkit turns a raw backup into something you actually
own: static files, readable in any browser, printable to PDF, with nothing
running and nothing to keep paying for.

## What's here

| Source | Folder | Input |
|---|---|---|
| iMessage | [`imessage/`](imessage/) | Local iPhone backup (via Apple Devices / Finder) |
| Android SMS/MMS/RCS | [`google-messages/`](google-messages/) | [SMS Backup & Restore](https://play.google.com/store/apps/details?id=com.riteshsahu.SMSBackupRestore) XML export |

Each produces the same shape of output: `export/html/<conversation>/chat.html`
(plus an `attachments/` folder for media) and `export/pdf/<conversation>.pdf`,
via the shared converter in [`common/html2pdf.ps1`](common/html2pdf.ps1).

Start with the README in whichever folder matches your platform — each is a
self-contained, step-by-step guide.

## Requirements

- **Python 3.9+**
- **PowerShell 7+** (`pwsh`, not Windows PowerShell 5.1 — `ForEach-Object
  -Parallel` isn't available in 5.1 and will fail with a confusing
  "parameter set cannot be resolved" error)
- **Google Chrome or Microsoft Edge** (for the headless PDF conversion step)
- iMessage only: [imessage-exporter](https://github.com/ReagentX/imessage-exporter)
  (third-party Rust CLI) and [ImageMagick](https://imagemagick.org/) for HEIC photos

Everything here is plain Python and PowerShell — no accounts, API keys, or
paid services required.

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
- Windows-focused. The Python scripts themselves are cross-platform, but
  `html2pdf.ps1` and the iMessage backup step assume Windows paths/tools;
  porting to macOS/Linux should be straightforward (swap the backup
  location and drop the PowerShell script for a shell equivalent) but
  hasn't been done here.

## License

MIT — see [LICENSE](LICENSE).
