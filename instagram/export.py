#!/usr/bin/env python3
"""
Convert an Instagram "Download your information" export (HTML format) into
per-conversation chat-bubble HTML pages, ready for common/html2pdf.ps1.

Usage:
    python export.py --in "path/to/instagram-yourname-2026-07-07-JnoVplL1" --out ./export

Meta sometimes splits a single request into multiple separate download
batches once your history gets large (each with its own random-looking
folder suffix), and unzipping tools can split those further into numbered
parts. Pass --in once per extracted folder (or once per parent folder that
contains several) -- this script finds every
"your_instagram_activity/messages" folder underneath each --in path and
merges them:

    python export.py --in ./meta_export_part1 --in ./meta_export_part2 --out ./export

Only ONE of those folders is expected to hold a given conversation's actual
message_N.html files; the others (if any) are searched only for media that
conversation's messages reference (photos/videos/audio/gifs), since Meta's
own splitting sometimes scatters a conversation's attachments across
batches even though its message text stays in one place. This script
verifies that assumption for your data rather than assuming it: if it ever
finds message HTML for the same conversation in more than one folder, it
concatenates them (de-duplicating identical files by content hash) instead
of silently dropping one side.

No third-party Python packages are used (matches the rest of this repo) --
HTML is parsed with a small stack-based tree builder on top of the stdlib
html.parser.HTMLParser, tailored to the fixed block structure Meta's
exporter emits (a message is
`<div class="... uiBoxWhite noborder">` containing an `<h2>` sender name, a
content div, and a timestamp div).
"""
import argparse
import glob
import hashlib
import html
import os
import re
import shutil
from collections import Counter
from datetime import datetime
from html.parser import HTMLParser

VOID_TAGS = {'br', 'img', 'hr', 'meta', 'input', 'link', 'base'}
MEDIA_EXTS = {
    '.jpg': 'img', '.jpeg': 'img', '.png': 'img', '.webp': 'img', '.gif': 'img',
    '.mp4': 'video', '.mov': 'video',
    '.aac': 'audio', '.m4a': 'audio', '.wav': 'audio',
}


# ---------------------------------------------------------------------------
# Minimal stdlib-only HTML tree builder (no BeautifulSoup dependency)
# ---------------------------------------------------------------------------

class Node:
    __slots__ = ('tag', 'attrs', 'children', 'parent')

    def __init__(self, tag, attrs, parent=None):
        self.tag = tag
        self.attrs = dict(attrs)
        self.children = []
        self.parent = parent

    def get(self, key, default=None):
        return self.attrs.get(key, default)

    def classes(self):
        return (self.attrs.get('class') or '').split()

    def has_class(self, *names):
        cs = self.classes()
        return all(n in cs for n in names)

    def child_nodes(self):
        return [c for c in self.children if isinstance(c, Node)]

    def iter_descendants(self):
        for c in self.child_nodes():
            yield c
            yield from c.iter_descendants()

    def find_all(self, tag=None, class_all=None):
        out = []
        for d in self.iter_descendants():
            if tag and d.tag != tag:
                continue
            if class_all and not d.has_class(*class_all):
                continue
            out.append(d)
        return out

    def find(self, tag=None, class_all=None):
        for d in self.find_all(tag, class_all):
            return d
        return None

    def text(self, skip=None):
        parts = []

        def walk(n):
            for c in n.children:
                if isinstance(c, Node):
                    if skip and skip(c):
                        continue
                    if c.tag == 'br':
                        parts.append('\n')
                    else:
                        walk(c)
                else:
                    parts.append(c)

        walk(self)
        return ''.join(parts)


class _TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node('root', {})
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag, attrs, self.stack[-1]))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return
        # stray/mismatched close tag -- ignore rather than corrupt the stack

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


def parse_html(data):
    tb = _TreeBuilder()
    tb.feed(data)
    return tb.root


# ---------------------------------------------------------------------------
# Export discovery
# ---------------------------------------------------------------------------

