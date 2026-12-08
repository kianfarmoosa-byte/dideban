"""Telegram public-channel extraction for the Smart Cargo Discovery System.

Reads only the public web preview (https://t.me/s/<channel>) that Telegram
serves to anonymous visitors. Channels without a public preview (private
channels, groups, bots) are reported as unavailable instead of guessed at.

No third-party packages: urllib, re, sqlite3, zipfile and manual OOXML only.
"""
import html as ihtml
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36')
BASE = 'https://t.me'
PAGE_SLEEP = 0.8      # polite gap between page requests
CHANNEL_SLEEP = 1.0   # polite gap between channels
TIMEOUT = 30
MAX_PAGES = 400

# The channel list the user supplied, in the same order.
CHANNELS = [
    'atisuloads_az', 'atisuloads_tm', 'atisuloads_ge', 'gruzperevoz_d',
    'cargoftm', 'fursa2314', 'rusiranexpo22', 'north_south_experience',
    'proimport', 'importkot', 'negabaritexpresstral', 'tamaevashabtg',
    'furabozor', 'reiskz', 'trans_info_kz', 'kitatk', 'scsagency',
    'baikal_service_official', 'sea_rail_auto_ved', 'eas125ru',
    'logistics1520', 'circleloads', 'load_price', 'AEVQOR',
    'dispwatch_bot', 'freightclub1',
]

SCHEMA = '''
CREATE TABLE IF NOT EXISTS channels(
  username TEXT PRIMARY KEY, url TEXT NOT NULL, title TEXT DEFAULT '',
  status TEXT DEFAULT 'unknown', last_error TEXT DEFAULT '',
  checked_at TEXT DEFAULT '', pulled_at TEXT DEFAULT '', post_count INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS posts(
  username TEXT NOT NULL, post_id INTEGER NOT NULL, url TEXT NOT NULL,
  posted_at TEXT DEFAULT '', text TEXT DEFAULT '', views TEXT DEFAULT '',
  has_media INTEGER DEFAULT 0, fetched_at TEXT NOT NULL,
  PRIMARY KEY(username, post_id));
CREATE INDEX IF NOT EXISTS posts_by_date ON posts(username, post_id DESC);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY, mode TEXT, state TEXT, started TEXT, finished TEXT,
  total INTEGER DEFAULT 0, done INTEGER DEFAULT 0, new_posts INTEGER DEFAULT 0,
  seen_posts INTEGER DEFAULT 0, current TEXT DEFAULT '', pages INTEGER DEFAULT 0,
  error TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS job_items(
  job_id INTEGER NOT NULL, username TEXT NOT NULL, state TEXT DEFAULT 'pending',
  before_id INTEGER DEFAULT 0, pages INTEGER DEFAULT 0, posts INTEGER DEFAULT 0,
  error TEXT DEFAULT '', finished TEXT DEFAULT '',
  PRIMARY KEY(job_id, username));
'''

SHEET_BAD = re.compile(r'[\[\]\*\?/\\:]')


def now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def db_path(main_db):
    return Path(main_db).resolve().parent / 'kashf-bar.sqlite'


def connect(path):
    db = sqlite3.connect(str(path), timeout=15)
    db.row_factory = sqlite3.Row
    return db


def init(path):
    with connect(path) as db:
        db.executescript(SCHEMA)
        cols = {r[1] for r in db.execute('PRAGMA table_info(jobs)')}
        for name in ('current', 'pages'):
            if name not in cols:
                db.execute(f'ALTER TABLE jobs ADD COLUMN {name} ' +
                           ("TEXT DEFAULT ''" if name == 'current' else 'INTEGER DEFAULT 0'))
        for user in CHANNELS:
            db.execute(
                'INSERT OR IGNORE INTO channels(username,url) VALUES(?,?)',
                (user, f'{BASE}/{user}'))
    return path


# ---------------------------------------------------------------- fetching ---

