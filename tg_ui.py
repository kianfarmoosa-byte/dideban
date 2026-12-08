"""Screens for the Telegram cargo-discovery module."""
import tg
import screens as ui
from screens import E          # None-safe, casts numbers

STATUS = {'ok': ('فعال', 'ok'), 'unavailable': ('بدون پیش‌نمایش عمومی', 'warn'),
          'unknown': ('بررسی نشده', '')}
JOBS = {'running': 'در حال اجرا', 'done': 'پایان یافت', 'failed': 'ناموفق',
        'done_with_errors': 'پایان با خطای برخی کانال‌ها'}


def _when(ts):
    return E(ts.replace('T', ' ')[:16]) if ts else '—'


def _excerpt(text, n=170):
    t = ' '.join(text.split())
    if not t:
        return '<span class="muted">(بدون متن — فقط رسانه)</span>'
    return E(t[:n]) + ('…' if len(t) > n else '')


def _hidden(**kw):
    return ''.join(f'<input type="hidden" name="{E(k)}" value="{E(v)}">' for k, v in kw.items())


def _job_box(job):
    if not job:
        return ''
    total = job['total'] or 1
    pct = min(100, round(100 * (job['done'] or 0) / total))
    state = JOBS.get(job['state'], job['state'])
    running = job['state'] == 'running'
    body = (
        f'<div id="tgjob" data-job="{job["id"]}" data-running="{int(running)}" '
        f'data-url="/tg-status.json?job={job["id"]}">'
        f'<p>کار #{job["id"]} — {E(state)} — {job["done"]} از {job["total"]} کانال</p>'
        f'<div class="bar"><span style="width:{pct}%"></span></div>'
        f'<p class="mini">در حال خواندن: {E(job.get("current") or "—")} · '
        f'{job.get("pages") or 0} صفحه · باقی‌مانده: {job.get("remaining", 0)} کانال · '
        f'پست تازه: {job["new_posts"]} · خطا: '
        f'{E(job["error"][:300]) if job["error"] else "ندارد"}</p></div>')
    return ui.box('وضعیت استخراج', body)