def find_account_roots(in_paths):
    """An 'account root' is the folder that directly contains
    your_instagram_activity/. Search recursively under each --in path since
    Meta's zip nesting (and further splitting by whatever unzipped it) varies."""
    roots = []
    for p in in_paths:
        for messages_dir in glob.glob(os.path.join(p, '**', 'your_instagram_activity', 'messages'), recursive=True):
            account_root = os.path.dirname(os.path.dirname(messages_dir))
            if account_root not in roots:
                roots.append(account_root)
    return roots


def index_chats(account_roots, include_requests):
    """Returns {chat_id: {'content_roots': [...], 'media_roots': [...]}}."""
    kinds = ['inbox'] + (['message_requests'] if include_requests else [])
    chats = {}
    for root in account_roots:
        for kind in kinds:
            d = os.path.join(root, 'your_instagram_activity', 'messages', kind)
            if not os.path.isdir(d):
                continue
            for entry in os.scandir(d):
                if not entry.is_dir():
                    continue
                has_html = any(fn.startswith('message_') and fn.endswith('.html') for fn in os.listdir(entry.path))
                info = chats.setdefault(entry.name, {'kind': kind, 'content_roots': [], 'media_roots': []})
                info['media_roots'].append(root)
                if has_html:
                    info['content_roots'].append(root)
    return chats


# ---------------------------------------------------------------------------
# Message parsing
# ---------------------------------------------------------------------------

def parse_ts(ts_text):
    """e.g. 'Jul 03, 2026 5:49 pm'."""
    m = re.match(r'(.+ \d{1,2}:\d{2}) (am|pm)$', ts_text.strip(), re.IGNORECASE)
    if not m:
        return None
    try:
        return datetime.strptime(f'{m.group(1)} {m.group(2).upper()}', '%b %d, %Y %I:%M %p')
    except ValueError:
        return None


def parse_message_file(path, seq_start):
    with open(path, encoding='utf-8') as f:
        data = f.read()
    root = parse_html(data)
    blocks = root.find_all('div', class_all=['uiBoxWhite', 'noborder'])

    messages = []
    seq = seq_start
    for block in blocks:
        h2 = block.find('h2')
        sender = h2.text().strip() if h2 else 'Unknown'
        top_divs = block.child_nodes()
        top_divs = [d for d in top_divs if d.tag == 'div']
        if not top_divs:
            continue
        content_div = top_divs[0]
        ts_div = top_divs[-1] if len(top_divs) > 1 else None
        ts_text = ts_div.text().strip() if ts_div else ''
        dt = parse_ts(ts_text)

        media = []
        for tag in content_div.find_all('img') + content_div.find_all('video') + content_div.find_all('audio'):
            src = tag.get('src')
            if src and ('/messages/inbox/' in src or '/messages/message_requests/' in src):
                media.append(src)

        reactions = []
        reaction_uls = content_div.find_all('ul', class_all=['_a6-q'])
        for ul in reaction_uls:
            for li in ul.child_nodes():
                if li.tag == 'li':
                    reactions.append(li.text().strip())

        def skip(n):
            return n.tag in ('img', 'video', 'audio') or n.has_class('_a6-q')

        text = content_div.text(skip=skip)
        lines = [l.strip() for l in text.split('\n')]
        text_clean = '\n'.join(l for l in lines if l).strip()

        messages.append({
            'sender': sender, 'ts_text': ts_text,
            'dt_sort': dt.timestamp() if dt else 0.0,
            'seq': seq, 'text': text_clean, 'media': media, 'reactions': reactions,
        })
        seq += 1
    return messages, seq


def extract_title(path):
    # Meta's inline <style> block routinely runs 50-60KB on a single line
    # before <title> appears, so a small fixed-size read can miss it entirely.
    with open(path, encoding='utf-8') as f:
        head = f.read(200_000)
    m = re.search(r'<title>([^<]*)</title>', head)
    return html.unescape(m.group(1)).strip() if m else None


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