def _get(url, tries=3):
    last = None
    for attempt in range(tries):
        req = urllib.request.Request(url, headers={
            'User-Agent': UA,
            'Accept-Language': 'en-US,en;q=0.9,fa;q=0.8,ru;q=0.7',
            'Accept': 'text/html,application/xhtml+xml',
        })
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.read().decode('utf-8', 'replace'), r.geturl(), r.status
        except urllib.error.HTTPError as e:
            last = f'HTTP {e.code}'
            if e.code == 429:
                time.sleep(8 * (attempt + 1))
                continue
            break
        except Exception as e:                     # noqa: BLE001 - network
            last = f'{type(e).__name__}: {e}'
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(last or 'network failure')


def _text(fragment):
    s = re.sub(r'(?i)<br\s*/?>', '\n', fragment)
    s = re.sub(r'(?i)</(p|div)>', '\n', s)
    s = re.sub(r'<[^>]+>', '', s)
    s = ihtml.unescape(s)
    s = s.replace('\u00a0', ' ')
    s = re.sub(r'[ \t]+\n', '\n', s)
    s = re.sub(r'\n{3,}', '\n\n', s)
    return s.strip()


def parse_posts(page, username):
    """Return posts found on one public-preview page, oldest-first.

    Telegram stamps each post with the channel's own spelling of its username
    (e.g. KITATK/221, or derrick_logistics/510 for the load_price alias), so the
    reference is trusted as written instead of being compared to the URL.
    """
    out = []
    chunks = re.split(r'data-post="', page)
    for prev, chunk in zip(chunks, chunks[1:]):
        ref, block = (chunk.split('"', 1) + [''])[:2]
        m = re.fullmatch(r'([A-Za-z0-9_]+)/(\d+)', ref)
        if not m:
            continue
        if 'service_message' in prev[-400:]:      # "channel created" notices
            continue
        owner, pid = m.group(1), int(m.group(2))
        body = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', block, re.S)
        text = _text(body.group(1)) if body else ''
        tm = re.search(r'<time[^>]*datetime="([^"]+)"', block)
        views = re.search(r'tgme_widget_message_views">([^<]+)<', block)
        media = bool(re.search(
            r'tgme_widget_message_(photo|video|document|voice|roundvideo|gif|sticker|poll|location)', block))
        out.append(dict(
            username=username, post_id=pid, url=f'{BASE}/{owner}/{pid}',
            posted_at=(tm.group(1) if tm else ''), text=text,
            views=(views.group(1).strip() if views else ''),
            has_media=int(media), media=media))
    out.sort(key=lambda x: x['post_id'])
    return out


def channel_title(page, username):
    m = re.search(r'<div class="tgme_channel_info_header_title"[^>]*>.*?'
                  r'<span dir="auto">([^<]+)</span>', page, re.S)
    if m:
        return ihtml.unescape(m.group(1)).strip()
    m = re.search(r'<meta property="og:title" content="([^"]+)"', page)
    return ihtml.unescape(m.group(1)).strip() if m else ''


def fetch_channel(username, since_id=0, full=False, start_before=0, on_page=None):
    """Walk a channel's public preview from the newest post downwards.

    Since Telegram's ?before=<id> serves only posts older than that id,
    start_before resumes exactly where an interrupted run stopped, and pages
    already stored are never requested again.

    on_page(fresh_posts, oldest_id_on_page, pages) is called after every page
    so the caller can persist posts and a resume point immediately.
    Returns (pages, title, truncated).
    """
    url = f'{BASE}/s/{username}'
    before = int(start_before or 0)
    seen = set()
    title = ''
    pages = 0
    while pages < MAX_PAGES:
        html, final, _ = _get(f'{url}?before={before}' if before else url)
        if pages == 0 and '/s/' not in _path(final):
            raise RuntimeError('this channel has no public web preview '
                               '(private channel, group or bot account)')
        if not title:
            title = channel_title(html, username)
        chunk = parse_posts(html, username)
        fresh = [p for p in chunk if p['post_id'] not in seen]
        if not fresh:
            break
        seen.update(p['post_id'] for p in fresh)
        pages += 1
        oldest = min(p['post_id'] for p in chunk)
        if on_page:
            on_page(fresh, oldest, pages)
        if since_id and oldest <= since_id:
            break
        before = oldest
        time.sleep(PAGE_SLEEP)
    return pages, title, pages >= MAX_PAGES


