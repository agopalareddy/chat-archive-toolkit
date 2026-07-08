#!/usr/bin/env python3
"""
Convert an SMS Backup & Restore (SyncTech) XML export into per-conversation
chat-bubble HTML pages, ready for common/html2pdf.ps1.

Usage:
    python export.py --xml sms-20260707213611.xml --out ./export

The XML is streamed with xml.etree.ElementTree.iterparse and each element is
cleared after use, so memory stays bounded even on multi-GB files with
thousands of embedded photos/videos.
"""
import argparse
import base64
import html
import json
import os
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone


def norm_digits(addr):
    return re.sub(r'\D', '', addr or '')


def is_real_phone(addr):
    d = norm_digits(addr)
    if len(d) == 11 and d.startswith('1'):
        d = d[1:]
    return len(d) == 10


def canon(addr):
    d = norm_digits(addr)
    if len(d) == 11 and d.startswith('1'):
        d = d[1:]
    return d if len(d) == 10 else addr


def fmt_phone(addr):
    d = norm_digits(addr)
    if len(d) == 11 and d.startswith('1'):
        d = d[1:]
    if len(d) == 10:
        return f"({d[0:3]}) {d[3:6]}-{d[6:10]}"
    return addr


def safe_filename(name):
    return re.sub(r'[<>:"/\\|?*]', '_', name)[:120]


def fmt_day(dt):
    return dt.strftime('%A, %B ') + str(dt.day) + dt.strftime(', %Y')


def fmt_time(dt):
    return dt.strftime('%I:%M %p').lstrip('0')


MIME_EXT = {
    'image/jpeg': '.jpg', 'image/jpg': '.jpg', 'image/png': '.png',
    'image/gif': '.gif', 'image/heic': '.heic', 'image/bmp': '.bmp',
    'video/mp4': '.mp4', 'video/3gpp': '.3gp', 'video/quicktime': '.mov',
    'audio/mp4': '.m4a', 'audio/amr': '.amr', 'audio/mpeg': '.mp3',
    'application/pdf': '.pdf', 'text/x-vcard': '.vcf', 'text/vcard': '.vcf',
    'text/x-vCard': '.vcf',
}


def mime_ext(ct):
    return MIME_EXT.get((ct or '').lower(), '')


CSS = """
* { box-sizing: border-box; }
body {
  margin: 0; padding: 0;
  background: #ece5dd;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
  color: #111;
}
.header {
  background: #075e54; color: #fff; padding: 14px 20px;
  font-size: 18px; font-weight: 600; position: sticky; top: 0; z-index: 5;
}
.header .sub { font-size: 12px; font-weight: 400; opacity: .85; margin-top: 2px; }
.thread { max-width: 720px; margin: 0 auto; padding: 16px 12px 40px; }
.day-sep {
  text-align: center; margin: 18px 0 10px; color: #667781;
  font-size: 12px; font-weight: 600;
}
.day-sep span { background: #d9d3ccff; padding: 4px 10px; border-radius: 8px; }
.group { display: flex; flex-direction: column; margin: 2px 0 10px; }
.group.me { align-items: flex-end; }
.group.them { align-items: flex-start; }
.sender-name { font-size: 12px; font-weight: 600; margin: 0 8px 3px; color: #6b4fbb; }
.bubble {
  max-width: 72%; padding: 7px 11px; margin-top: 2px;
  border-radius: 14px; font-size: 14.5px; line-height: 1.35;
  white-space: pre-wrap; word-wrap: break-word; position: relative;
}
.me .bubble { background: #dcf8c6; border-top-right-radius: 4px; }
.them .bubble { background: #fff; border-top-left-radius: 4px; box-shadow: 0 1px 1px rgba(0,0,0,.08); }
.attachment img, .attachment video { max-width: 280px; max-height: 360px; border-radius: 10px; display: block; }
.attachment { margin: 2px 0; }
.attachment.file {
  border: 1px solid #d8d0c5; border-radius: 10px; padding: 8px 12px;
  font-size: 12.5px; color: #444; background: #f7f3ec; max-width: 260px;
}
.attachment.missing {
  border: 1px dashed #b7a99a; border-radius: 10px; padding: 10px 12px;
  font-size: 12.5px; color: #8a7a68; background: #f2ece3; max-width: 260px;
}
.timestamp { font-size: 10.5px; color: #99928c; margin: 3px 8px 0; }
.me .timestamp { text-align: right; }
"""