CSS = """
* { box-sizing: border-box; }
body { font-family: -apple-system, Segoe UI, Roboto, Arial, sans-serif; background:#fafafa; margin:0; padding:0; }
.header { font-size:18px; font-weight:600; padding:14px 20px; background:#262626; color:#fff; position: sticky; top: 0; }
.header .sub { font-size: 12px; font-weight: 400; opacity: .8; margin-top: 2px; }
.thread { max-width: 720px; margin: 0 auto; padding: 16px 12px 40px; }
.day-sep { text-align:center; color:#888; font-size:12px; margin:16px 0 8px; }
.msg { display:flex; margin:4px 0; }
.msg.self { justify-content:flex-end; }
.msg.other { justify-content:flex-start; }
.bubble { max-width:70%; padding:8px 12px; border-radius:14px; font-size:14px; line-height:1.4; }
.msg.self .bubble { background:linear-gradient(135deg,#833ab4,#fd1d1d,#fcb045); color:#fff; }
.msg.other .bubble { background:#e9e9eb; color:#000; }
.sender { font-size:11px; font-weight:600; opacity:0.7; margin-bottom:2px; }
.bubble-text { white-space:pre-wrap; word-wrap:break-word; }
.bubble-media { max-width:100%; border-radius:8px; display:block; margin:4px 0; }
.media-missing { font-style:italic; opacity:0.6; font-size:12px; }
.reactions { margin-top:4px; }
.reaction { font-size:12px; margin-right:4px; }
.ts { font-size:10px; opacity:0.6; margin-top:4px; text-align:right; }
"""


def safe_filename(name):
    return re.sub(r'[<>:"/\\|?*]', '_', name)[:120]