def _path(url):
    p = url.split('://', 1)[-1]
    return p[p.find('/'):] if '/' in p else ''


# ----------------------------------------------------------------- storage ---

def save_posts(path, username, posts, title=''):
    ts = now()
    with connect(path) as db:
        for p in posts:
            db.execute(
                'INSERT INTO posts(username,post_id,url,posted_at,text,views,has_media,fetched_at) '
                'VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(username,post_id) DO UPDATE SET '
                'text=excluded.text, views=excluded.views, posted_at=excluded.posted_at, '
                'has_media=excluded.has_media WHERE posts.text!=excluded.text '
                'OR posts.views!=excluded.views OR posts.posted_at!=excluded.posted_at',
                (p['username'], p['post_id'], p['url'], p['posted_at'], p['text'],
                 p['views'], p['has_media'], ts))
        n = db.execute('SELECT count(*) FROM posts WHERE username=?', (username,)).fetchone()[0]
        db.execute('UPDATE channels SET status=?, last_error=?, checked_at=?, post_count=?, '
                   'title=CASE WHEN ?!="" THEN ? ELSE title END WHERE username=?',
                   ('ok', '', ts, n, title, title, username))


def mark_error(path, username, message):
    with connect(path) as db:
        db.execute('UPDATE channels SET status=?, last_error=?, checked_at=? WHERE username=?',
                   ('unavailable', str(message)[:400], now(), username))


# -------------------------------------------------------------------- sync ---

def known_max(path, username):
    with connect(path) as db:
        row = db.execute('SELECT max(post_id) FROM posts WHERE username=?',
                         (username,)).fetchone()
    return row[0] or 0


def sync(path, channels=None, full=False):
    """Pull channels sequentially (blocking); returns (new, seen, errors)."""
    new = 0
    errors = {}
    for user in (channels or CHANNELS):
        try:
            pages, title, truncated = fetch_channel(
                user, since_id=0 if full else known_max(path, user), full=full,
                on_page=lambda fresh, oldest, pages, _u=user: save_posts(path, _u, fresh))
            if title:
                with connect(path) as db:
                    db.execute('UPDATE channels SET title=? WHERE username=?', (title, user))
            if truncated:
                with connect(path) as db:
                    db.execute('UPDATE channels SET last_error=? WHERE username=?',
                               ('only the newest posts were readable (page cap reached)', user))
            with connect(path) as db:
                new += db.execute('SELECT count(*) FROM posts WHERE username=?', (user,)).fetchone()[0]
        except Exception as e:                      # noqa: BLE001 - report per channel
            errors[user] = str(e)[:300]
            mark_error(path, user, str(e))
        time.sleep(CHANNEL_SLEEP)
    return new, new, errors


_ACTIVE = set()
_LOCK = threading.Lock()


def _spawn(path, job, full):
    """Start one worker thread per job, never two for the same job."""
    with _LOCK:
        if job in _ACTIVE:
            return False
        _ACTIVE.add(job)
    threading.Thread(target=_run_job, args=(path, job, full),
                     name=f'tg-job-{job}', daemon=True).start()
    return True