def detect_self_number(xml_path):
    """The self number is whichever address appears most often as the MMS
    'From' address (addr type="137")."""
    from_counts = Counter()
    addr_re = re.compile(r' address="([^"]*)"')
    typ_re = re.compile(r' type="([^"]*)"')
    in_mms = False
    with open(xml_path, 'r', encoding='utf-8', errors='replace') as f:
        for line in f:
            if '<mms ' in line:
                in_mms = True
                continue
            if in_mms and '<addr ' in line:
                a, t = addr_re.search(line), typ_re.search(line)
                if a and t and t.group(1) == '137':
                    from_counts[canon(a.group(1))] += 1
            if '</mms>' in line:
                in_mms = False
    if not from_counts:
        return None
    return from_counts.most_common(1)[0][0]


def build_name_map(xml_path, self_canon):
    """Only trust contact_name when a record unambiguously names ONE other
    party. Android's MMS contact_name for a *group* thread is a comma-joined
    list of every member's name -- applying it per-address corrupts every
    member's display name with the full joined string."""
    addr_name = {}
    name_re = re.compile(r' contact_name="([^"]*)"')
    addr_re = re.compile(r' address="([^"]*)"')
    with open(xml_path, 'r', encoding='utf-8', errors='replace') as f:
        in_mms = False
        cur_name = None
        cur_mms_addrs = []
        for line in f:
            if '<sms ' in line:
                a, n = addr_re.search(line), name_re.search(line)
                if a and n and n.group(1) != '(Unknown)':
                    addr_name.setdefault(canon(a.group(1)), n.group(1))
                continue
            if '<mms ' in line:
                in_mms = True
                n = name_re.search(line)
                cur_name = n.group(1) if n and n.group(1) != '(Unknown)' else None
                cur_mms_addrs = []
                continue
            if in_mms and '<addr ' in line:
                a = addr_re.search(line)
                if a:
                    c = canon(a.group(1))
                    if c != self_canon:
                        cur_mms_addrs.append(c)
            if '</mms>' in line:
                if cur_name and len(set(cur_mms_addrs)) == 1:
                    addr_name.setdefault(cur_mms_addrs[0], cur_name)
                in_mms = False
    return addr_name


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--xml', required=True, help='Path to the SMS Backup & Restore XML file')
    ap.add_argument('--out', default='./export', help='Output root directory (default: ./export)')
    ap.add_argument('--me-label', default='Me', help='Label for your own messages (default: "Me")')
    ap.add_argument('--self-number', default=None, help='Your phone number, if auto-detection picks the wrong one')
    ap.add_argument('--include-junk', action='store_true',
                     help='Do not filter out non-phone-number senders (OTP codes, bank alerts, shortcodes, marketing)')
    ap.add_argument('--max-msgs-per-chunk', type=int, default=0,
                     help='If set, threads longer than this are also split into numbered chunk files '
                          '(chat_part001.html, ...) for PDF conversion -- see split_large_chat.py for the standalone tool')
    args = ap.parse_args()

    html_dir = os.path.join(args.out, 'html')
    os.makedirs(html_dir, exist_ok=True)

    print("Detecting your phone number...", flush=True)
    self_canon = canon(args.self_number) if args.self_number else detect_self_number(args.xml)
    if not self_canon:
        print("Could not auto-detect your phone number; pass --self-number explicitly.")
        return
    print(f"  self number: {self_canon}", flush=True)

    print("Pass 1: scanning for contact names...", flush=True)
    addr_name = build_name_map(args.xml, self_canon)
    print(f"  {len(addr_name)} named contacts found.", flush=True)

    def display_name(addr):
        c = canon(addr)
        return addr_name.get(c) or fmt_phone(addr)

    def junk_addr(addr):
        return (not args.include_junk) and (not is_real_phone(addr))

    print("Pass 2: parsing messages...", flush=True)
    threads = {}
    skipped_junk = 0
    skipped_other = 0
    total_seen = 0

    def get_thread(key, addrs):
        t = threads.get(key)
        if t is None:
            t = {'addrs': set(addrs), 'msgs': []}
            threads[key] = t
        else:
            t['addrs'] |= addrs
        return t

    context = ET.iterparse(args.xml, events=('end',))
    for event, elem in context:
        tag = elem.tag
        if tag == 'sms':
            total_seen += 1
            addr = elem.get('address') or ''
            typ = elem.get('type')
            if typ == '3':
                elem.clear(); skipped_other += 1; continue
            if junk_addr(addr):
                elem.clear(); skipped_junk += 1; continue
            key = canon(addr)
            t = get_thread(key, {canon(addr)})
            try:
                ts = int(elem.get('date') or 0)
            except ValueError:
                ts = 0
            is_me = typ in ('2', '4', '5', '6')
            body = elem.get('body') or ''
            t['msgs'].append({'ts': ts, 'is_me': is_me, 'text': body, 'media': []})
            elem.clear()
            continue

        if tag == 'mms':
            total_seen += 1
            msg_box = elem.get('msg_box')
            if msg_box == '3':
                elem.clear(); skipped_other += 1; continue
            try:
                ts = int(elem.get('date') or 0)
            except ValueError:
                ts = 0
            is_me = msg_box in ('2', '4')

            addrs_el = elem.find('addrs')
            participants = set()
            if addrs_el is not None:
                for a in addrs_el.findall('addr'):
                    addr = a.get('address') or ''
                    c = canon(addr)
                    if c != self_canon and addr not in ('insert-address-token',):
                        participants.add(c)

            if not participants:
                elem.clear(); skipped_other += 1; continue
            if all(junk_addr(p) for p in participants):
                elem.clear(); skipped_junk += 1; continue
            participants = {p for p in participants if not junk_addr(p)}
            if not participants:
                elem.clear(); skipped_junk += 1; continue

            text_bits = []
            media = []
            parts_el = elem.find('parts')
            if parts_el is not None:
                for p in parts_el.findall('part'):
                    ct = p.get('ct') or ''
                    if ct == 'text/plain':
                        txt = p.get('text')
                        if txt and txt != 'null':
                            text_bits.append(txt)
                    elif ct.startswith(('image/', 'video/', 'audio/')) or ct == 'application/pdf':
                        data = p.get('data')
                        if data:
                            media.append({'ct': ct, 'data': data, 'name': p.get('name') or ''})

            key = frozenset(participants) if len(participants) > 1 else next(iter(participants))
            t = get_thread(key, participants)
            t['msgs'].append({'ts': ts, 'is_me': is_me, 'text': ' '.join(text_bits).strip(), 'media': media})
            elem.clear()
            continue

        if tag == 'smses':
            elem.clear()

        if total_seen and total_seen % 5000 == 0:
            print(f"  ...{total_seen} records seen ({len(threads)} threads so far)", flush=True)

    print(f"Pass 2 done. {total_seen} sms/mms seen, {skipped_junk} junk-filtered, "
          f"{skipped_other} drafts/other skipped, {len(threads)} threads kept.", flush=True)

    def render_thread(key, t):
        addrs = sorted(t['addrs'])
        is_group = len(addrs) > 1
        names = [display_name(a) for a in addrs]
        if is_group:
            title = ', '.join(names[:4]) + (f' + {len(names) - 4} more' if len(names) > 4 else '')
        else:
            title = names[0] if names else 'Unknown'

        msgs = sorted(t['msgs'], key=lambda m: m['ts'])
        if not msgs:
            return None

        folder_key = '_'.join(addrs)[:40] if is_group else addrs[0]
        out_dir = os.path.join(html_dir, safe_filename(title)[:70] + '_' + folder_key)
        att_dir = os.path.join(out_dir, 'attachments')

        body_parts = []
        last_day = None
        cur_side = None
        cur_group_open = False
        n_media_ok = 0
        n_media_missing = 0
        media_idx = 0

        def close_group():
            nonlocal cur_group_open
            if cur_group_open:
                body_parts.append('</div>')
                cur_group_open = False

        for m in msgs:
            if m['ts'] <= 0:
                continue
            dt = datetime.fromtimestamp(m['ts'] / 1000, tz=timezone.utc).astimezone()
            day = fmt_day(dt)
            if day != last_day:
                close_group()
                cur_side = None
                body_parts.append(f'<div class="day-sep"><span>{html.escape(day)}</span></div>')
                last_day = day

            side = 'me' if m['is_me'] else 'them'
            if side != cur_side:
                close_group()
                cur_side = side
                body_parts.append(f'<div class="group {side}">')
                cur_group_open = True

            text = (m['text'] or '').strip()
            if text:
                body_parts.append(f'<div class="bubble">{html.escape(text)}</div>')

            for md in m['media']:
                media_idx += 1
                ct = md['ct']
                ext = mime_ext(ct)
                try:
                    raw = base64.b64decode(md['data'])
                except Exception:
                    n_media_missing += 1
                    body_parts.append('<div class="attachment missing">\U0001F4CE attachment<br>(decode failed)</div>')
                    continue
                os.makedirs(att_dir, exist_ok=True)
                fname = f"media_{media_idx}{ext}"
                fpath = os.path.join(att_dir, fname)
                try:
                    with open(fpath, 'wb') as fh:
                        fh.write(raw)
                    n_media_ok += 1
                    rel = f'attachments/{fname}'
                    if ct.startswith('image/'):
                        body_parts.append(f'<div class="attachment"><img src="{rel}" loading="lazy"></div>')
                    elif ct.startswith('video/'):
                        body_parts.append(f'<div class="attachment"><video src="{rel}" controls></video></div>')
                    elif ct.startswith('audio/'):
                        body_parts.append(f'<div class="attachment"><audio src="{rel}" controls></audio></div>')
                    else:
                        body_parts.append(f'<div class="attachment file"><a href="{rel}">\U0001F4CE {html.escape(md["name"] or fname)}</a></div>')
                except Exception:
                    n_media_missing += 1
                    body_parts.append('<div class="attachment missing">\U0001F4CE attachment<br>(write failed)</div>')

            body_parts.append(f'<div class="timestamp">{fmt_time(dt)}</div>')

        close_group()

        valid_msgs = [m for m in msgs if m['ts'] > 0]
        if not valid_msgs:
            return None
        first_ts, last_ts = valid_msgs[0]['ts'], valid_msgs[-1]['ts']
        date_range = f"{datetime.fromtimestamp(first_ts / 1000).strftime('%b %Y')} – {datetime.fromtimestamp(last_ts / 1000).strftime('%b %Y')}"

        html_doc = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>{CSS}</style></head>