def render_chat(chat_id, info, self_name, html_dir):
    content_roots = info['content_roots']
    media_roots = info['media_roots']
    kind = info['kind']

    files = []
    for root in content_roots:
        d = os.path.join(root, 'your_instagram_activity', 'messages', kind, chat_id)
        for fn in os.listdir(d):
            if fn.startswith('message_') and fn.endswith('.html'):
                files.append(os.path.join(d, fn))

    seen_hash = set()
    uniq_files = []
    for fp in files:
        h = hashlib.md5(open(fp, 'rb').read()).hexdigest()
        if h in seen_hash:
            continue
        seen_hash.add(h)
        uniq_files.append(fp)

    def numkey(fp):
        m = re.search(r'message_(\d+)\.html$', fp)
        return int(m.group(1)) if m else 0

    uniq_files.sort(key=numkey)
    if not uniq_files:
        return None

    title = extract_title(uniq_files[0]) or re.sub(r'_\d+$', '', chat_id).replace('_', ' ')
    if kind == 'message_requests':
        title += ' (message request)'

    all_msgs = []
    seq = 0
    for fp in uniq_files:
        msgs, seq = parse_message_file(fp, seq)
        all_msgs.extend(msgs)

    # Every chat's real message content is expected to live in exactly one
    # content root (verified across a large real-world export before this was
    # written) -- the file-hash dedup above is what actually protects against
    # a batch being duplicated across --in paths. Do NOT also dedup at the
    # message level: two genuinely distinct messages can share the same
    # (sender, minute, text) triple -- e.g. two separate "Liked a message"
    # notices in the same minute -- and a message-level dedup key silently
    # drops one of them.
    all_msgs.sort(key=lambda m: (m['dt_sort'], -m['seq']))

    out_dir = os.path.join(html_dir, chat_id)
    media_out_dir = os.path.join(out_dir, 'attachments')

    media_cache = {}

    def resolve_and_copy(rel_path):
        if rel_path in media_cache:
            return media_cache[rel_path]
        found = None
        for root in media_roots:
            cand = os.path.join(root, *rel_path.split('/'))
            if os.path.isfile(cand):
                found = cand
                break
        if not found:
            media_cache[rel_path] = None
            return None
        os.makedirs(media_out_dir, exist_ok=True)
        basename = os.path.basename(rel_path)
        dest = os.path.join(media_out_dir, basename)
        if not os.path.exists(dest):
            try:
                shutil.copyfile(found, dest)
            except OSError:
                media_cache[rel_path] = None
                return None
        rel_out = 'attachments/' + basename
        media_cache[rel_path] = rel_out
        return rel_out

    body_parts = []
    last_day = None
    total_media = 0
    missing_media = 0

    for m in all_msgs:
        day = datetime.fromtimestamp(m['dt_sort']).strftime('%A, %B %d, %Y') if m['dt_sort'] else None
        if day and day != last_day:
            body_parts.append(f'<div class="day-sep">{html.escape(day)}</div>')
            last_day = day

        is_self = m['sender'].strip().lower() == self_name.lower()
        cls = 'msg self' if is_self else 'msg other'

        media_html = []
        for rel in m['media']:
            total_media += 1
            out_rel = resolve_and_copy(rel)
            if not out_rel:
                missing_media += 1
                media_html.append('<div class="media-missing">[media unavailable]</div>')
                continue
            kind_tag = MEDIA_EXTS.get(os.path.splitext(rel)[1].lower(), 'img')
            if kind_tag == 'img':
                media_html.append(f'<img class="bubble-media" src="{html.escape(out_rel)}" loading="lazy" />')
            elif kind_tag == 'video':
                media_html.append(f'<video class="bubble-media" controls src="{html.escape(out_rel)}"></video>')
            else:
                media_html.append(f'<audio controls src="{html.escape(out_rel)}"></audio>')

        text_html = ''
        if m['text']:
            text_html = f'<div class="bubble-text">{html.escape(m["text"]).replace(chr(10), "<br />")}</div>'

        reactions_html = ''
        if m['reactions']:
            chips = ''.join(f'<span class="reaction">{html.escape(r)}</span>' for r in m['reactions'])
            reactions_html = f'<div class="reactions">{chips}</div>'

        sender_label = '' if is_self else f'<div class="sender">{html.escape(m["sender"])}</div>'
        ts_label = f'<div class="ts">{html.escape(m["ts_text"])}</div>'

        body_parts.append(
            f'<div class="{cls}"><div class="bubble">'
            f'{sender_label}{"".join(media_html)}{text_html}{reactions_html}{ts_label}'
            f'</div></div>'
        )

    if not all_msgs:
        return None

    n_msgs = len(all_msgs)
    first_dt = next((m['dt_sort'] for m in all_msgs if m['dt_sort']), 0)
    last_dt = next((m['dt_sort'] for m in reversed(all_msgs) if m['dt_sort']), 0)
    date_range = ''
    if first_dt and last_dt:
        date_range = f"{datetime.fromtimestamp(first_dt).strftime('%b %Y')} – {datetime.fromtimestamp(last_dt).strftime('%b %Y')}"

    html_doc = f"""<!doctype html>
<html><head><meta charset="utf-8" /><title>{html.escape(title)}</title>
<style>{CSS}</style></head>
<body>
<div class="header">{html.escape(title)}<div class="sub">{n_msgs} messages &middot; {html.escape(date_range)}</div></div>
<div class="thread">
{''.join(body_parts)}
</div>
</body></html>
"""
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'chat.html'), 'w', encoding='utf-8') as f:
        f.write(html_doc)

    return {
        'chat_id': chat_id, 'title': title, 'messages': n_msgs,
        'media_total': total_media, 'media_missing': missing_media,
    }