def _run_job(path, job, full):
    """Process the job's channels in order, skipping those already finished."""
    try:
        with connect(path) as db:
            db.execute("UPDATE jobs SET state='running', finished=NULL WHERE id=?", (job,))
            items = [dict(r) for r in db.execute(
                'SELECT * FROM job_items WHERE job_id=? ORDER BY rowid', (job,))]
        errors = []
        for item in items:
            user = item['username']
            if item['state'] == 'done':       # finished before the restart: skip
                continue
            since = 0 if full else known_max(path, user)
            base_pages = item['pages'] or 0
            with connect(path) as db:
                db.execute("UPDATE job_items SET state='running' WHERE job_id=? AND username=?",
                           (job, user))
                db.execute('UPDATE jobs SET current=?, pages=? WHERE id=?', (user, base_pages, job))

            def on_page(fresh, oldest, pages, _u=user, _base=base_pages):
                save_posts(path, _u, fresh)
                with connect(path) as db:
                    db.execute('UPDATE job_items SET before_id=?, pages=?, posts=posts+? '
                               'WHERE job_id=? AND username=?',
                               (oldest, _base + pages, len(fresh), job, _u))
                    db.execute('UPDATE jobs SET pages=? WHERE id=?', (_base + pages, job))
            try:
                pages, title, truncated = fetch_channel(
                    user, since_id=since, full=full,
                    start_before=item['before_id'], on_page=on_page)
                if title:
                    with connect(path) as db:
                        db.execute('UPDATE channels SET title=? WHERE username=?', (title, user))
                if truncated:
                    with connect(path) as db:
                        db.execute('UPDATE channels SET last_error=? WHERE username=?',
                                   ('only the newest posts were readable (page cap reached)', user))
                with connect(path) as db:
                    db.execute("UPDATE job_items SET state='done', finished=? "
                               'WHERE job_id=? AND username=?', (now(), job, user))
            except Exception as e:                  # noqa: BLE001
                errors.append(f'{user}: {e}'[:300])
                mark_error(path, user, str(e))
                with connect(path) as db:
                    db.execute("UPDATE job_items SET state='failed', error=? "
                               'WHERE job_id=? AND username=?', (str(e)[:300], job, user))
            with connect(path) as db:
                done = db.execute("SELECT count(*) FROM job_items WHERE job_id=? "
                                  "AND state IN ('done','failed')", (job,)).fetchone()[0]
                posts = db.execute('SELECT coalesce(sum(posts),0) FROM job_items '
                                   'WHERE job_id=?', (job,)).fetchone()[0]
                db.execute('UPDATE jobs SET done=?, new_posts=?, seen_posts=? WHERE id=?',
                           (done, posts, posts, job))
            time.sleep(CHANNEL_SLEEP)
        with connect(path) as db:
            db.execute('UPDATE jobs SET state=?, finished=?, current=?, error=? WHERE id=?',
                       ('done_with_errors' if errors else 'done', now(), '',
                        '; '.join(errors)[:1000], job))
    except Exception as e:                          # noqa: BLE001
        with connect(path) as db:
            db.execute("UPDATE jobs SET state='failed', finished=?, error=? WHERE id=?",
                       (now(), str(e)[:800], job))
    finally:
        with _LOCK:
            _ACTIVE.discard(job)


def start_job(path, full=False, channels=None):
    """Create a resumable background pull and start it."""
    targets = list(channels or CHANNELS)
    with connect(path) as db:
        running = db.execute("SELECT id FROM jobs WHERE state='running' "
                             'ORDER BY id LIMIT 1').fetchone()
        if running:
            raise ValueError(f'کار #{running[0]} هنوز در حال اجراست؛ تا پایان آن صبر کن.')
        cur = db.execute('INSERT INTO jobs(mode,state,started,total) VALUES(?,?,?,?)',
                         ('full' if full else 'update', 'running', now(), len(targets)))
        job = cur.lastrowid
        db.executemany('INSERT OR IGNORE INTO job_items(job_id,username) VALUES(?,?)',
                       [(job, u) for u in targets])
    _spawn(path, job, full)
    return job


