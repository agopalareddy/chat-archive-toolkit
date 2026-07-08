# Google Messages / SMS / MMS Archive

Export your full SMS/MMS/RCS history from an Android phone into browsable
HTML and portable PDF, one file per conversation — including photos and
videos.

This only covers Android. If you're looking for a way to pull Google
Messages history via a desktop bridge (e.g. Beeper) instead of going through
the phone: don't. It was tried and abandoned for this toolkit — bridges like
that sync from Google's cloud RCS backend, not the phone's on-device
database, and the backfill is unreliable. In testing, one 1:1 conversation
had over 17,000 messages going back three years on-device, while the bridge
had synced barely 100 messages from the last few months. If your chat
history looks suspiciously short and recent through a bridge, it's very
likely a backfill gap, not the true history.

## 1. Get a full on-device backup

Install [SMS Backup & Restore](https://play.google.com/store/apps/details?id=com.riteshsahu.SMSBackupRestore)
(SyncTech) on the Android phone and run a full backup of SMS + MMS. Export it
as a single XML file (the app's default) and transfer it to your computer.

This reads the phone's own SMS/MMS content provider directly, so it captures
everything actually on the device — no cloud bridge, no backfill gap.

The file will be large: MMS media (photos, videos) is embedded inline as
base64, so a few years of messaging can easily produce a multi-gigabyte XML
file. That's expected.

## 2. Export to HTML

```
python export.py --xml "sms-20260707213611.xml" --out ./export
```

This streams the XML (bounded memory, even on multi-GB files), automatically
filters out non-conversation chats (OTP codes, bank alerts, marketing
shortcodes — anything not sent from a real phone number), decodes and embeds
all MMS media, and writes one `chat.html` per conversation into
`./export/html/`.

Useful flags:

- `--include-junk` — skip the OTP/marketing filter, export everything
- `--me-label "Your Name"` — label for your own messages (default: "Me")
- `--self-number +15551234567` — override phone-number auto-detection if it
  picks the wrong number (rare; it auto-detects from the most common MMS
  "From" address)

## 3. Convert to PDF

```
pwsh ../common/html2pdf.ps1 -SrcDir ./export/html -OutDir ./export/pdf
```

If a specific conversation is extremely media-heavy (rule of thumb: a
single chat embedding more than a few hundred MB of photos/videos), Chrome
can hang or fail to print it even with a generous time budget — this is
unrelated to message count, a heavily-photographed short thread can fail
while a much longer text-only one succeeds. If you see `FAIL` for a chat:

```
python split_large_chat.py "./export/html/<that chat>/chat.html"
```

This splits it into `chat_part001.html`, `chat_part002.html`, etc.
alongside the original (which is untouched and still fine for browsing —
this is purely a PDF-conversion workaround). Re-run `html2pdf.ps1` and it
will pick up the parts automatically and produce one PDF per part instead
of the whole chat.