def detect_self_name(chats):
    """The account owner is a participant in nearly every conversation, so
    the sender name with the widest per-chat coverage (not raw message
    count, which a single very active friend could dominate) is almost
    certainly them."""
    coverage = Counter()
    sample = [c for c in chats.items() if c[1]['content_roots']][:150]
    for chat_id, info in sample:
        root = info['content_roots'][0]
        d = os.path.join(root, 'your_instagram_activity', 'messages', info['kind'], chat_id)
        files = [f for f in os.listdir(d) if f.startswith('message_') and f.endswith('.html')]
        if not files:
            continue
        with open(os.path.join(d, files[0]), encoding='utf-8') as f:
            data = f.read()
        senders = set(re.findall(r'<h2[^>]*>([^<]*)</h2>', data))
        coverage.update(html.unescape(s) for s in senders)
    if not coverage:
        return None
    return coverage.most_common(1)[0][0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--in', dest='in_paths', action='append', required=True,
                     help='Path to an extracted Instagram export folder. Repeat for multiple batches/parts.')
    ap.add_argument('--out', default='./export', help='Output root directory (default: ./export)')
    ap.add_argument('--me-name', default=None,
                     help='Your Instagram display name, if auto-detection picks the wrong one')
    ap.add_argument('--skip-requests', action='store_true',
                     help='Exclude message_requests (declined/pending DM requests); included by default')
    args = ap.parse_args()

    html_dir = os.path.join(args.out, 'html')
    os.makedirs(html_dir, exist_ok=True)

    print('Discovering account export folders...', flush=True)
    account_roots = find_account_roots(args.in_paths)
    if not account_roots:
        print('No "your_instagram_activity/messages" folder found under the given --in path(s).')
        return
    print(f'  {len(account_roots)} export folder(s) found.', flush=True)

    print('Indexing conversations...', flush=True)
    chats = index_chats(account_roots, include_requests=not args.skip_requests)
    n_content = sum(1 for c in chats.values() if c['content_roots'])
    print(f'  {len(chats)} conversation folders found, {n_content} with message content.', flush=True)

    multi_root = [cid for cid, info in chats.items() if len(info['content_roots']) > 1]
    if multi_root:
        print(f'  Note: {len(multi_root)} conversation(s) have message content split across '
              f'multiple --in batches; merging them (see docstring).', flush=True)

    self_name = args.me_name or detect_self_name(chats)
    if not self_name:
        print('Could not auto-detect your display name; pass --me-name explicitly.')
        return
    print(f'  you are: {self_name}', flush=True)

    print('Rendering HTML per conversation...', flush=True)
    results = []
    items = [(cid, info) for cid, info in chats.items() if info['content_roots']]
    for i, (chat_id, info) in enumerate(items):
        try:
            r = render_chat(chat_id, info, self_name, html_dir)
            if r:
                results.append(r)
        except Exception as e:
            print(f'ERROR rendering {chat_id}: {e}', flush=True)
        if (i + 1) % 50 == 0:
            print(f'  ...{i + 1}/{len(items)} conversations rendered', flush=True)

    total_msgs = sum(r['messages'] for r in results)
    total_media = sum(r['media_total'] for r in results)
    missing = sum(r['media_missing'] for r in results)
    print(f'Exported {len(results)} chats, {total_msgs} messages', flush=True)
    print(f'Media embedded: {total_media - missing}, missing: {missing}', flush=True)

    idx_rows = []
    for r in sorted(results, key=lambda x: -x['messages']):
        rel = f"{r['chat_id']}/chat.html"
        idx_rows.append(f'<li><a href="{rel}">{html.escape(r["title"])}</a> — {r["messages"]} messages</li>')
    index_html = (
        '<!doctype html><html><head><meta charset="utf-8"><title>Instagram DM Archive</title>'
        '<style>body{font-family:sans-serif;max-width:720px;margin:40px auto;} li{margin:6px 0;}</style>'
        f'</head><body><h1>Instagram DM Archive</h1><p>{len(results)} conversations exported.</p>'
        f'<ul>{"".join(idx_rows)}</ul></body></html>'
    )
    with open(os.path.join(html_dir, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(index_html)

    print('Done.')
    print(f'\nNext step: pwsh ../common/html2pdf.ps1 -SrcDir "{html_dir}" -OutDir "{os.path.join(args.out, "pdf")}"')


if __name__ == '__main__':
    main()