def resume_all(path):
    """Restart jobs that a shutdown interrupted; finished channels are skipped."""
    with connect(path) as db:
        rows = [dict(r) for r in db.execute(
            "SELECT * FROM jobs WHERE state='running' ORDER BY id")]
        for r in rows:
            db.execute("UPDATE job_items SET state='pending' WHERE job_id=? AND state='running'",
                       (r['id'],))
    started = []
    for r in rows:
        with connect(path) as db:
            left = db.execute("SELECT count(*) FROM job_items WHERE job_id=? "
                              "AND state!='done'", (r['id'],)).fetchone()[0]
        if not left:
            with connect(path) as db:
                db.execute("UPDATE jobs SET state='done', finished=? WHERE id=?",
                           (now(), r['id']))
            continue
        if _spawn(path, r['id'], r['mode'] == 'full'):
            started.append(r['id'])
    return started


def job_status(path, job):
    with connect(path) as db:
        row = db.execute('SELECT * FROM jobs WHERE id=?', (job,)).fetchone()
        if not row:
            return None
        out = dict(row)
        out['remaining'] = db.execute(
            "SELECT count(*) FROM job_items WHERE job_id=? AND state!='done'",
            (job,)).fetchone()[0]
        out['items'] = [dict(r) for r in db.execute(
            'SELECT username,state,pages,posts,error FROM job_items '
            'WHERE job_id=? ORDER BY rowid', (job,))]
    return out


# ------------------------------------------------------------------- views ---

def overview(path):
    with connect(path) as db:
        chans = [dict(r) for r in db.execute(
            'SELECT * FROM channels ORDER BY '
            "CASE status WHEN 'ok' THEN 0 WHEN 'unknown' THEN 1 ELSE 2 END, username")]
        total = db.execute('SELECT count(*) FROM posts').fetchone()[0]
        withtext = db.execute("SELECT count(*) FROM posts WHERE text!=''").fetchone()[0]
        latest = db.execute('SELECT max(posted_at) FROM posts').fetchone()[0] or ''
        per_day = [dict(r) for r in db.execute(
            'SELECT substr(posted_at,1,10) d, count(*) n FROM posts '
            'WHERE posted_at!="" GROUP BY d ORDER BY d DESC LIMIT 14')]
        job = db.execute('SELECT * FROM jobs ORDER BY id DESC LIMIT 1').fetchone()
    return dict(channels=chans, total=total, with_text=withtext, latest=latest,
                per_day=per_day, job=(dict(job) if job else None))


def posts(path, username='', query='', limit=200, offset=0):
    sql = 'SELECT * FROM posts WHERE 1=1'
    args = []
    if username:
        sql += ' AND username=?'
        args.append(username)
    if query:
        sql += ' AND (text LIKE ? OR username LIKE ?)'
        args += [f'%{query}%', f'%{query}%']
    sql += ' ORDER BY post_id DESC LIMIT ? OFFSET ?'
    args += [limit, offset]
    with connect(path) as db:
        return [dict(r) for r in db.execute(sql, args)]


# ------------------------------------------------------------------- excel ---

def _col(n):
    s = ''
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _esc(s):
    return (str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            .replace('"', '&quot;'))


def _sheet_name(name, used):
    clean = SHEET_BAD.sub('-', name).strip() or 'channel'
    clean = clean[:31]
    base, i = clean, 2
    while clean.lower() in used:
        suffix = f'~{i}'
        clean = base[:31 - len(suffix)] + suffix
        i += 1
    used.add(clean.lower())
    return clean


