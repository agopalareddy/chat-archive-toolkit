# iMessage Archive

Export your full iMessage history from an iPhone backup into browsable HTML
and portable PDF, one file per conversation.

## 1. Create a local iPhone backup

Use [Apple Devices](https://apps.microsoft.com/detail/9np83lwlpz9k) (Windows)
or Finder (macOS) to create a **local, unencrypted** backup of your iPhone.

> **Gotcha:** if you've enabled "Messages in iCloud" and are downloading your
> message history to the device first, make sure that download has fully
> finished (Settings → General → iPhone Storage → Messages, watch it grow)
> before you back up. A backup taken mid-download will only contain whatever
> had synced to the device so far, and the exporter will report far more
> attachments referenced than actually present.

The backup will land somewhere like:

- Windows: `%USERPROFILE%\Apple\MobileSync\Backup\<device-id>\`
- macOS: `~/Library/Application Support/MobileSync/Backup/<device-id>/`

## 2. Install imessage-exporter

This toolkit uses [imessage-exporter](https://github.com/ReagentX/imessage-exporter)
(ReagentX), a third-party open-source Rust CLI tool — not something in this repo.

```
cargo install imessage-exporter
```

or download a prebuilt binary from its
[releases page](https://github.com/ReagentX/imessage-exporter/releases).

HEIC photos need [ImageMagick](https://imagemagick.org/) (`magick`) on your
PATH to convert to a browser-viewable format.

## 3. Export to HTML

```
imessage-exporter -f html -c full -p "<path to backup>" -o "<output dir>\html"
```

`-c full` copies attachments alongside the HTML instead of just linking to
their original on-disk location.

## 4. Convert to PDF

```
pwsh ../common/html2pdf.ps1 -SrcDir "<output dir>\html" -OutDir "<output dir>\pdf"
```

## 5. (Optional) Copy the result somewhere durable

The HTML version is what you'd browse day-to-day; the PDF version is for
easy viewing on a phone/tablet without needing a local HTML file server.
Copy both to cloud storage, an external drive, etc.
