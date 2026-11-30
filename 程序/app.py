# -*- coding: utf-8 -*-
"""海关客户库 Web 界面：查询、导出、任务控制"""
import os
import re
import sys
import json
import time
import sqlite3
import subprocess
import threading
from urllib.parse import quote

from flask import Flask, request, render_template, jsonify, Response, abort, redirect, url_for
from openpyxl import Workbook
from openpyxl.utils import get_column_letter

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(BASE), 'data')
DB = os.path.join(DATA_DIR, 'haiguan.sqlite3')
INGEST = os.path.join(BASE, 'ingest.py')
PY = sys.executable

app = Flask(__name__)
app.config['JSON_AS_ASCII'] = False

_cache = {}
_worker_lock = threading.Lock()


def db():
    conn = sqlite3.connect(DB, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def q(sql, args=(), one=False):
    conn = db()
    try:
        cur = conn.execute(sql, args)
        rows = cur.fetchall()
        return (rows[0] if rows else None) if one else rows
    finally:
        conn.close()


def state(k, default=''):
    try:
        r = q('SELECT v FROM job_state WHERE k=?', (k,), one=True)
        return r['v'] if r else default
    except Exception:
        return default


def set_state(k, v):
    conn = db()
    try:
        conn.execute('INSERT INTO job_state(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v',
                     (k, str(v)))
        conn.commit()
    finally:
        conn.close()


def cached(key, fn, ttl=120):
    now_ = time.time()
    hit = _cache.get(key)
    if hit and now_ - hit[1] < ttl:
        return hit[0]
    val = fn()
    _cache[key] = (val, now_)
    return val


# ---------------- 任务控制 ----------------

def worker_alive():
    pid = state('pid', '')
    if not pid.isdigit():
        return False
    try:
        out = subprocess.check_output(['tasklist', '/FI', f'PID eq {pid}'], text=True,
                                      encoding='gbk', errors='ignore')
        return str(pid) in out
    except Exception:
        return False


def spawn_worker(extra=None):
    with _worker_lock:
        if worker_alive():
            return False
        log = open(os.path.join(DATA_DIR, 'ingest.log'), 'a', encoding='utf-8')
        cmd = [PY, INGEST] + (extra or [])
        p = subprocess.Popen(cmd, cwd=BASE, stdout=log, stderr=subprocess.STDOUT,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        set_state('pid', p.pid)
        set_state('status', 'running')
        set_state('updated_at', time.strftime('%Y-%m-%d %H:%M:%S'))
        return True


@app.post('/api/job/<action>')
def job_action(action):
    cur = state('status')
    if action == 'start':
        if cur == 'running':
            return jsonify(ok=False, msg='任务已在运行')
        spawn_worker()
        return jsonify(ok=True, msg='已启动')
    if action == 'pause':
        set_state('status', 'paused')
        return jsonify(ok=True, msg='已暂停（当前批次结束后生效）')
    if action == 'resume':
        set_state('status', 'running')
        if not worker_alive():
            spawn_worker()
        return jsonify(ok=True, msg='继续运行')
    if action == 'stop':
        set_state('status', 'stopped')
        return jsonify(ok=True, msg='已发送停止信号')
    if action == 'finalize':
        spawn_worker(['--finalize'])
        return jsonify(ok=True, msg='已开始汇总行业分类')
    return jsonify(ok=False, msg='未知操作')


def _status_counts():
    """状态接口用：全表计数很贵，放到 60 秒缓存里，失败则保留上次结果"""
    out = {}
    for key, sql in (('companies', 'SELECT COUNT(*) n FROM companies'),
                     ('contacts', 'SELECT COUNT(*) n FROM contacts'),
                     ('records', 'SELECT SUM(records) n FROM companies')):
        try:
            out[key] = q(sql, one=True)['n'] or 0
        except Exception:
            pass
    return out


def _updated_age(updated):
    if not updated:
        return 0
    try:
        return max(0, int(time.time() - time.mktime(time.strptime(updated, '%Y-%m-%d %H:%M:%S'))))
    except Exception:
        return 0


@app.route('/api/status')
def api_status():
    st = state('status')
    rows = q("""SELECT COUNT(*) n, SUM(rows_done) r, SUM(rows_used) u, SUM(rows_zero) z,
                SUM(status='done') d, SUM(status='error') e, SUM(status='pending') p
                FROM files""", one=True) or {}
    counts = cached('stat_counts', _status_counts, ttl=60)
    updated = state('updated_at')
    return jsonify(status=st, phase=state('phase'), progress=state('progress'),
                   detail=state('detail'), current=state('current_file'),
                   message=state('message'), updated=updated, updated_age=_updated_age(updated),
                   alive=worker_alive(),
                   files=dict(files=rows['n'], done=rows['d'] or 0, error=rows['e'] or 0,
                              pending=rows['p'] or 0, rows_done=rows['r'] or 0),
                   counts=counts)


# ---------------- 页面 ----------------

@app.route('/')
def index():
    st = state('status')
    # 首页统计要扫全表，缓存 60 秒，避免每次刷新都全表聚合
    stats = cached('home_stats', lambda: q(
        """SELECT COUNT(*) companies, SUM(contact_count) contacts, SUM(records) records,
                  SUM(email_count) emails, SUM(source_files) files_hit
           FROM companies""", one=True), ttl=60) or {}
    total_files = q('SELECT COUNT(*) n FROM files', one=True)['n']
    done_files = q("SELECT COUNT(*) n FROM files WHERE status='done'", one=True)['n']
    rows_done = q('SELECT SUM(rows_done) n FROM files', one=True)['n']
    countries = cached('countries', lambda: q(
        "SELECT country c, COUNT(*) n FROM companies WHERE country<>'' GROUP BY 1 "
        "ORDER BY 2 DESC LIMIT 30"))
    industries = cached('industries', lambda: q(
        "SELECT industry c, COUNT(*) n FROM companies WHERE industry<>'' GROUP BY 1 "
        "ORDER BY 2 DESC LIMIT 30"))
    tags = cached('tags', lambda: q(
        "SELECT tags t, COUNT(*) n FROM companies WHERE tags<>'' GROUP BY 1 ORDER BY 2 DESC LIMIT 12"))
    types = cached('types', lambda: q(
        "SELECT company_type c, COUNT(*) n FROM companies WHERE company_type<>'' GROUP BY 1 "
        "ORDER BY 2 DESC LIMIT 8"))
    recent = q("""SELECT id,name,domain,country,industry,records,contact_count,email_count,tags
                  FROM companies ORDER BY records DESC LIMIT 10""")
    return render_template('index.html', st=st, stats=stats, total_files=total_files,
                           done_files=done_files, rows_done=rows_done or 0,
                           countries=countries, industries=industries, tags=tags, types=types,
                           recent=recent,
                           current=state('current_file'), message=state('message'),
                           updated=state('updated_at'), phase=state('phase'),
                           progress=state('progress'), detail=state('detail'))


@app.route('/query')
def query():
    f = parse_filters(request.args)
    searched = has_query_filters(request.args)
    page, size = f['page'], f['size']
    rows, total, pages = [], 0, 1
    if searched:
        where, args = build_where(f)
        total = q(f'SELECT COUNT(*) n FROM companies {where}', args, one=True)['n']
        rows = q(f"""SELECT id,name,domain,country,data_source,industry,industries,tags,company_type,records,contact_count,
                     email_count,email_primary,phone_primary,trade_first,trade_last,top_products,hs_codes
                     FROM companies {where} ORDER BY {f['order']} LIMIT ? OFFSET ?""",
                 args + [size, (page - 1) * size])
        pages = max(1, (total + size - 1) // size)
    countries = cached('countries_all', lambda: q(
        "SELECT country c, COUNT(*) n FROM companies WHERE country<>'' GROUP BY 1 ORDER BY 2 DESC LIMIT 200"))
    industries = cached('industries_all', lambda: q(
        "SELECT industry c, COUNT(*) n FROM companies WHERE industry<>'' GROUP BY 1 ORDER BY 2 DESC LIMIT 200"))
    types = cached('types', lambda: q(
        "SELECT company_type c, COUNT(*) n FROM companies WHERE company_type<>'' GROUP BY 1 ORDER BY 2 DESC LIMIT 8"))
    sources = cached('sources', lambda: q(
        "SELECT DISTINCT source c FROM files WHERE source<>'' ORDER BY 1"))
    from urllib.parse import urlencode
    qs = urlencode({k: v for k, v in request.args.items() if k not in ('page', 'fmt')})
    return render_template('query.html', rows=rows, total=total, page=page, pages=pages, f=f,
                           searched=searched,
                           countries=countries, industries=industries, types=types,
                           sources=sources, qs=qs)


@app.route('/company/<int:cid>')
def company(cid):
    c = q('SELECT * FROM companies WHERE id=?', (cid,), one=True)
    if not c:
        abort(404)
    contacts = q('SELECT * FROM contacts WHERE company_id=? ORDER BY (name<>\'\') DESC, id', (cid,))
    prods = q("SELECT txt,cnt FROM company_products WHERE company_id=? AND kind='p' "
              "ORDER BY cnt DESC LIMIT 20", (cid,))
    hss = q("SELECT txt,cnt FROM company_products WHERE company_id=? AND kind='h' "
            "ORDER BY cnt DESC LIMIT 12", (cid,))
    sups = q("SELECT txt,cnt FROM company_products WHERE company_id=? AND kind='s' "
             "ORDER BY cnt DESC LIMIT 12", (cid,))
    files = q('SELECT file_name,file_kw,cnt FROM company_files WHERE company_id=? '
              'ORDER BY cnt DESC LIMIT 20', (cid,))
    return render_template('company.html', c=c, contacts=contacts, prods=prods, hss=hss,
                           sups=sups, files=files)


# ---------------- 筛选 ----------------

QUERY_KEYS = ('country', 'source', 'industry', 'ctype', 'tag', 'q', 'hs')


def has_query_filters(a):
    """是否带了真正的筛选条件：排序/每页/页码不算，避免默认全表查询"""
    if any((a.get(k) or '').strip() for k in QUERY_KEYS):
        return True
    if (a.get('has_email') or '') == '1' or (a.get('multi') or '') == '1':
        return True
    try:
        return int(a.get('min_records') or 0) > 0
    except ValueError:
        return False


def parse_filters(a):
    size = min(200, max(10, int(a.get('size', 50) or 50)))
    return dict(
        country=(a.get('country') or '').strip(),
        industry=(a.get('industry') or '').strip(),
        source=(a.get('source') or '').strip(),
        tag=(a.get('tag') or '').strip(),
        ctype=(a.get('ctype') or '').strip(),
        q=(a.get('q') or '').strip(),
        hs=(a.get('hs') or '').strip(),
        has_email=a.get('has_email') == '1',
        multi=a.get('multi') == '1',
        min_records=int(a.get('min_records') or 0),
        order=a.get('order') or 'records',
        page=max(1, int(a.get('page') or 1)),
        size=size,
    )


def build_where(f, prefix=''):
    def c(n):
        return prefix + n
    conds, args = [], []
    if f['country']:
        conds.append(f'{c("country")}=?')
        args.append(f['country'])
    if f['industry']:
        conds.append(f'({c("industry")}=? OR {c("industries")} LIKE ?)')
        args += [f['industry'], f'%{f["industry"]}%']
    if f['source']:
        conds.append(f'{c("data_source")} LIKE ?')
        args.append(f'%{f["source"]}%')
    if f['tag']:
        conds.append(f'{c("tags")} LIKE ?')
        args.append(f'%{f["tag"]}%')
    if f['ctype']:
        conds.append(f'({c("company_type")}=? OR {c("company_types")} LIKE ?)')
        args += [f['ctype'], f'%{f["ctype"]}%']
    if f['has_email']:
        conds.append(f"{c('email_primary')}<>''")
    if f['multi']:
        conds.append(f'{c("contact_count")}>=2')
    if f['min_records']:
        conds.append(f'{c("records")}>=?')
        args.append(f['min_records'])
    if f['q']:
        kws = [k for k in re.split(r'\s+', f['q']) if k]
        for k in kws[:5]:
            conds.append(f'({c("name")} LIKE ? OR {c("domain")} LIKE ? OR {c("email_primary")} LIKE ? '
                         f'OR {c("country")} LIKE ? OR {c("top_products")} LIKE ? OR {c("tags")} LIKE ?)')
            args += [f'%{k}%'] * 6
    if f['hs']:
        # HS 编码只按数字匹配，兼容用户输入 8414.80 / 8414 80 等写法
        for k in [x for x in re.split(r'[\s,，;；]+', f['hs']) if x][:5]:
            kd = re.sub(r'\D', '', k) or k
            conds.append(f'{c("hs_codes")} LIKE ?')
            args.append(f'%{kd}%')
    where = ('WHERE ' + ' AND '.join(conds)) if conds else ''
    return where, args


ORDERS = {'records': 'records DESC, contact_count DESC',
          'contacts': 'contact_count DESC, records DESC',
          'name': 'name ASC',
          'recent': 'last_seen DESC',
          'country': 'country ASC, records DESC'}


# ---------------- 导出 ----------------

COLS = [('name', '公司名称'), ('domain', '域名'), ('country', '国家'),
        ('data_source', '数据来源'), ('industry', '行业'),
        ('industries', '相关行业'), ('company_type', '公司性质'), ('company_types', '全部性质'),
        ('tags', '标签'), ('records', '交易/记录数'),
        ('contact_count', '联系人数'), ('contacts_all', '联系人'),
        ('emails_all', '邮箱'), ('phones_all', '电话'), ('email_primary', '主邮箱'),
        ('phone_primary', '主电话'), ('website', '网站'), ('address', '地址'),
        ('trade_first', '首次交易'), ('trade_last', '最近交易'),
        ('top_products', '主要产品'), ('hs_codes', 'HS编码'), ('top_suppliers', '主要供应商'),
        ('source_files', '来源文件数')]

EXPORT_SQL = """SELECT c.*,
    (SELECT GROUP_CONCAT(x, ' | ') FROM (
        SELECT CASE WHEN t.name<>'' AND t.email<>'' THEN t.name||' <'||t.email||'>'
               WHEN t.name<>'' THEN t.name WHEN t.email<>'' THEN '<'||t.email||'>' END AS x
        FROM contacts t WHERE t.company_id=c.id LIMIT 12)) AS contacts_all,
    (SELECT GROUP_CONCAT(x) FROM (SELECT DISTINCT t.email AS x FROM contacts t
        WHERE t.company_id=c.id AND t.email<>'' LIMIT 12)) AS emails_all,
    (SELECT GROUP_CONCAT(x) FROM (SELECT DISTINCT t.phone AS x FROM contacts t
        WHERE t.company_id=c.id AND t.phone<>'' LIMIT 8)) AS phones_all
    FROM companies c """


def export_rows(f, limit=200000):
    where, args = build_where(f, 'c.')
    sql = EXPORT_SQL + where + f' ORDER BY c.records DESC, c.contact_count DESC LIMIT {int(limit)}'
    return where, args, sql


@app.route('/export')
def export():
    f = parse_filters(request.args)
    fmt = request.args.get('fmt', 'xlsx')
    where, args, sql = export_rows(f)
    conn = db()
    try:
        rows = conn.execute(sql, args).fetchall()
    finally:
        conn.close()
    stamp = time.strftime('%m%d_%H%M')
    if fmt == 'csv':
        def gen():
            yield '\ufeff'
            yield ','.join(c[1] for c in COLS) + '\r\n'
            for r in rows:
                vals = []
                for k, _ in COLS:
                    v = r[k] if k in r.keys() else ''
                    if isinstance(v, str):
                        v = v.replace('\n', ' ').replace('"', '""')
                    vals.append(f'"{v}"' if isinstance(v, str) else str(v if v is not None else ''))
                yield ','.join(vals) + '\r\n'
        cd = f"attachment; filename*=UTF-8''{quote('海关客户_'+stamp+'.csv')}"
        return Response(gen(), mimetype='text/csv; charset=utf-8', headers={'Content-Disposition': cd})

    wb = Workbook(write_only=True)
    ws = wb.create_sheet('客户')
    ws.append([c[1] for c in COLS])
    for r in rows:
        ws.append([r[k] if k in r.keys() else '' for k, _ in COLS])
    widths = {'公司名称': 38, '域名': 24, '国家': 10, '行业': 14, '相关行业': 24, '标签': 14,
              '联系人': 28, '邮箱': 34, '电话': 24, '网站': 30, '地址': 44, '主要产品': 40,
              'HS编码': 16, '主要供应商': 28}
    for i, (k, title) in enumerate(COLS, 1):
        ws.column_dimensions[get_column_letter(i)].width = widths.get(title, 14)
    path = os.path.join(DATA_DIR, f'导出_海关客户_{stamp}.xlsx')
    wb.save(path)
    from flask import send_file
    return send_file(path, as_attachment=True, download_name=f'海关客户_{stamp}.xlsx')


@app.route('/files')
def files():
    rows = q('SELECT * FROM files ORDER BY status<>"done", size DESC LIMIT 500')
    return render_template('files.html', rows=rows, phase=state('phase'),
                           progress=state('progress'), detail=state('detail'),
                           st=state('status'))


if __name__ == '__main__':
    os.makedirs(DATA_DIR, exist_ok=True)
    port = int(os.environ.get('HG_PORT', 8777))
    print(f'界面地址 http://127.0.0.1:{port}')
    app.run(host='127.0.0.1', port=port, debug=False, threaded=True)