<body>
<div class="header">{html.escape(title)}<div class="sub">{len(valid_msgs)} messages &middot; {date_range}</div></div>
<div class="thread">
{''.join(body_parts)}
</div>
</body></html>"""

        os.makedirs(out_dir, exist_ok=True)
        out_file = os.path.join(out_dir, 'chat.html')
        with open(out_file, 'w', encoding='utf-8') as f:
            f.write(html_doc)

        return out_file, title, len(valid_msgs), n_media_ok, n_media_missing, first_ts, last_ts

    print("Rendering HTML per thread...", flush=True)
    results = []
    for i, (key, t) in enumerate(threads.items()):
        try:
            r = render_thread(key, t)
            if r:
                results.append(r)
        except Exception as e:
            print(f"ERROR rendering thread {key}: {e}", flush=True)
        if (i + 1) % 100 == 0:
            print(f"  ...{i + 1}/{len(threads)} threads rendered", flush=True)

    total_msgs = sum(r[2] for r in results)
    total_ok = sum(r[3] for r in results)
    total_missing = sum(r[4] for r in results)
    print(f"Exported {len(results)} chats, {total_msgs} messages", flush=True)
    print(f"Media embedded: {total_ok}, missing: {total_missing}", flush=True)

    idx_rows = []
    for out_file, title, n_msg, n_ok, n_missing, first_ts, last_ts in sorted(results, key=lambda x: -x[2]):
        rel = os.path.relpath(out_file, html_dir).replace('\\', '/')
        dr = f"{datetime.fromtimestamp(first_ts / 1000).strftime('%b %Y')} – {datetime.fromtimestamp(last_ts / 1000).strftime('%b %Y')}"
        idx_rows.append(f'<li><a href="{rel}">{html.escape(title)}</a> — {n_msg} messages ({dr})</li>')
    index_html = f"""<!doctype html><html><head><meta charset="utf-8"><title>SMS/MMS Archive</title>
<style>body{{font-family:sans-serif;max-width:720px;margin:40px auto;}} li{{margin:6px 0;}}</style>
</head><body><h1>SMS/MMS Archive</h1><p>{len(results)} conversations exported.</p>
<ul>{''.join(idx_rows)}</ul></body></html>"""
    with open(os.path.join(html_dir, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(index_html)

    json.dump(
        [{'title': r[1], 'file': r[0], 'messages': r[2], 'media_ok': r[3], 'media_missing': r[4]} for r in results],
        open(os.path.join(args.out, 'export_manifest.json'), 'w', encoding='utf-8'),
        indent=1
    )
    print("Manifest written. Done.", flush=True)
    print(f"\nNext step: pwsh ../common/html2pdf.ps1 -SrcDir \"{html_dir}\" -OutDir \"{os.path.join(args.out, 'pdf')}\"")


if __name__ == '__main__':
    main()
