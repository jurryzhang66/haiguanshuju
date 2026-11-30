# -*- coding: utf-8 -*-
"""海关数据清洗入库 worker：支持暂停/停止/断点续跑"""
import os
import re
import sys
import json
import time
import sqlite3
import datetime
import traceback
import multiprocessing as mp

import qclean
import taxonomy
import sheetmap

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(BASE), 'data')
DB_PATH = os.path.join(DATA_DIR, 'haiguan.sqlite3')
DEFAULT_SRC = r'D:\BaiduNetdiskDownload\中国海关进出口贸易数据（2017-2025年）年\海关数据\海关数据采集'

BATCH_ROWS = 4000
PRODUCT_LIMIT = 120
PARSED_DIR = os.path.join(DATA_DIR, '_parsed')

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL DEFAULT '',
  name_norm TEXT NOT NULL DEFAULT '',
  domain TEXT NOT NULL DEFAULT '',
  country TEXT NOT NULL DEFAULT '',
  country_raw TEXT NOT NULL DEFAULT '',
  address TEXT NOT NULL DEFAULT '',
  website TEXT NOT NULL DEFAULT '',
  email_primary TEXT NOT NULL DEFAULT '',
  phone_primary TEXT NOT NULL DEFAULT '',
  industry TEXT NOT NULL DEFAULT '',
  industries TEXT NOT NULL DEFAULT '',
  industry_kw TEXT NOT NULL DEFAULT '',
  contact_count INTEGER NOT NULL DEFAULT 0,
  email_count INTEGER NOT NULL DEFAULT 0,
  records INTEGER NOT NULL DEFAULT 0,
  trade_first TEXT NOT NULL DEFAULT '',
  trade_last TEXT NOT NULL DEFAULT '',
  amount_sum REAL NOT NULL DEFAULT 0,
  top_products TEXT NOT NULL DEFAULT '',
  hs_codes TEXT NOT NULL DEFAULT '',
  top_suppliers TEXT NOT NULL DEFAULT '',
  source_files INTEGER NOT NULL DEFAULT 0,
  data_source TEXT NOT NULL DEFAULT '',
  files_sample TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '',
  company_type TEXT NOT NULL DEFAULT '',
  company_types TEXT NOT NULL DEFAULT '',
  name_source TEXT NOT NULL DEFAULT '',
  first_seen TEXT NOT NULL DEFAULT '',
  last_seen TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS company_keys(
  key_type TEXT NOT NULL, key TEXT NOT NULL, company_id INTEGER NOT NULL,
  PRIMARY KEY(key_type, key)
);
CREATE INDEX IF NOT EXISTS ix_ck_company ON company_keys(company_id);
CREATE TABLE IF NOT EXISTS contacts(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL,
  name TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  email TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  source_file TEXT NOT NULL DEFAULT '',
  first_seen TEXT NOT NULL DEFAULT '',
  UNIQUE(company_id, name, email, phone)
);
CREATE INDEX IF NOT EXISTS ix_contacts_company ON contacts(company_id);
CREATE TABLE IF NOT EXISTS company_products(
  company_id INTEGER NOT NULL, kind TEXT NOT NULL, txt TEXT NOT NULL,
  cnt INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(company_id, kind, txt)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS company_files(
  company_id INTEGER NOT NULL, file_name TEXT NOT NULL, file_kw TEXT NOT NULL DEFAULT '',
  cnt INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(company_id, file_name)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS files(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  path TEXT NOT NULL, name TEXT NOT NULL UNIQUE, size INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending', layout TEXT NOT NULL DEFAULT '',
  rows_total INTEGER NOT NULL DEFAULT 0, rows_done INTEGER NOT NULL DEFAULT 0,
  rows_used INTEGER NOT NULL DEFAULT 0, rows_zero INTEGER NOT NULL DEFAULT 0,
  companies_new INTEGER NOT NULL DEFAULT 0,
  started_at TEXT NOT NULL DEFAULT '', finished_at TEXT NOT NULL DEFAULT '',
  elapsed REAL NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS job_state(k TEXT PRIMARY KEY, v TEXT NOT NULL DEFAULT '');
"""

META_DEFAULTS = {'status': 'idle', 'message': '', 'current_file': '', 'updated_at': '',
                 'source_dir': DEFAULT_SRC}


_NOW_CACHE = [0.0, '']


def now():
    """性能优化第二阶段：同一秒内复用时间字符串，避免每行多次 strftime"""
    t = time.time()
    if int(t) == int(_NOW_CACHE[0]):
        return _NOW_CACHE[1]
    s = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    _NOW_CACHE[0] = t
    _NOW_CACHE[1] = s
    return s


def _blank_row(raw):
    """空行判断：数值/日期/布尔都算非空，避免逐格 str() 分配"""
    for c in raw:
        if c is None:
            continue
        if isinstance(c, str):
            if c.strip():
                return False
        else:
            return False
    return True


def connect():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=60)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA synchronous=NORMAL')
    conn.execute('PRAGMA cache_size=-80000')
    conn.execute('PRAGMA temp_store=MEMORY')
    return conn


def update_data_sources(conn):
    """按 company_files → files.source 汇总每家公司的数据来源，如 海关;领英"""
    cur = conn.cursor()
    cur.execute('DROP TABLE IF EXISTS _company_sources')
    cur.execute("""CREATE TEMP TABLE _company_sources AS
        SELECT cf.company_id AS cid, GROUP_CONCAT(cf.x, ';') AS src
        FROM (
            SELECT DISTINCT cf.company_id AS company_id, f.source AS x
            FROM company_files cf JOIN files f ON f.name = cf.file_name
            WHERE f.source <> ''
            ORDER BY cf.company_id,
                     CASE f.source WHEN '海关' THEN 0 WHEN '领英' THEN 1 ELSE 2 END,
                     f.source
        ) cf
        GROUP BY cf.company_id""")
    # 相关子查询必须走索引，否则 380 万行会退化成全表扫描
    cur.execute('CREATE INDEX IF NOT EXISTS _ix_company_sources ON _company_sources(cid)')
    cur.execute("""UPDATE companies SET data_source=COALESCE(
        (SELECT src FROM _company_sources WHERE cid=companies.id),'')""")
    cur.execute('DROP TABLE _company_sources')
    conn.commit()


def init_db(conn):
    conn.executescript(SCHEMA)
    for k, v in META_DEFAULTS.items():
        conn.execute('INSERT OR IGNORE INTO job_state(k,v) VALUES(?,?)', (k, v))
    # 老库补列（不丢数据）
    cols = {r[1] for r in conn.execute('PRAGMA table_info(companies)')}
    for name in ('company_type', 'company_types'):
        if name not in cols:
            conn.execute(f"ALTER TABLE companies ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
    added_source = False
    if 'data_source' not in cols:
        conn.execute("ALTER TABLE companies ADD COLUMN data_source TEXT NOT NULL DEFAULT ''")
        added_source = True
    fcols = {r[1] for r in conn.execute('PRAGMA table_info(files)')}
    if 'source' not in fcols:
        conn.execute("ALTER TABLE files ADD COLUMN source TEXT NOT NULL DEFAULT ''")
        added_source = True
    if added_source:
        # 老库回填：领英目录优先于父级“海关数据”目录
        conn.execute("""UPDATE files SET source=CASE
            WHEN path LIKE '%领英%' OR path LIKE '%玲英%' THEN '领英'
            WHEN path LIKE '%海关%' THEN '海关'
            ELSE source END WHERE source=''""")
        conn.commit()
        update_data_sources(conn)
    conn.commit()


def set_state(conn, k, v):
    conn.execute('INSERT INTO job_state(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v', (k, v))


def get_state(conn, k, default=''):
    row = conn.execute('SELECT v FROM job_state WHERE k=?', (k,)).fetchone()
    return row[0] if row else default


def set_progress(conn, phase, pct, detail=''):
    """把当前阶段写进 job_state，供界面轮询显示（phase/progress/detail）"""
    set_state(conn, 'phase', phase)
    set_state(conn, 'progress', f'{pct:.1f}')
    set_state(conn, 'detail', detail)
    set_state(conn, 'updated_at', now())
    conn.commit()


FILE_PREFIX_RE = re.compile(
    r'(?i)^(第?\d+[\.、]?\s*)?(海关数据|二次采集|完整版|完整版本|开发版|开发部|黄砖会员|黄钻会员|黄砖|黄钻|精搜|匹配|导出|采集|领英|玲英|美国海关数据|海关编码|海关数据采集|数据)+')
COUNTRY_NAME_TOKENS = ['美国', '俄罗斯', '巴基斯坦', '英国', '德国', '法国', '西班牙', '意大利',
                       '葡萄牙', '荷兰', '土耳其', '印度', '越南', '日本', '韩国', '巴西',
                       '墨西哥', '加拿大', '波兰', '泰国', '印尼', '马来西亚', '沙特', '阿联酋']


def file_keyword(filename):
    s = os.path.splitext(filename)[0]
    s = re.sub(r'\.txt$', '', s, flags=re.I)
    s = re.sub(r'\.baiduyun\.p$', '', s, flags=re.I)
    s = FILE_PREFIX_RE.sub(' ', s)
    for c in COUNTRY_NAME_TOKENS:
        s = s.replace(c, ' ')
    s = re.sub(r'^[\d\.\s_\-]+', '', s)
    s = re.sub(r'[\d\.]+$', '', s)
    s = re.sub(r'\(.*?\)', ' ', s)
    s = s.replace('_', ' ')
    s = qclean._WS.sub(' ', s).strip(' ._')
    return s[:80]


def date_only(s):
    s = qclean.text(s)
    if not s:
        return ''
    m = re.match(r'(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})', s)
    if m:
        return f'{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}'
    return ''


def amount_of(s):
    s = qclean.text(s)
    if not s:
        return 0.0
    s = s.replace(',', '').replace(' ', '')
    m = re.search(r'\d+(?:\.\d+)?', s)
    if not m:
        return 0.0
    try:
        v = float(m.group(0))
    except Exception:
        return 0.0
    return v if v < 1e12 else 0.0


def hs_of(s):
    s = qclean.text(s)
    if not s:
        return ''
    m = re.search(r'\b(\d{6,10})\b', s)
    if m:
        return m.group(1)[:10]
    m = re.search(r'\b(\d{4})\b', s)
    return m.group(1) if m else ''


def prepare_row(fields):
    """纯清洗：把一行原始字段变成可 JSON 序列化的入库记录（可在子进程执行）"""
    company = qclean.clean_company(fields.get('company', ''))
    lead = bool(fields.get('lead'))
    if lead:
        company = ''
    website = qclean.text(fields.get('website', ''))
    emails = qclean.find_emails(fields.get('email', ''))
    phones = qclean.find_phones(fields.get('phone', ''))
    dom = qclean.domain_of(website)
    if not dom and emails:
        for e in emails:
            d = qclean.email_domain(e)
            if d and not qclean.is_generic_mail_domain(d):
                dom = d
                break
    if not dom and fields.get('url'):
        dom = qclean.domain_of(fields['url'])
    name_source = 'name' if company else ''
    if not company:
        if dom:
            company = dom
            name_source = 'domain'
        elif emails:
            d = qclean.email_domain(emails[0])
            if d and not qclean.is_generic_mail_domain(d):
                company = d
                dom = d
                name_source = 'domain'
    if not company and not fields.get('contact') and not emails and not phones:
        return {'skip': 1}
    if not company:
        return {'skip': 1}

    country_raw = qclean.text(fields.get('country', ''))
    country = qclean.country_norm(country_raw)
    addr_country = qclean.country_from_address(fields.get('address', ''))
    if addr_country and (not country or country_raw.lower().replace('+', ' ').strip()
                         in ('united states', 'usa', 'us', 'america')):
        country = addr_country
    # 名称键加国家前缀：避免 "global trading" 这类通用名把不同国家的公司并成一家
    nm = ''
    if name_source == 'name':
        k = qclean.name_key(company)
        if qclean.name_key_ok(k):
            nm = f'{k}@{country}' if country else k

    contacts = []
    names = qclean.parse_contacts(fields.get('contact', ''))
    if not names:
        t = qclean.text(fields.get('title', ''))
        if t and not re.search(r'(?i)(manager|director|president|ceo|owner|sales|purchas)', t):
            names = [(t, '')]
    if names:
        for i, (nm_, ti) in enumerate(names):
            em = emails[i] if i < len(emails) else (emails[0] if emails else '')
            ph = phones[i] if i < len(phones) else (phones[0] if phones else '')
            contacts.append([nm_, ti, em, ph])
        for e in emails[len(names):]:
            contacts.append(['', '', e, ''])
        if not emails:
            for ph_ in phones[len(names):]:
                contacts.append(['', '', '', ph_])
    else:
        for e in emails:
            contacts.append(['', '', e, phones[0] if phones else ''])
        if not emails:
            for ph_ in phones:
                contacts.append(['', '', '', ph_])

    rec = {
        'company': company,
        'name_source': name_source,
        'wmb': fields.get('wmb', '') if not lead else '',
        'dom': dom,
        'dom_key': ('lead:' + dom) if (lead and dom) else dom,
        'nm': nm,
        'country_raw': country_raw,
        'country': country,
        'address': qclean.text(fields.get('address', '')),
        'website': website,
        'email': emails[0] if emails else '',
        'phone': phones[0] if phones else '',
        'date': date_only(fields.get('date', '')),
        'amount': amount_of(fields.get('amount', '')),
    }
    if contacts:
        rec['contacts'] = contacts

    prod = qclean.clean_product(fields.get('product', '')) or qclean.text(fields.get('keyword', ''))
    if prod:
        rec['product'] = prod[:PRODUCT_LIMIT]
    hs = hs_of(fields.get('hs', ''))
    if hs and hs.isdigit() and len(hs) >= 4:
        rec['hs'] = hs
    sup = qclean.name_key(fields.get('supplier', '')) if fields.get('supplier') else ''
    if sup:
        rec['supplier'] = sup[:80]
    return rec


class Ingest:
    def __init__(self, conn, verbose=True):
        self.conn = conn
        self.cur = conn.cursor()
        self.verbose = verbose
        self.dom_map = {}
        self.name_map = {}
        self.wmb_map = {}
        self.redirect = {}
        self.pending = {}
        self.contacts_buf = []
        self.prod_buf = []
        self.filebuf = {}
        self.keys_buf = []      # 性能优化 第4项：company_keys 批量写入
        self.icache = {}
        self.row_count = 0

    def load_keys(self):
        t0 = time.time()
        for kt, k, cid in self.cur.execute('SELECT key_type,key,company_id FROM company_keys'):
            if kt == 'domain':
                self.dom_map[k] = cid
            elif kt == 'name':
                self.name_map[k] = cid
            elif kt == 'wmb':
                self.wmb_map[k] = cid
        if self.verbose:
            print(f'[keys] domain={len(self.dom_map)} name={len(self.name_map)} wmb={len(self.wmb_map)} '
                  f'{time.time()-t0:.1f}s', flush=True)

    def canon(self, cid):
        while cid in self.redirect:
            cid = self.redirect[cid]
        return cid

    def new_company(self, name, name_source):
        ts = now()
        self.cur.execute(
            'INSERT INTO companies(name,name_norm,name_source,first_seen,last_seen) VALUES(?,?,?,?,?)',
            (name, qclean.name_key(name), name_source, ts, ts))
        cid = self.cur.lastrowid
        p = self.pending_of(cid)
        p['name'] = name
        p['name_source'] = name_source
        p['is_new'] = True
        return cid

    def pending_of(self, cid):
        p = self.pending.get(cid)
        if p is None:
            p = dict(name='', name_source='', domain='', country='', country_raw='', address='',
                     website='', email='', phone='', records=0, amount=0.0, first='', last='',
                     last_seen='', files={}, is_new=False, pk={}, hk={}, sk={}, fkw={})
            self.pending[cid] = p
        return p

    def merge_company(self, src, dst):
        src = self.canon(src)
        dst = self.canon(dst)
        if src == dst:
            return dst
        cur = self.cur
        # 先落盘缓冲的身份键，保证下面的 UPDATE 能看到它们（与原逐行写入语义一致）
        self.flush_keys()
        cols = ('id,records,amount_sum,trade_first,trade_last,name,name_source,country,address,'
                'website,email_primary,phone_primary,domain,first_seen,last_seen')
        a = cur.execute(f'SELECT {cols} FROM companies WHERE id=?', (dst,)).fetchone()
        b = cur.execute(f'SELECT {cols} FROM companies WHERE id=?', (src,)).fetchone()
        if not a or not b:
            self.redirect[src] = dst
            return dst
        # 防并链：已经很大的公司不再被并入，避免越滚越大
        if (a[1] or 0) > 20000 or (b[1] or 0) > 20000:
            return dst
        av, bv = list(a), list(b)
        rec = av[1] + bv[1]
        amt = av[2] + bv[2]
        first = min([x for x in (av[3], bv[3]) if x] or [''])
        last = max(av[4], bv[4])
        name, nsrc = av[5], av[6]
        if (not name or nsrc == 'domain') and bv[6] != 'domain' and bv[5]:
            name, nsrc = bv[5], bv[6]
        country = av[7] or bv[7]
        addr = av[8] if len(av[8]) >= len(bv[8]) else bv[8]
        web = av[9] or bv[9]
        em = av[10] or bv[10]
        ph = av[11] or bv[11]
        dom = av[12] or bv[12]
        fs = min([x for x in (av[13], bv[13]) if x] or [now()])
        ls = max(av[14], bv[14])
        cur.execute("""UPDATE companies SET records=?,amount_sum=?,trade_first=?,trade_last=?,
            name=?,name_source=?,country=?,address=?,website=?,email_primary=?,phone_primary=?,
            domain=?,first_seen=?,last_seen=? WHERE id=?""",
                    (rec, amt, first, last, name, nsrc, country, addr, web, em, ph, dom, fs, ls, dst))
        cur.execute('UPDATE OR IGNORE contacts SET company_id=? WHERE company_id=?', (dst, src))
        cur.execute('DELETE FROM contacts WHERE company_id=?', (src,))
        cur.execute('UPDATE OR IGNORE company_products SET company_id=? WHERE company_id=?', (dst, src))
        cur.execute('DELETE FROM company_products WHERE company_id=?', (src,))
        cur.execute('UPDATE OR IGNORE company_files SET company_id=? WHERE company_id=?', (dst, src))
        cur.execute('DELETE FROM company_files WHERE company_id=?', (src,))
        cur.execute('UPDATE OR IGNORE company_keys SET company_id=? WHERE company_id=?', (dst, src))
        cur.execute('DELETE FROM company_keys WHERE company_id=?', (src,))
        cur.execute('DELETE FROM companies WHERE id=?', (src,))
        # 同时清掉旧的身份键缓存，防止后续行再指回已被删除的 id
        self.redirect[src] = dst
        p = self.pending.pop(src, None)
        q = self.pending_of(dst)
        if p:
            q['records'] += p['records']
            q['amount'] += p['amount']
            if p['first'] and (not q['first'] or p['first'] < q['first']):
                q['first'] = p['first']
            if p['last'] > q['last']:
                q['last'] = p['last']
            q['files'].update(p['files'])
            for k, v in p['fkw'].items():
                if k in q['fkw']:
                    q['fkw'][k] += v
                elif len(q['fkw']) < 6:
                    q['fkw'][k] = v
            for d in ('pk', 'hk', 'sk'):
                limit = 12 if d == 'pk' else 8
                for k, v in p[d].items():
                    if k in q[d]:
                        q[d][k] += v
                    elif len(q[d]) < limit:
                        q[d][k] = v
            for f in ('address', 'website', 'email', 'phone', 'country', 'domain'):
                if not q[f] and p[f]:
                    q[f] = p[f]
            if (not q['name'] or q['name_source'] == 'domain') and p['name_source'] != 'domain' and p['name']:
                q['name'] = p['name']
                q['name_source'] = p['name_source']
        return dst

    def resolve(self, wmb, dom, nm, display_name, name_source, country_raw, country, address,
                website, email, phone, fname, fkw, dom_key=None):
        dk = dom_key if dom_key is not None else dom
        cands = []
        if wmb:
            c = self.wmb_map.get(wmb)
            if c:
                cands.append(self.canon(c))
        if dk:
            c = self.dom_map.get(dk)
            if c:
                cands.append(self.canon(c))
        if nm:
            c = self.name_map.get(nm)
            if c:
                cands.append(self.canon(c))
        cid = None
        if cands:
            primary = cands[0]
            for c in cands[1:]:
                if c != primary:
                    primary = self.merge_company(c, primary)
            cid = primary
        if cid is None:
            if not display_name:
                return None
            cid = self.new_company(display_name, name_source or 'name')

        p = self.pending_of(cid)
        for kt, key, mp in (('wmb', wmb, self.wmb_map), ('domain', dk, self.dom_map),
                            ('name', nm, self.name_map)):
            if key and key not in mp:
                mp[key] = cid
                self.keys_buf.append((kt, key, cid))
        if display_name:
            if not p['name'] or (p['name_source'] == 'domain' and name_source != 'domain'):
                p['name'] = display_name
                p['name_source'] = name_source or 'name'
        if dom and not p['domain']:
            p['domain'] = dom
        for f, v in (('country_raw', country_raw), ('country', country), ('address', address),
                     ('website', website), ('email', email), ('phone', phone)):
            if v and not p[f]:
                p[f] = v
        if fname:
            key = (cid, fname)
            if key in self.filebuf:
                self.filebuf[key] = (fkw, self.filebuf[key][1] + 1)
            else:
                self.filebuf[key] = (fkw, 1)
            if fkw and fkw in p['fkw']:
                p['fkw'][fkw] += 1
            elif fkw and len(p['fkw']) < 6:
                p['fkw'][fkw] = 1
        return cid

    def apply_prepared(self, rec, fname, fkw):
        """把 prepare_row 的结果写入去重/缓冲；清洗已在解析进程完成"""
        if rec.get('skip'):
            return 0
        cid = self.resolve(rec.get('wmb', ''), rec.get('dom', ''), rec.get('nm', ''),
                           rec.get('company', ''), rec.get('name_source', ''),
                           rec.get('country_raw', ''), rec.get('country', ''),
                           rec.get('address', ''), rec.get('website', ''),
                           rec.get('email', ''), rec.get('phone', ''), fname, fkw,
                           dom_key=rec.get('dom_key', ''))
        if not cid:
            return 0

        p = self.pending_of(cid)
        p['records'] += 1
        d = rec.get('date', '')
        if d:
            if not p['first'] or d < p['first']:
                p['first'] = d
            if d > p['last']:
                p['last'] = d
        p['amount'] += rec.get('amount', 0.0)
        p['last_seen'] = now()

        for nm_, ti, em, ph in rec.get('contacts', ()):
            self.contacts_buf.append((cid, nm_, ti, em, ph, fname, now()))

        prod = rec.get('product')
        if prod:
            self.prod_buf.append((cid, 'p', prod))
            if len(p['pk']) < 12:
                p['pk'][prod] = p['pk'].get(prod, 0) + 1
        hs = rec.get('hs')
        if hs:
            self.prod_buf.append((cid, 'h', hs))
            if len(p['hk']) < 8:
                p['hk'][hs] = p['hk'].get(hs, 0) + 1
        sup = rec.get('supplier')
        if sup:
            self.prod_buf.append((cid, 's', sup))
            if len(p['sk']) < 8:
                p['sk'][sup] = p['sk'].get(sup, 0) + 1
        return 1

    def add_row(self, fields, fname, fkw):
        return self.apply_prepared(prepare_row(fields), fname, fkw)

    def flush_keys(self):
        if self.keys_buf:
            self.cur.executemany(
                'INSERT OR IGNORE INTO company_keys(key_type,key,company_id) VALUES(?,?,?)',
                self.keys_buf)
            self.keys_buf.clear()

    def flush(self):
        if not self.pending:
            return
        self.flush_keys()
        cur = self.cur
        ids = list(self.pending.keys())
        existing = {}
        chunk = 3000
        for i in range(0, len(ids), chunk):
            part = ids[i:i + chunk]
            q = ('SELECT id,records,amount_sum,trade_first,trade_last,name,name_source,country,'
                 'address,website,email_primary,phone_primary,domain,first_seen FROM companies '
                 'WHERE id IN (%s)' % ','.join('?' * len(part)))
            for r in cur.execute(q, part):
                existing[r[0]] = r
        updates = []
        for cid, p in self.pending.items():
            r = existing.get(cid)
            if r is None:
                continue
            _, old_rec, old_amt, f1, l1, name, nsrc, ctry, addr, web, em, ph, dom, fs = r
            new_name, new_src = name, nsrc
            if p['name'] and (not name or (nsrc == 'domain' and p['name_source'] != 'domain')):
                new_name, new_src = p['name'], p['name_source']
            new_first = f1
            if p['first'] and (not f1 or p['first'] < f1):
                new_first = p['first']
            new_last = p['last'] if p['last'] > l1 else l1
            updates.append((old_rec + p['records'], old_amt + p['amount'], new_first, new_last,
                            new_name, new_src, ctry or p['country'], addr or p['address'],
                            web or p['website'], em or p['email'], ph or p['phone'],
                            dom or p['domain'], p['last_seen'] or now(),
                            min([x for x in (fs, now()) if x]) if fs else now(), cid))
        if updates:
            cur.executemany("""UPDATE companies SET records=?,amount_sum=?,trade_first=?,trade_last=?,
                name=?,name_source=?,country=?,address=?,website=?,email_primary=?,phone_primary=?,
                domain=?,last_seen=?,first_seen=? WHERE id=?""", updates)

        for cid, p in self.pending.items():
            if cid in existing:
                continue
            cur.execute("""UPDATE companies SET records=?,amount_sum=?,trade_first=?,trade_last=?,
                country=?,address=?,website=?,email_primary=?,phone_primary=?,domain=?,
                name=CASE WHEN ?<>'' THEN ? ELSE name END,
                name_source=CASE WHEN ?<>'' THEN ? ELSE name_source END,
                last_seen=? WHERE id=?""",
                        (p['records'], p['amount'], p['first'], p['last'], p['country'],
                         p['address'], p['website'], p['email'], p['phone'], p['domain'],
                         p['name'], p['name'], p['name'], p['name_source'], p['last_seen'], cid))

        if self.contacts_buf:
            cur.executemany(
                """INSERT INTO contacts(company_id,name,title,email,phone,source_file,first_seen)
                   VALUES(?,?,?,?,?,?,?)
                   ON CONFLICT(company_id,name,email,phone) DO UPDATE SET
                     title=CASE WHEN contacts.title='' THEN excluded.title ELSE contacts.title END
                   """, self.contacts_buf)
            self.contacts_buf.clear()
        if self.prod_buf:
            cur.executemany(
                """INSERT INTO company_products(company_id,kind,txt,cnt) VALUES(?,?,?,1)
                   ON CONFLICT(company_id,kind,txt) DO UPDATE SET cnt=cnt+1""", self.prod_buf)
            self.prod_buf.clear()
        if self.filebuf:
            cur.executemany(
                """INSERT INTO company_files(company_id,file_name,file_kw,cnt) VALUES(?,?,?,?)
                   ON CONFLICT(company_id,file_name) DO UPDATE SET cnt=cnt+excluded.cnt""",
                [(cid, fn, fkw, c) for (cid, fn), (fkw, c) in self.filebuf.items()])
            self.filebuf.clear()

        # 行业与公司性质不再在 flush 里增量判定：finalize 会按同一口径全量重算一次，
        # 增量结果必然被覆盖，这里删掉可省下每批 4000 行的全词库扫描（性能优化 第1项）
        self.pending.clear()

    def check_control(self):
        st = get_state(self.conn, 'status', 'running')
        while st == 'paused':
            time.sleep(1.5)
            self.conn.commit()
            st = get_state(self.conn, 'status', 'running')
        return st

    def update_job(self, **kw):
        for k, v in kw.items():
            set_state(self.conn, k, str(v))
        set_state(self.conn, 'updated_at', now())

    def _field_iter(self, path, layout, jpath, stream=None):
        """字段来源：优先读预解析的 JSONL（多进程产出），否则直接读表格
        stream 由 sheetmap.detect_and_stream 提供（已只加载一次工作簿），为 None 时自行打开"""
        if jpath and os.path.exists(jpath):
            with open(jpath, encoding='utf-8') as fh:
                for line in fh:
                    try:
                        yield json.loads(line)
                    except Exception:
                        yield {}
            return
        if stream is None:
            stream = ((s, r) for s, rows in sheetmap.open_reader(path)[1]() for r in rows)
        for fields in self._iter_fields(stream, layout):
            yield fields

    def _iter_fields(self, stream, layout):
        """按 sheet 边界做表头跳行，与原实现逐行等价"""
        cur_sheet = None
        first_of_sheet = True
        for sheet, raw in stream:
            if sheet != cur_sheet:
                cur_sheet = sheet
                first_of_sheet = True
            if not isinstance(raw, (list, tuple)):
                continue
            if _blank_row(raw):
                continue
            if first_of_sheet:
                first_of_sheet = False
                hits = sum(1 for c in raw if sheetmap._HLOOKUP.get(sheetmap._norm_header(c)))
                if hits >= 2:
                    continue
            try:
                yield sheetmap.extract(raw, layout)
            except Exception:
                yield {}

    def run_file(self, fid, path, fname, fkw):
        cur = self.cur
        row = cur.execute('SELECT rows_done FROM files WHERE id=?', (fid,)).fetchone()
        rows_done = row[0] if row else 0
        cur.execute("UPDATE files SET status='running', started_at=CASE WHEN started_at='' THEN ? "
                    "ELSE started_at END, error='' WHERE id=?", (now(), fid))
        self.conn.commit()
        t0 = time.time()
        jpath = os.path.join(PARSED_DIR, f'{fid}.jsonl')
        stream = None
        if os.path.exists(jpath):
            layout = {'mode': 'jsonl', 'mode_desc': '预解析(多进程)'}
            cur.execute('UPDATE files SET layout=? WHERE id=?', (layout['mode_desc'], fid))
        else:
            # 性能优化 第3项：判定布局与正式读取共用同一次 load_workbook
            layout, stream = sheetmap.detect_and_stream(path)
            cur.execute('UPDATE files SET layout=? WHERE id=?',
                        (layout.get('mode_desc', layout['mode'])[:150], fid))
        self.conn.commit()
        gidx = 0
        state = {'pending': 0, 'used': 0, 'zero': 0}

        def do_flush():
            self.flush()
            cur.execute("UPDATE files SET rows_done=rows_done+?, rows_used=rows_used+?, "
                        "rows_zero=rows_zero+? WHERE id=?",
                        (state['pending'], state['used'], state['zero'], fid))
            state['pending'] = state['used'] = state['zero'] = 0
            self.conn.commit()

        was_paused = False
        for fields in self._field_iter(path, layout, jpath, stream):
            gidx += 1
            if gidx <= rows_done:
                continue
            try:
                if fields.get('_p'):
                    got = self.apply_prepared(fields, fname, fkw)
                else:
                    got = self.add_row(fields, fname, fkw)
            except Exception:
                got = 0
            if got:
                state['used'] += 1
            else:
                state['zero'] += 1
            state['pending'] += 1
            if state['pending'] >= BATCH_ROWS:
                do_flush()
                st = self.check_control()
                if st != 'running':
                    cur.execute('UPDATE files SET status=?, elapsed=elapsed+? WHERE id=?',
                                ('paused' if st == 'paused' else 'stopped', time.time() - t0, fid))
                    self.conn.commit()
                    was_paused = True
                    break
                self.update_job(current_file=fname)
                if self.verbose:
                    n = cur.execute('SELECT COUNT(*) FROM companies').fetchone()[0]
                    print(f'  {fname}: rows={gidx} companies={n}', flush=True)
        if was_paused:
            return 'paused'
        do_flush()
        cur.execute('UPDATE files SET status="done", finished_at=?, elapsed=elapsed+?, '
                    'rows_total=rows_done WHERE id=?', (now(), time.time() - t0, fid))
        self.conn.commit()
        if os.path.exists(jpath):
            try:
                os.remove(jpath)
            except OSError:
                pass
        if self.verbose:
            print(f'[done] {fname}: rows={gidx} used={state["used"]} {time.time()-t0:.0f}s', flush=True)
        return 'done'


def _parse_task(job):
    """子进程任务：清洗一行并写 JSONL（性能优化第二阶段：清洗搬到解析进程）"""
    fid, path, name, out = job
    tmp = out + '.tmp'
    try:
        # 性能优化 第3项：一次加载同时完成布局判定与逐行解析（原为两次 load_workbook）
        layout, stream = sheetmap.detect_and_stream(path)
        n = 0
        cur_sheet = None
        first = True
        with open(tmp, 'w', encoding='utf-8') as fh:
            for sheet, raw in stream:
                if sheet != cur_sheet:
                    cur_sheet = sheet
                    first = True
                if not isinstance(raw, (list, tuple)):
                    continue
                if _blank_row(raw):
                    continue
                if first:
                    first = False
                    hits = sum(1 for c in raw
                               if sheetmap._HLOOKUP.get(sheetmap._norm_header(c)))
                    if hits >= 2:
                        continue
                try:
                    rec = prepare_row(sheetmap.extract(raw, layout))
                except Exception:
                    rec = {'skip': 1}
                rec['_p'] = 1
                fh.write(json.dumps({k: v for k, v in rec.items() if v},
                                    ensure_ascii=False))
                fh.write('\n')
                n += 1
        os.replace(tmp, out)
        return (fid, name, n, layout.get('mode_desc', layout['mode']), '')
    except Exception as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return (fid, name, 0, '', f'{type(e).__name__}: {e}'[:200])


def preparse_batch(items, workers, verbose=True):
    """多进程预解析一批文件，返回 {fid: (行数, 错误)}"""
    os.makedirs(PARSED_DIR, exist_ok=True)
    jobs = [(fid, path, name, os.path.join(PARSED_DIR, f'{fid}.jsonl'))
            for fid, path, name in items]
    out = {}
    if not jobs:
        return out
    t0 = time.time()
    n_workers = max(1, min(workers, len(jobs)))
    with mp.Pool(processes=n_workers) as pool:
        for fid, name, n, desc, err in pool.imap_unordered(_parse_task, jobs, chunksize=1):
            out[fid] = (n, err)
            if verbose:
                print(f'  [解析] {name[:40]}: {n} 行 {time.time()-t0:.0f}s'
                      f'{("  ERR " + err) if err else ""}', flush=True)
    return out


class Preparser:
    """常驻进程池：边解析边写库，避免“解析一窗→写一窗”的空转"""

    def __init__(self, workers):
        self.workers = max(1, int(workers))
        self.limit = max(self.workers * 4, 4)
        os.makedirs(PARSED_DIR, exist_ok=True)
        self.pool = mp.Pool(processes=self.workers)
        self.jobs = {}
        self.queue = []
        self.pending = {}
        self.closed = False

    def submit_all(self, jobs):
        """jobs: [(fid, path, name, size)]，按写库顺序传入"""
        for fid, path, name, size in jobs:
            self.jobs[fid] = (path, name, size)
        ordered = list(jobs)
        # 头部大文件预启动：最大的几个先解析，避免末尾长尾
        head_n = max(1, self.workers // 3)
        head = sorted(ordered, key=lambda x: -(x[3] or 0))[:head_n]
        head_ids = {j[0] for j in head}
        self.queue = head + [j for j in ordered if j[0] not in head_ids]
        self._fill()

    def _submit(self, job):
        fid, path, name, _size = job
        if self.closed or fid in self.pending:
            return
        out = os.path.join(PARSED_DIR, f'{fid}.jsonl')
        if os.path.exists(out) and os.path.getsize(out) > 0:
            self.pending[fid] = None
            return
        self.pending[fid] = self.pool.apply_async(
            _parse_task, ((fid, path, name, out),))

    def _fill(self):
        while not self.closed and len(self.pending) < self.limit and self.queue:
            self._submit(self.queue.pop(0))

    def get(self, fid):
        if fid not in self.pending:
            for i, job in enumerate(self.queue):
                if job[0] == fid:
                    self._submit(self.queue.pop(i))
                    break
            else:
                if fid in self.jobs:
                    path, name, size = self.jobs[fid]
                    self._submit((fid, path, name, size))
        ar = self.pending.pop(fid, None)
        if ar is None:
            return (0, '')
        try:
            _fid, _name, rows, _desc, err = ar.get()
        except Exception as e:
            rows, err = 0, f'{type(e).__name__}: {e}'[:200]
        if err:
            p = os.path.join(PARSED_DIR, f'{fid}.jsonl')
            try:
                if os.path.exists(p):
                    os.remove(p)
            except OSError:
                pass
        self._fill()
        return (rows, err)

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.pool.close()
            self.pool.join()
        except Exception:
            try:
                self.pool.terminate()
            except Exception:
                pass


def source_label_for_dir(src_dir):
    """按源目录名推断数据来源：领英/玲英 → 领英，海关目录 → 海关"""
    base = os.path.basename(os.path.normpath(src_dir))
    if '领英' in base or '玲英' in base:
        return '领英'
    if '海关' in base:
        return '海关'
    return base or '未知'


def register_files(conn, src_dir, source=''):
    """递归注册源目录下的表格；同名文件自动加来源后缀，避免跨来源冲突"""
    n = 0
    if not src_dir or not os.path.isdir(src_dir):
        return 0
    source = source or source_label_for_dir(src_dir)
    for dirpath, dirnames, filenames in os.walk(src_dir):
        dirnames.sort()
        for name in sorted(filenames):
            if name.startswith('~$'):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in ('.xlsx', '.xls', '.csv'):
                continue
            p = os.path.join(dirpath, name)
            n += 1
            row = conn.execute('SELECT id,source FROM files WHERE path=?', (p,)).fetchone()
            if row:
                if source and row[1] != source:
                    conn.execute('UPDATE files SET source=? WHERE id=?', (source, row[0]))
                continue
            uname = name
            if conn.execute('SELECT 1 FROM files WHERE name=?', (uname,)).fetchone():
                stem, ext2 = os.path.splitext(name)
                label = source or '文件'
                uname = f'{stem} ({label}){ext2}'
                k = 2
                while conn.execute('SELECT 1 FROM files WHERE name=?', (uname,)).fetchone():
                    uname = f'{stem} ({label}{k}){ext2}'
                    k += 1
            conn.execute('INSERT INTO files(path,name,size,source) VALUES(?,?,?,?)',
                         (p, uname, os.path.getsize(p), source))
    conn.commit()
    return n


FINAL_SCHEMA = """
CREATE INDEX IF NOT EXISTS ix_cmp_country ON companies(country);
CREATE INDEX IF NOT EXISTS ix_cmp_industry ON companies(industry);
CREATE INDEX IF NOT EXISTS ix_cmp_domain ON companies(domain);
CREATE INDEX IF NOT EXISTS ix_cmp_name_norm ON companies(name_norm);
CREATE INDEX IF NOT EXISTS ix_cmp_records ON companies(records);
CREATE INDEX IF NOT EXISTS ix_cmp_tags ON companies(tags);
CREATE INDEX IF NOT EXISTS ix_prod_kind ON company_products(kind, txt);
CREATE INDEX IF NOT EXISTS ix_contacts_email ON contacts(email);
"""


def finalize(conn, verbose=True):
    cur = conn.cursor()
    t0 = time.time()
    cur.executescript(FINAL_SCHEMA)
    conn.commit()
    cur.execute("UPDATE companies SET contact_count=(SELECT COUNT(*) FROM contacts WHERE contacts.company_id=companies.id),"
                " email_count=(SELECT COUNT(*) FROM contacts WHERE contacts.company_id=companies.id AND email<>'')")
    conn.commit()
    cur.execute("""UPDATE companies
                   SET email_primary=COALESCE((SELECT email FROM contacts WHERE company_id=companies.id AND email<>'' ORDER BY id LIMIT 1),'')
                   WHERE email_primary=''""")
    cur.execute("""UPDATE companies
                   SET phone_primary=COALESCE((SELECT phone FROM contacts WHERE company_id=companies.id AND phone<>'' ORDER BY id LIMIT 1),'')
                   WHERE phone_primary=''""")
    cur.execute("""UPDATE companies SET source_files=(SELECT COUNT(*) FROM company_files WHERE company_id=companies.id)""")
    update_data_sources(conn)
    conn.commit()

    total = cur.execute('SELECT COUNT(*) FROM companies').fetchone()[0]
    done = 0
    cache = {}
    updates = []
    # 注意：外层必须用独立游标，否则循环里 cur.execute 会打断外层结果集
    it = conn.cursor()
    for cid, name, dom, country, records in it.execute(
            'SELECT id,name,domain,country,records FROM companies'):
        prods = [r[0] for r in cur.execute(
            "SELECT txt FROM company_products WHERE company_id=? AND kind='p' ORDER BY cnt DESC LIMIT 8", (cid,))]
        hss = [r[0] for r in cur.execute(
            "SELECT txt FROM company_products WHERE company_id=? AND kind='h' ORDER BY cnt DESC LIMIT 5", (cid,))]
        sups = [r[0] for r in cur.execute(
            "SELECT txt FROM company_products WHERE company_id=? AND kind='s' ORDER BY cnt DESC LIMIT 4", (cid,))]
        fks = [r[0] for r in cur.execute(
            "SELECT file_kw FROM company_files WHERE company_id=? ORDER BY cnt DESC LIMIT 6", (cid,))]
        key = ('|'.join(prods) + '#' + '|'.join(hss) + '#' + (name or ''))
        res = cache.get(key)
        if res is None:
            res = taxonomy.classify(' ; '.join(prods), ' '.join(hss), name or '', ' '.join(fks))
            if len(cache) < 400000:
                cache[key] = res
        inds = res[0]
        fk_text = ' '.join(fks)
        if not inds:
            # 兜底：产品描述为空（纯联系人线索）时，按文件名商品词给一个行业，保证每家都有标注
            fb = taxonomy.classify_any(' ; '.join(prods), ' '.join(hss), name or '', fk_text)
            if fb:
                inds = [(fb, 0.0)]
        primary = inds[0][0] if inds else '其他/未分类'
        allinds = ';'.join(i[0] for i in inds) or primary
        ptxt = ' ; '.join(prods)
        ctype, ctypes, type_ev = taxonomy.classify_type(
            name or '', ptxt + ' ' + ' '.join(sups), fk_text, bool(records))
        tags = []
        nm = ((name or '') + ' ' + (dom or '')).lower()
        if primary in taxonomy.PET_INDUSTRIES or any(i[0] in taxonomy.PET_INDUSTRIES for i in inds):
            tags.append('宠物')
            if any(k in nm for k in taxonomy.STORE_KW) or re.search(r'pet\s?(shop|store|supply|supplies|center|centre|market|world|land)', nm):
                tags.append('宠物商店')
        if taxonomy.has_trash_kw(ptxt):
            tags.append('垃圾袋')
        updates.append((primary, allinds, ' '.join(fks)[:200], ';'.join(tags),
                        ctype, ctypes,
                        (' ; '.join(prods))[:400], (';'.join(hss))[:120],
                        (';'.join(sups))[:200], cid))
        done += 1
        if len(updates) >= 2000:
            cur.executemany("""UPDATE companies SET industry=?, industries=?, industry_kw=?, tags=?,
                company_type=?, company_types=?,
                top_products=?, hs_codes=?, top_suppliers=? WHERE id=?""", updates)
            conn.commit()
            updates.clear()
            if verbose and done % 20000 == 0:
                print(f'  归类 {done}/{total}  {time.time()-t0:.0f}s', flush=True)
    if updates:
        cur.executemany("""UPDATE companies SET industry=?, industries=?, industry_kw=?, tags=?,
            company_type=?, company_types=?,
            top_products=?, hs_codes=?, top_suppliers=? WHERE id=?""", updates)
        conn.commit()
    conn.commit()
    set_state(conn, 'status', 'completed')
    set_state(conn, 'message', f'汇总完成：{total} 家公司')
    set_state(conn, 'updated_at', now())
    conn.commit()
    if verbose:
        print(f'[finalize] {total} companies, {time.time()-t0:.0f}s', flush=True)


def finalize_fast(conn, verbose=True):
    """批量汇总：全 SQL + 一次顺序扫描，几十万家公司也能在 1-3 分钟内跑完"""
    cur = conn.cursor()
    t0 = time.time()
    # 汇总阶段要扫大表，临时加大页缓存（不改全局配置）
    cur.execute('PRAGMA cache_size=-400000')
    cur.executescript(FINAL_SCHEMA)
    conn.commit()
    set_progress(conn, '汇总-准备', 2, '索引与统计准备')
    if verbose:
        print(f'[finalize] 索引就绪 {time.time()-t0:.0f}s', flush=True)

    cur.execute("UPDATE companies SET contact_count=0, email_count=0")
    cur.execute("""UPDATE companies SET contact_count=a.n, email_count=a.e FROM (
                     SELECT company_id, COUNT(*) n, SUM(email<>'') e FROM contacts GROUP BY company_id) a
                   WHERE a.company_id=companies.id""")
    set_progress(conn, '汇总-联系人', 10, '联系人统计完成')
    if verbose:
        print(f'[finalize] 联系人统计完成 {time.time()-t0:.0f}s', flush=True)
    cur.execute("""UPDATE companies SET source_files=a.n FROM (
                     SELECT company_id, COUNT(*) n FROM company_files GROUP BY company_id) a
                   WHERE a.company_id=companies.id""")
    set_progress(conn, '汇总-来源文件数', 20, '来源文件数完成')
    if verbose:
        print(f'[finalize] 来源文件数完成 {time.time()-t0:.0f}s', flush=True)
    set_progress(conn, '汇总-数据来源', 25, '正在汇总每家公司的数据来源')
    update_data_sources(conn)
    if verbose:
        print(f'[finalize] 数据来源完成 {time.time()-t0:.0f}s', flush=True)
    # 取每个公司最早一条有邮箱/电话的联系人；用 JOIN 代替 IN 子查询，避免大表退化
    cur.execute("""UPDATE companies SET email_primary=a.email FROM (
                     SELECT m.gid AS company_id, c.email AS email
                     FROM (SELECT company_id AS gid, MIN(id) AS mid FROM contacts
                           WHERE email<>'' GROUP BY company_id) m
                     JOIN contacts c ON c.id=m.mid) a
                   WHERE companies.id=a.company_id AND companies.email_primary=''""")
    cur.execute("""UPDATE companies SET phone_primary=a.phone FROM (
                     SELECT m.gid AS company_id, c.phone AS phone
                     FROM (SELECT company_id AS gid, MIN(id) AS mid FROM contacts
                           WHERE phone<>'' GROUP BY company_id) m
                     JOIN contacts c ON c.id=m.mid) a
                   WHERE companies.id=a.company_id AND companies.phone_primary=''""")
    set_progress(conn, '汇总-邮箱电话', 35, '主邮箱/主电话回填完成')
    if verbose:
        print(f'[finalize] 统计字段完成 {time.time()-t0:.0f}s', flush=True)

    # 公司与产品表按 id 顺序同步推进，内存 O(1)
    total_est = cur.execute('SELECT COUNT(*) FROM companies').fetchone()[0]
    set_progress(conn, '汇总-分类', 35, f'准备逐家汇总 {total_est} 家')
    if verbose:
        print(f'[finalize] 开始逐家汇总 {total_est} 家 {time.time()-t0:.0f}s', flush=True)
    pit = conn.cursor()
    pit.execute('SELECT company_id,kind,txt,cnt FROM company_products ORDER BY company_id')
    prow = pit.fetchone()
    fit = conn.cursor()
    fit.execute('SELECT company_id,file_kw,cnt FROM company_files ORDER BY company_id')
    frow = fit.fetchone()
    cit = conn.cursor()
    updates = []
    done = 0
    cache = {}
    for cid, name, dom, fkw0, records in cit.execute(
            'SELECT id,name,domain,industry_kw,records FROM companies ORDER BY id'):
        # 该公司的来源文件名关键词（merge scan，内存 O(1)）
        fks = []
        while frow is not None and frow[0] < cid:
            frow = fit.fetchone()
        while frow is not None and frow[0] == cid:
            if len(fks) < 8 and frow[1]:
                fks.append(frow[1])
            frow = fit.fetchone()
        fkw = ' '.join(fks) or (fkw0 or '')
        p_top, h_top, s_top = [], [], []
        p_all_len = 0
        p_all = []
        trash = False
        while prow is not None and prow[0] < cid:
            prow = pit.fetchone()
        while prow is not None and prow[0] == cid:
            k, txt, cnt = prow[1], prow[2], prow[3]
            if k == 'p':
                if len(p_top) < 6:
                    p_top.append(txt)
                if p_all_len < 800:
                    p_all.append(txt)
                    p_all_len += len(txt) + 3
                if not trash and taxonomy.has_trash_kw(txt):
                    trash = True
            elif k == 'h':
                if len(h_top) < 5:
                    h_top.append(txt)
            elif k == 's':
                if len(s_top) < 4:
                    s_top.append(txt)
            prow = pit.fetchone()

        ptxt = ' ; '.join(p_top)
        ctxt = ' ; '.join(p_all)
        key = ctxt + '#' + ';'.join(h_top) + '#' + (name or '') + '#' + fkw
        res = cache.get(key)
        if res is None:
            inds = taxonomy.classify(ctxt, ' '.join(h_top), name or '', fkw or '')[0]
            if not inds:
                fb = taxonomy.classify_any(ctxt, ' '.join(h_top), name or '', fkw or '')
                inds = [(fb, 0.0)] if fb else []
            primary = inds[0][0] if inds else '其他/未分类'
            allinds = ';'.join(i[0] for i in inds) or primary
            ctype, ctypes, _ev = taxonomy.classify_type(
                name or '', ctxt + ' ' + ' '.join(s_top), fkw or '', bool(records))
            res = (primary, allinds, ctype, ctypes)
            if len(cache) < 500000:
                cache[key] = res
        primary, allinds, ctype, ctypes = res
        industry = primary

        tags = []
        if industry in taxonomy.PET_INDUSTRIES or '宠物' in (allinds or ''):
            tags.append('宠物')
            nm = ((name or '') + ' ' + (dom or '')).lower()
            if any(k in nm for k in taxonomy.STORE_KW) or re.search(
                    r'pet\s?(shop|store|supply|supplies|center|centre|market|world|land)', nm):
                tags.append('宠物商店')
        if trash:
            tags.append('垃圾袋')

        updates.append((industry, allinds, fkw[:200], ctype, ctypes,
                        ptxt[:400], (';'.join(h_top))[:120],
                        (';'.join(s_top))[:200], ';'.join(tags), cid))
        done += 1
        if len(updates) >= 20000:
            cur.executemany('UPDATE companies SET industry=?,industries=?,industry_kw=?,company_type=?,'
                            'company_types=?,top_products=?,hs_codes=?,top_suppliers=?,tags=? '
                            'WHERE id=?', updates)
            updates.clear()
            set_progress(conn, '汇总-分类', 35 + done / total_est * 65 if total_est else 100,
                         f'{done}/{total_est} 家公司')
            if verbose:
                print(f'  汇总 {done}/{total_est} {time.time()-t0:.0f}s', flush=True)
    if updates:
        cur.executemany('UPDATE companies SET industry=?,industries=?,industry_kw=?,company_type=?,'
                        'company_types=?,top_products=?,hs_codes=?,top_suppliers=?,tags=? '
                        'WHERE id=?', updates)
    conn.commit()
    set_state(conn, 'status', 'completed')
    set_state(conn, 'message', f'汇总完成：{done} 家公司')
    set_progress(conn, '完成', 100, f'{done} 家公司')
    if verbose:
        print(f'[finalize] {done} companies, {time.time()-t0:.0f}s', flush=True)


def main(argv):
    only = None
    reset = False
    finalize_only = False
    limit = None
    src_arg = ''
    source_arg = ''
    workers = max(1, (os.cpu_count() or 4) - 2)
    for a in argv[1:]:
        if a == '--reset':
            reset = True
        elif a == '--finalize':
            finalize_only = True
        elif a.startswith('--only='):
            only = a.split('=', 1)[1]
        elif a.startswith('--limit='):
            limit = int(a.split('=', 1)[1])
        elif a.startswith('--workers='):
            workers = int(a.split('=', 1)[1])
        elif a.startswith('--src='):
            src_arg = a.split('=', 1)[1].strip().strip('"')
        elif a.startswith('--source='):
            source_arg = a.split('=', 1)[1].strip()
    conn = connect()
    init_db(conn)
    if reset:
        for t in ('companies', 'company_keys', 'contacts', 'company_products', 'company_files',
                  'files', 'job_state'):
            conn.execute(f'DELETE FROM {t}')
        conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('companies','contacts','files')")
        conn.commit()
    if src_arg:
        src = os.path.abspath(src_arg)
        set_state(conn, 'source_dir', src)
        conn.commit()
    else:
        src = get_state(conn, 'source_dir', DEFAULT_SRC) or DEFAULT_SRC
    if not os.path.isdir(src):
        print(f'源目录不存在：{src}', flush=True)
        set_state(conn, 'status', 'idle')
        set_state(conn, 'message', f'源目录不存在：{src}')
        set_state(conn, 'updated_at', now())
        conn.commit()
        return
    source = source_arg or source_label_for_dir(src)
    n = register_files(conn, src, source)
    if finalize_only:
        finalize_fast(conn)
        return
    set_state(conn, 'status', 'running')
    set_state(conn, 'pid', str(os.getpid()))
    set_state(conn, 'message', f'源目录 {src}（来源 {source}），共 {n} 个文件')
    set_state(conn, 'updated_at', now())
    conn.commit()
    g = Ingest(conn)
    g.load_keys()
    q = ("SELECT id,path,name,size FROM files WHERE status IN "
         "('pending','running','paused','stopped','error')")
    args = []
    if only:
        q += ' AND name LIKE ?'
        args.append(f'%{only}%')
    q += ' ORDER BY size ASC, id ASC'
    todo = list(conn.execute(q, args))
    if limit:
        todo = todo[:limit]
    workers = max(1, int(workers))
    print(f'待处理 {len(todo)} 个文件，解析进程 {workers} 个', flush=True)

    ex = []
    for t in todo:
        if os.path.exists(t[1]):
            ex.append(t)
        else:
            conn.execute("UPDATE files SET status='error', error='文件不存在' WHERE id=?", (t[0],))
    conn.commit()

    prep = None
    if ex and workers > 1:
        # 性能优化第二阶段：常驻进程池，边解析边写库
        prep = Preparser(workers)
        print(f'[并行解析] 常驻 {workers} 个进程，前瞻 {prep.limit} 个文件', flush=True)
        prep.submit_all(ex)
    try:
        total_ex = len(ex)
        for idx, (fid, path, fname, size) in enumerate(ex, 1):
            set_progress(conn, '导入', (idx - 1) / total_ex * 100 if total_ex else 0,
                         f'{idx}/{total_ex} · {fname}')
            if prep:
                n, err = prep.get(fid)
                if g.verbose:
                    print(f'  [解析] {fname[:40]}: {n} 行'
                          f'{("  ERR " + err) if err else ""}', flush=True)
            fkw = file_keyword(fname)
            set_state(conn, 'current_file', fname)
            conn.commit()
            t0 = time.time()
            try:
                res = g.run_file(fid, path, fname, fkw)
            except Exception as e:
                err = f'{type(e).__name__}: {e}'[:300]
                conn.rollback()
                conn.execute("UPDATE files SET status='error', error=?, elapsed=elapsed+? WHERE id=?",
                             (err, time.time() - t0, fid))
                conn.commit()
                print(f'[ERR] {fname}: {err}', flush=True)
                continue
            if res == 'paused':
                print(f'[paused] {fname}', flush=True)
                set_state(conn, 'status', 'paused')
                conn.commit()
                return
    finally:
        if prep:
            prep.close()
    left = conn.execute("SELECT COUNT(*) FROM files WHERE status<>'done'").fetchone()[0]
    if left == 0:
        print('全部文件处理完成，开始汇总行业/标签…', flush=True)
        finalize_fast(conn)
        set_state(conn, 'status', 'completed')
        set_state(conn, 'message', '全部完成')
        conn.commit()
    else:
        set_state(conn, 'status', 'idle')
        set_state(conn, 'message', f'剩余 {left} 个文件未完成')
        conn.commit()


if __name__ == '__main__':
    try:
        main(sys.argv)
    except KeyboardInterrupt:
        try:
            conn = connect()
            set_state(conn, 'status', 'stopped')
            set_state(conn, 'updated_at', now())
            conn.commit()
        except Exception:
            pass
        print('\n已停止（可再次运行继续）')
