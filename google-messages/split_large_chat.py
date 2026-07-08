#!/usr/bin/env python3
"""
Split an oversized chat.html (from export.py) into smaller numbered chunks
so headless Chrome can print it to PDF.

Why this exists: Chrome's --print-to-pdf can hang or silently fail to
render a single page that embeds a very large amount of local media (rule of
thumb: a few hundred MB of photos/videos in one page), even with a generous
--virtual-time-budget. This is unrelated to message count -- a short but
media-heavy thread can fail while a much longer text-only thread succeeds.
Splitting into smaller pieces and converting each separately sidesteps the
problem entirely.

The original chat.html is left untouched (it's still fine for browsing in a
normal browser, which handles infinite scroll without issue -- this is only
needed for the PDF step). Chunk files are written alongside it as
chat_part001.html, chat_part002.html, etc., and reference the same
attachments/ subfolder.

Usage:
    python split_large_chat.py --max-messages 250 --max-media 40 path/to/chat.html [more paths...]
"""
import argparse
import os
import re


def split_chat(chat_html_path, max_messages, max_media):
    with open(chat_html_path, encoding='utf-8') as f:
        doc = f.read()

    css = re.search(r'<style>(.*?)</style>', doc, re.S).group(1)
    title_html = re.search(r'<div class="header">(.*?)<div class="sub">(.*?)</div></div>', doc, re.S).group(1)
    body = re.search(r'<div class="thread">\n(.*)\n</div>\n</body></html>', doc, re.S).group(1)

    # split on day separators, keeping the separator with the following content
    parts = re.split(r'(?=<div class="day-sep">)', body)
    parts = [p for p in parts if p.strip()]

    chunks = []
    cur_parts, cur_msgs, cur_media = [], 0, 0
    for p in parts:
        p_msgs = p.count('class="timestamp"')
        p_media = p.count('<img ') + p.count('<video ')
        if cur_parts and (cur_msgs + p_msgs > max_messages or cur_media + p_media > max_media):
            chunks.append(cur_parts)
            cur_parts, cur_msgs, cur_media = [], 0, 0
        cur_parts.append(p)
        cur_msgs += p_msgs
        cur_media += p_media
    if cur_parts:
        chunks.append(cur_parts)

    out_dir = os.path.dirname(chat_html_path)
    written = []
    for i, plist in enumerate(chunks, 1):
        content = ''.join(plist)
        n_msgs = content.count('class="timestamp"')
        part_label = f'part {i} of {len(chunks)}'
        doc_out = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{title_html} ({part_label})</title>
<style>{css}</style></head>
<body>
<div class="header">{title_html} — {part_label}<div class="sub">{n_msgs} messages</div></div>
<div class="thread">
{content}
</div>
</body></html>"""
        out_path = os.path.join(out_dir, f'chat_part{i:03d}.html')
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write(doc_out)
        written.append((out_path, i, n_msgs))
    return written


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('paths', nargs='+', help='One or more chat.html files to split')
    ap.add_argument('--max-messages', type=int, default=250, help='Max messages per chunk (default: 250)')
    ap.add_argument('--max-media', type=int, default=40, help='Max embedded images/videos per chunk (default: 40)')
    args = ap.parse_args()

    for p in args.paths:
        print(f"Splitting: {p}")
        for out_path, i, n in split_chat(p, args.max_messages, args.max_media):
            print(f"  part {i}: {n} messages -> {out_path}")
    print("\nConvert the chunks (not the original chat.html) with html2pdf.ps1, e.g.:")
    print('  pwsh ../common/html2pdf.ps1 -SrcDir <parent of these folders> -OutDir <pdf output>')


if __name__ == '__main__':
    main()
