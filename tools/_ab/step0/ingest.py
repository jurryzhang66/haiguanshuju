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


def now():
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def connect():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=60)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA synchronous=NORMAL')
    conn.execute('PRAGMA cache_size=-80000')
    conn.execute('PRAGMA temp_store=MEMORY')
    return conn


def init_db(conn):
    conn.executescript(SCHEMA)
    for k, v in META_DEFAULTS.items():
        conn.execute('INSERT OR IGNORE INTO job_state(k,v) VALUES(?,?)', (k, v))
    # 老库补列（不丢数据）
    cols = {r[1] for r in conn.execute('PRAGMA table_info(companies)')}
    for name in ('company_type', 'company_types'):
        if name not in cols:
            conn.execute(f"ALTER TABLE companies ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
    conn.commit()


def set_state(conn, k, v):
    conn.execute('INSERT INTO job_state(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v', (k, v))


def get_state(conn, k, default=''):
    row = conn.execute('SELECT v FROM job_state WHERE k=?', (k,)).fetchone()
    return row[0] if row else default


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
                self.cur.execute('INSERT OR IGNORE INTO company_keys(key_type,key,company_id) VALUES(?,?,?)',
                                 (kt, key, cid))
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

    def add_row(self, fields, fname, fkw):
        company = qclean.clean_company(fields.get('company', ''))
        lead = bool(fields.get('lead'))
        if lead:
            company = ''  # 网页检索线索：标题不可信的，统一用域名作公司名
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
            return 0
        if not company:
            return 0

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
        cid = self.resolve(fields.get('wmb', '') if not lead else '', dom, nm, company, name_source,
                           country_raw, country, qclean.text(fields.get('address', '')), website,
                           emails[0] if emails else '', phones[0] if phones else '', fname, fkw,
                           dom_key=('lead:' + dom) if (lead and dom) else dom)
        if not cid:
            return 0

        p = self.pending_of(cid)
        p['records'] += 1
        d = date_only(fields.get('date', ''))
        if d:
            if not p['first'] or d < p['first']:
                p['first'] = d
            if d > p['last']:
                p['last'] = d
        p['amount'] += amount_of(fields.get('amount', ''))
        p['last_seen'] = now()

        names = qclean.parse_contacts(fields.get('contact', ''))
        if not names:
            t = qclean.text(fields.get('title', ''))
            if t and not re.search(r'(?i)(manager|director|president|ceo|owner|sales|purchas)', t):
                names = [(t, '')]
        if names:
            for i, (nm_, ti) in enumerate(names):
                em = emails[i] if i < len(emails) else (emails[0] if emails else '')
                ph = phones[i] if i < len(phones) else (phones[0] if phones else '')
                self.contacts_buf.append((cid, nm_, ti, em, ph, fname, now()))
            for e in emails[len(names):]:
                self.contacts_buf.append((cid, '', '', e, '', fname, now()))
            if not emails:
                for ph_ in phones[len(names):]:
                    self.contacts_buf.append((cid, '', '', '', ph_, fname, now()))
        else:
            for e in emails:
                self.contacts_buf.append((cid, '', '', e, phones[0] if phones else '', fname, now()))
            if not emails:
                for ph_ in phones:
                    self.contacts_buf.append((cid, '', '', '', ph_, fname, now()))

        prod = qclean.clean_product(fields.get('product', '')) or qclean.text(fields.get('keyword', ''))
        if prod:
            prod = prod[:PRODUCT_LIMIT]
            self.prod_buf.append((cid, 'p', prod))
            if len(p['pk']) < 12:
                p['pk'][prod] = p['pk'].get(prod, 0) + 1
        hs = hs_of(fields.get('hs', ''))
        if hs and hs.isdigit() and len(hs) >= 4:
            self.prod_buf.append((cid, 'h', hs))
            if len(p['hk']) < 8:
                p['hk'][hs] = p['hk'].get(hs, 0) + 1
        sup = qclean.name_key(fields.get('supplier', '')) if fields.get('supplier') else ''
        if sup:
            sup = sup[:80]
            self.prod_buf.append((cid, 's', sup))
            if len(p['sk']) < 8:
                p['sk'][sup] = p['sk'].get(sup, 0) + 1
        return 1

    def flush(self):
        if not self.pending:
            return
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

        # 增量判定行业与公司性质（让界面在导入过程中就能按行业/性质筛选，finalize 再精算一次）
        cls = []
        for cid, p in self.pending.items():
            pk, hk, sk, fkw_d = p['pk'], p['hk'], p['sk'], p['fkw']
            if not (pk or hk or sk or fkw_d):
                continue
            # 代码里 p 的 name 可能是刚刚补上的
            nm = p['name'] or ''
            fkw = ' '.join(list(fkw_d)[:4])
            key = ('|'.join(pk) + '#' + '|'.join(hk) + '#' + nm)
            r = self.icache.get(key)
            if r is None:
                ptxt = ' ; '.join(pk)
                sups = ' '.join(sk)
                inds, _top = taxonomy.classify(ptxt, ' '.join(hk), nm, fkw)
                if not inds:
                    fb = taxonomy.classify_any(ptxt, ' '.join(hk), nm, fkw)
                    inds = [(fb, 0.0)] if fb else []
                primary = inds[0][0] if inds else '其他/未分类'
                allinds = ';'.join(i[0] for i in inds) or primary
                ctype, ctypes, _ev = taxonomy.classify_type(nm, ptxt + ' ' + sups, fkw,
                                                            bool(p['records']))
                r = (primary, allinds, ctype, ctypes)
                if len(self.icache) < 400000:
                    self.icache[key] = r
            cls.append((r[0], r[1], r[2], r[3], cid))
        if cls:
            cur.executemany('UPDATE companies SET industry=?,industries=?,company_type=?,'
                            'company_types=? WHERE id=?', cls)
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

    def _field_iter(self, path, layout, jpath):
        """字段来源：优先读预解析的 JSONL（多进程产出），否则直接读表格"""
        if jpath and os.path.exists(jpath):
            with open(jpath, encoding='utf-8') as fh:
                for line in fh:
                    try:
                        yield json.loads(line)
                    except Exception:
                        yield {}
            return
        reader = sheetmap.open_reader(path)[1]
        for sheet, rows in reader():
            first_of_sheet = True
            for raw in rows:
                if not isinstance(raw, (list, tuple)):
                    continue
                if all((c is None or str(c).strip() == '') for c in raw):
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
        if os.path.exists(jpath):
            layout = {'mode': 'jsonl', 'mode_desc': '预解析(多进程)'}
            cur.execute('UPDATE files SET layout=? WHERE id=?', (layout['mode_desc'], fid))
        else:
            layout = sheetmap.detect_layout(path)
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
        for fields in self._field_iter(path, layout, jpath):
            gidx += 1
            if gidx <= rows_done:
                continue
            try:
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
    """子进程任务：把一个表格解析成 JSONL（每行一条字段 JSON）"""
    fid, path, name, out = job
    try:
        layout = sheetmap.detect_layout(path)
        n = 0
        with open(out, 'w', encoding='utf-8') as fh:
            for sheet, rows in sheetmap.open_reader(path)[1]():
                first = True
                for raw in rows:
                    if not isinstance(raw, (list, tuple)):
                        continue
                    if all((c is None or str(c).strip() == '') for c in raw):
                        continue
                    if first:
                        first = False
                        hits = sum(1 for c in raw
                                   if sheetmap._HLOOKUP.get(sheetmap._norm_header(c)))
                        if hits >= 2:
                            continue
                    try:
                        fields = sheetmap.extract(raw, layout)
                    except Exception:
                        fields = {}
                    fh.write(json.dumps({k: v for k, v in fields.items() if v},
                                        ensure_ascii=False))
                    fh.write('\n')
                    n += 1
        return (fid, name, n, layout.get('mode_desc', layout['mode']), '')
    except Exception as e:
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


def register_files(conn, src_dir):
    n = 0
    for name in sorted(os.listdir(src_dir)):
        p = os.path.join(src_dir, name)
        if not os.path.isfile(p):
            continue
        if os.path.splitext(name)[1].lower() not in ('.xlsx', '.xls', '.csv'):
            continue
        conn.execute('INSERT OR IGNORE INTO files(path,name,size) VALUES(?,?,?)',
                     (p, name, os.path.getsize(p)))
        n += 1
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
    cur.executescript(FINAL_SCHEMA)
    conn.commit()

    cur.execute("UPDATE companies SET contact_count=0, email_count=0")
    cur.execute("""UPDATE companies SET contact_count=a.n, email_count=a.e FROM (
                     SELECT company_id, COUNT(*) n, SUM(email<>'') e FROM contacts GROUP BY company_id) a
                   WHERE a.company_id=companies.id""")
    cur.execute("""UPDATE companies SET source_files=a.n FROM (
                     SELECT company_id, COUNT(*) n FROM company_files GROUP BY company_id) a
                   WHERE a.company_id=companies.id""")
    cur.execute("""UPDATE companies SET email_primary=a.email FROM (
                     SELECT company_id, email FROM contacts WHERE email<>'' AND id IN
                       (SELECT MIN(id) FROM contacts WHERE email<>'' GROUP BY company_id)) a
                   WHERE a.company_id=companies.id AND companies.email_primary=''""")
    cur.execute("""UPDATE companies SET phone_primary=a.phone FROM (
                     SELECT company_id, phone FROM contacts WHERE phone<>'' AND id IN
                       (SELECT MIN(id) FROM contacts WHERE phone<>'' GROUP BY company_id)) a
                   WHERE a.company_id=companies.id AND companies.phone_primary=''""")
    conn.commit()
    if verbose:
        print(f'[finalize] 统计字段完成 {time.time()-t0:.0f}s', flush=True)

    # 公司与产品表按 id 顺序同步推进，内存 O(1)
    total_est = cur.execute('SELECT COUNT(*) FROM companies').fetchone()[0]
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
        if len(updates) >= 3000:
            cur.executemany('UPDATE companies SET industry=?,industries=?,industry_kw=?,company_type=?,'
                            'company_types=?,top_products=?,hs_codes=?,top_suppliers=?,tags=? '
                            'WHERE id=?', updates)
            conn.commit()
            updates.clear()
            if verbose and done % 50000 == 0:
                print(f'  汇总 {done}/{total_est} {time.time()-t0:.0f}s', flush=True)
    if updates:
        cur.executemany('UPDATE companies SET industry=?,industries=?,industry_kw=?,company_type=?,'
                        'company_types=?,top_products=?,hs_codes=?,top_suppliers=?,tags=? '
                        'WHERE id=?', updates)
    conn.commit()
    set_state(conn, 'status', 'completed')
    set_state(conn, 'message', f'汇总完成：{done} 家公司')
    set_state(conn, 'updated_at', now())
    conn.commit()
    if verbose:
        print(f'[finalize] {done} companies, {time.time()-t0:.0f}s', flush=True)


def main(argv):
    only = None
    reset = False
    finalize_only = False
    limit = None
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
    conn = connect()
    init_db(conn)
    if reset:
        for t in ('companies', 'company_keys', 'contacts', 'company_products', 'company_files',
                  'files', 'job_state'):
            conn.execute(f'DELETE FROM {t}')
        conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('companies','contacts','files')")
        conn.commit()
    src = get_state(conn, 'source_dir', DEFAULT_SRC) or DEFAULT_SRC
    n = register_files(conn, src)
    if finalize_only:
        finalize_fast(conn)
        return
    set_state(conn, 'status', 'running')
    set_state(conn, 'pid', str(os.getpid()))
    set_state(conn, 'message', f'源目录 {src}，共 {n} 个文件')
    set_state(conn, 'updated_at', now())
    conn.commit()
    g = Ingest(conn)
    g.load_keys()
    q = ("SELECT id,path,name FROM files WHERE status IN "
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
    WIN = max(workers * 3, workers)   # 每轮预解析多少个文件
    while todo:
        batch, todo = todo[:WIN], todo[WIN:]
        ex = []
        for t in batch:
            if os.path.exists(t[1]):
                ex.append(t)
            else:
                conn.execute("UPDATE files SET status='error', error='文件不存在' WHERE id=?", (t[0],))
        conn.commit()
        if ex and workers > 1:
            print(f'[并行解析] 本轮 {len(ex)} 个文件', flush=True)
            preparse_batch(ex, workers, verbose=g.verbose)
        for fid, path, fname in ex:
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