def _cell(ref, value):
    if value is None or value == '':
        return f'<c r="{ref}"/>'
    if isinstance(value, bool):
        value = int(value)
    if isinstance(value, (int, float)):
        return f'<c r="{ref}"><v>{value}</v></c>'
    text = str(value)[:32700]
    return (f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{_esc(text)}</t></is></c>')


def _sheet_xml(header, rows, widths):
    ncol = len(header)
    last = _col(ncol)
    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
             '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
             'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>',
             '<cols>' + ''.join(
                 f'<col min="{i+1}" max="{i+1}" width="{w}" customWidth="1"/>'
                 for i, w in enumerate(widths)) + '</cols>',
             '<sheetData>']
    parts.append('<row r="1">' + ''.join(
        f'<c r="{_col(i+1)}1" t="inlineStr" s="1"><is><t>{_esc(h)}</t></is></c>'
        for i, h in enumerate(header)) + '</row>')
    for ri, row in enumerate(rows, start=2):
        parts.append(f'<row r="{ri}">' + ''.join(
            _cell(f'{_col(ci+1)}{ri}', row[ci] if ci < len(row) else '')
            for ci in range(ncol)) + '</row>')
    parts.append('</sheetData>')
    if rows:
        parts.append(f'<autoFilter ref="A1:{last}{len(rows)+1}"/>')
    parts.append('</worksheet>')
    return ''.join(parts)


def xlsx_bytes(sheets):
    """sheets: list of (name, header, rows, widths). Returns .xlsx bytes."""
    used = set()
    names = [_sheet_name(n, used) for n, *_ in sheets]
    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
          '<Default Extension="xml" ContentType="application/xml"/>',
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>']
    ct += [f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
           'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
           for i in range(1, len(sheets) + 1)]
    ct.append('</Types>')
    wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>']
    wb += [f'<sheet name="{_esc(names[i])}" sheetId="{i+1}" r:id="rId{i+1}"/>'
           for i in range(len(sheets))]
    wb.append('</sheets></workbook>')
    rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    rels += [f'<Relationship Id="rId{i+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i+1}.xml"/>'
             for i in range(len(sheets))]
    rels.append(f'<Relationship Id="rId{len(sheets)+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>')
    rels.append('</Relationships>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
              '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
              '<fills count="3"><fill><patternFill patternType="none"/></fill>'
              '<fill><patternFill patternType="gray125"/></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FF1F5F5B"/>'
              '<bgColor indexed="64"/></patternFill></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" '
              'applyFill="1"><alignment vertical="center"/></xf></cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
              '</styleSheet>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                 '</Relationships>')
    buf = BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', ''.join(ct))
        z.writestr('_rels/.rels', root_rels)
        z.writestr('xl/workbook.xml', ''.join(wb))
        z.writestr('xl/_rels/workbook.xml.rels', ''.join(rels))
        z.writestr('xl/styles.xml', styles)
        for i, (_, header, rows, widths) in enumerate(sheets, start=1):
            z.writestr(f'xl/worksheets/sheet{i}.xml', _sheet_xml(header, rows, widths))
    return buf.getvalue()


def export_xlsx(path, username=''):
    """Build the workbook: summary + one sheet per channel (each post a row)."""
    ov = overview(path)
    sheets = [('خلاصه',
               ['کانال', 'نشانی', 'عنوان', 'وضعیت', 'تعداد پست', 'آخرین بررسی', 'خطا'],
               [[c['username'], c['url'], c['title'], c['status'], c['post_count'],
                 c['checked_at'], c['last_error']] for c in ov['channels']],
               [26, 34, 28, 12, 11, 22, 40])]
    with connect(path) as db:
        chans = [r[0] for r in db.execute(
            'SELECT username FROM channels ORDER BY username')]
        if username:
            chans = [username]
        for user in chans:
            rows = [[r['post_id'], r['posted_at'], r['text'], r['views'], r['url'],
                     'دارد' if r['has_media'] else '—', r['fetched_at']]
                    for r in db.execute(
                        'SELECT * FROM posts WHERE username=? ORDER BY post_id',
                        (user,))]
            if not rows:
                continue
            sheets.append((user,
                           ['شناسه پست', 'تاریخ انتشار (UTC)', 'متن پست', 'بازدید',
                            'پیوند', 'رسانه', 'زمان استخراج'],
                           rows, [11, 22, 90, 9, 34, 8, 22]))
    return xlsx_bytes(sheets), ov


def export_name():
    return 'kashf-bar-telegram-' + datetime.now().strftime('%Y%m%d-%H%M') + '.xlsx'