def page(dbpath, p, tok, mode):
    ov = tg.overview(dbpath)
    chans = ov['channels']
    okn = sum(1 for c in chans if c['status'] == 'ok')
    badn = sum(1 for c in chans if c['status'] == 'unavailable')
    s = ui.hero(
        'کشف بار هوشمند',
        'استخراج پست‌های کانال‌های تلگرام',
        'همهٔ پست‌های کانال‌های عمومی از پیش‌نمایش وب تلگرام خوانده، تفکیک‌شده ذخیره '
        'و در یک فایل اکسل با شیت جداگانه برای هر کانال بیرون داده می‌شوند. '
        'کانال بدون پیش‌نمایش عمومی (خصوصی، گروه یا بوت) با دلیل مشخص گزارش می‌شود.')
    s += ('<div class="cards">'
          f'<div class="card">کانال فعال<strong>{okn}</strong></div>'
          f'<div class="card">کل پست‌های ذخیره‌شده<strong>{ov["total"]}</strong></div>'
          f'<div class="card">پست‌های دارای متن<strong>{ov["with_text"]}</strong></div>'
          f'<div class="card">آخرین پست<strong class="small">{_when(ov["latest"])}</strong></div>'
          f'<div class="card">بدون پیش‌نمایش<strong>{badn}</strong></div>'
          '</div>')
    if mode == 'demo':
        s += '<p class="warn">در محیط تمرینی، شبکه غیرفعال است. برای استخراج واقعی برنامه را با <code>./preview.sh --live</code> اجرا کن.</p>'

    s += ui.box('استخراج و به‌روزرسانی', (
        '<div class="row">'
        + ui.form('tg-sync', _hidden(scope='all', mode='update'), 'به‌روزرسانی همه کانال‌ها', 0, tok)
        + ui.form('tg-sync', _hidden(scope='all', mode='full'), 'استخراج کامل همه کانال‌ها', 0, tok)
        + '</div>'
        '<p class="mini">به‌روزرسانی فقط پست‌های تازه را می‌آورد و سریع است؛ استخراج کامل کل '
        'تاریخ کانال را صفحه‌به‌صفحه می‌خواند و زمان بیشتری می‌برد. هر دو در پس‌زمینه اجرا '
        'می‌شوند و صفحه را قفل نمی‌کنند. اگر برنامه بسته یا ری‌استارت شود، کار '
        'نیمه‌تمام خودکار از همان صفحهٔ آخر ادامه می‌یابد و کانال‌های تمام‌شده دوباره '
        'خوانده نمی‌شوند.</p>'
        '<div class="row"><a class="btn" href="/tg-xlsx">دانلود اکسل همه کانال‌ها</a>'
        '<a class="btn alt" href="/telegram?channel=">تازه‌سازی این صفحه</a></div>'))

    s += ui.box('افزودن کانال', ui.form(
        'tg-add',
        '<label>نام کاربری کانال (بدون @)<input name="username" placeholder="example_channel" required></label>',
        'افزودن به فهرست', 0, tok))

    job = ov['job']
    s += _job_box(job) if job else ''

    rows = []
    for c in chans:
        label, cls = STATUS.get(c['status'], (c['status'], ''))
        rows.append((
            f'<a href="/telegram?channel={E(c["username"])}">{E(c["username"])}</a>',
            E(c['title'] or '—'),
            '<span class="badge ' + cls + '">' + E(label) + '</span>',
            str(c['post_count']),
            _when(c['checked_at']),
            E((c['last_error'] or '—')[:90]),
            '<div class="row tight">'
            + ui.form('tg-sync', _hidden(scope='one', mode='update', channel=c['username']), 'به‌روزرسانی', 0, tok)
            + ui.form('tg-sync', _hidden(scope='one', mode='full', channel=c['username']), 'کامل', 0, tok)
            + '</div>'))
    s += ui.box('کانال‌ها', ui.table(
        ['کانال', 'عنوان', 'وضعیت', 'پست', 'آخرین بررسی', 'دلیل/خطا', 'عملیات'], rows))

    sel = p.get('channel', '')
    q = p.get('q', '')
    posts = tg.posts(dbpath, sel, q, limit=150)
    s += ui.box('پست‌های ذخیره‌شده' + (f' — {sel}' if sel else '') + (f' — جست‌وجو: {q}' if q else ''), (
        '<form method="get" action="/telegram" class="inline">'
        '<label>کانال<input name="channel" value="' + E(sel) + '" placeholder="همه"></label>'
        '<label>جست‌وجو در متن<input name="q" value="' + E(q) + '"></label>'
        '<button>نمایش</button></form>'
        + (f'<p><a class="btn alt" href="/tg-xlsx?channel={E(sel)}">دانلود اکسل همین کانال</a></p>' if sel else '')
        + ui.table(['کانال', 'شناسه', 'تاریخ (UTC)', 'متن', 'بازدید', 'پیوند'],
                   [(E(x['username']), E(x['post_id']), _when(x['posted_at']),
                     _excerpt(x['text']), E(x['views'] or '—'),
                     f'<a href="{E(x["url"])}" target="_blank" rel="noreferrer">منبع</a>')
                    for x in posts],
                   'هنوز پستی ذخیره نشده است؛ دکمهٔ استخراج را بزن.')))

    s += ui.box('روش کار و محدودیت‌ها', (
        '<p>منبع، نسخهٔ عمومی <code>t.me/s/&lt;channel&gt;</code> است؛ همان چیزی که تلگرام به '
        'بازدیدکنندهٔ ناشناس نشان می‌دهد. صفحه‌بندی با <code>?before=</code> تا رسیدن به '
        'قدیمی‌ترین پست انجام می‌شود و شناسهٔ هر پست کلید یکتاست، پس اجرای دوباره پست تکراری نمی‌سازد.</p>'
        '<p>محدودیت واقعی: کانال خصوصی، گروه و حساب بوت پیش‌نمایش عمومی ندارند و بدون حساب '
        'تلگرام و اتصال API قابل استخراج نیستند؛ این موارد در ستون وضعیت با دلیل ثبت می‌شوند. '
        'کانال‌هایی که ارسالشان را محدود کرده‌اند هم ممکن است فقط بخشی از تاریخ را نشان دهند.</p>'))
    return s
