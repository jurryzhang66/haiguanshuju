# -*- coding: utf-8 -*-
"""表格版式识别与逐行字段抽取（xlsx / xls / csv）"""
import os
import re
import csv
import datetime
import zipfile

import qclean

try:  # 性能优化第二阶段：xlsx 快速读取（未安装时自动回退 openpyxl）
    from python_calamine import CalamineWorkbook
except Exception:
    CalamineWorkbook = None

HEADER_FIELDS = {
    'company': ['公司', '公司名称', '采购商', 'company', 'company name', 'buyer', '采购企业',
                '企业名称', '进口商', 'importer', '客户名称'],
    'name_first': ['名字', 'first name', 'firstname', '名'],
    'name_last': ['姓', '姓氏', '姓名', 'last name', 'lastname', 'surname'],
    'contact': ['联系人', 'contact', 'contact person', '联系人姓名', '联系人及职务'],
    'title': ['职位', 'title', 'position', '职务'],
    'email': ['邮箱', 'email', 'e-mail', 'e_mail', '电子邮箱', 'mail', '邮件', 'e mail'],
    'phone': ['电话', '手机', 'phone', 'tel', 'telephone', 'mobile', '联系方式', '联系电话',
              '电话/手机', '手机号'],
    'website': ['网站', '官网', '网址', 'website', 'web', 'company website', '公司网址',
                'web site', 'url', '店铺网址'],
    'address': ['地址', 'address', '详细地址', '公司地址', '联系地址'],
    'country': ['国家', '国家/地区', 'country', '地区', '国家地区', '国家（地区）'],
    'product': ['描述', '产品', '产品描述', 'description', '品名', '货物描述', '商品描述',
                'products', 'product'],
    'supplier': ['供应商', 'supplier', 'shipper', '发货人', '供货商', '出口商'],
    'hs': ['hs编码', '海关编码', 'hs', 'hs code', 'hs_code', '商品编码', '编码', 'hs编码/商品编码'],
    'date': ['交易时间', '日期', 'date', '时间', 'trade date', 'shipment date', '提单日期'],
    'amount': ['总金额', '金额', 'amount', 'value', 'usd', 'price', '总价'],
    'port_out': ['出货港口', '装运港', '起运港', 'port of loading'],
    'port_in': ['卸货港口', '目的港', 'port of discharge'],
    'bill': ['提单编号', '提单号', 'bill of lading', 'bl no', 'b/l'],
    'industry': ['行业', 'industry', 'sector'],
    'keyword': ['关键词', 'keyword', 'keywords'],
    'page_title': ['网页标题', 'page title', 'title of page'],
    'region_supply': ['供应区域'],
    'region_buy': ['采购区域'],
    'score': ['评分', 'score', '测评'],
}
_HLOOKUP = {}
for f, names in HEADER_FIELDS.items():
    for n in names:
        _HLOOKUP[n] = f

_PREFIX_RE = re.compile(r'^(地址|联系人|电话|手机|邮箱|e-?mail|官网|网站|传真|国家)\s*[：:]\s*(.*)$', re.I)
_WMB_RE = re.compile(r'52wmb\.com/(?:l?buyer|company|company/details)[^0-9]{0,20}(\d{5,})', re.I)
_COMPANY_SUFFIX_RE = re.compile(r'(?i)\b(inc|incorporated|llc|l\.l\.c|ltd|limited|co|corp|corporation|'
                                r'gmbh|ag|s\.?a\.?|s\.?l\.?|s\.?r\.?l\.?|b\.?v\.?|n\.?v\.?|plc|pty|'
                                r'pte|sdn|bhd|group|holdings|company|enterprise|industries|'
                                r'trading|imports|exports|sas|ltds|eirl|ltda)\b')
_COUNTRYISH = set(qclean.COUNTRY_LOOKUP.keys()) | set(qclean.COUNTRY_ALIASES.keys())
_NULL_CELLS = {'null', 'none', 'n/a', '0'}
_PREFIX_KEY = {'地址': 'address', '联系人': 'contact', '电话': 'phone', '手机': 'phone',
               '邮箱': 'email', 'E-mail': 'email', 'email': 'email', '官网': 'website',
               '网站': 'website', '传真': 'fax', '国家': 'country'}


def _norm_header(v):
    return re.sub(r'[\s\-_/（）()：:]+', '', str(v or '').strip().lower())


def sniff_encoding(path):
    with open(path, 'rb') as f:
        raw = f.read(8192)
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return 'utf-16'
    best_enc, best = 'utf-8-sig', -1
    for enc in ('utf-8-sig', 'gb18030', 'latin-1'):
        try:
            s = raw.decode(enc, errors='replace')
        except Exception:
            continue
        cjk = len(re.findall(r'[\u4e00-\u9fff]', s))
        bad = s.count('\ufffd')
        score = cjk * 2 - bad * 3
        if score > best:
            best, best_enc = score, enc
    return best_enc


def csv_rows(path, limit=None):
    enc = sniff_encoding(path)
    with open(path, 'r', encoding=enc, errors='replace', newline='') as f:
        for row in csv.reader(f):
            yield row


def xlsx_sheet_rows(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            if ws.max_row in (None, 0) or ws.max_row == 1:
                continue
            yield ws.title, ws.iter_rows(values_only=True)
    finally:
        try:
            wb.close()
        except Exception:
            pass


def _calamine_rows(sheet):
    """calamine 逐行读取；补偿 iter_rows 丢弃的左侧空列"""
    start = getattr(sheet, 'start', None)
    pad = start[1] if start else 0
    it = sheet.iter_rows() if hasattr(sheet, 'iter_rows') else iter(sheet.to_python(skip_empty_area=False))
    for r in it:
        vals = list(r)
        if pad:
            vals = [None] * pad + vals
        yield vals


def _chain_rows(first, second, rest):
    yield first
    yield second
    yield from rest


def _has_error_cells(path):
    """calamine 会把 Excel 错误单元格（#NAME?/#N/A 等）读成空串，
    为保证与原 openpyxl 行为一致，发现错误单元格时整文件回退 openpyxl"""
    try:
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.startswith('xl/worksheets/') and n.endswith('.xml'):
                    with z.open(n) as fh:
                        tail = b''
                        while True:
                            chunk = fh.read(1 << 20)
                            if not chunk:
                                break
                            if b't="e"' in tail + chunk:
                                return True
                            tail = chunk[-8:]
    except Exception:
        return False
    return False


def xlsx_sheet_rows_fast(path):
    """用 python-calamine 读取 xlsx；打开失败或含错误单元格时回退 openpyxl"""
    if _has_error_cells(path):
        yield from xlsx_sheet_rows(path)
        return
    try:
        wb = CalamineWorkbook.from_path(path)
    except Exception:
        yield from xlsx_sheet_rows(path)
        return
    try:
        for name in wb.sheet_names:
            sh = wb.get_sheet_by_name(name)
            rows = _calamine_rows(sh)
            try:
                first = next(rows)
            except StopIteration:
                continue
            try:
                second = next(rows)
            except StopIteration:
                continue
            yield name, _chain_rows(first, second, rows)
    finally:
        close = getattr(wb, 'close', None)
        if close:
            try:
                close()
            except Exception:
                pass


def xls_sheet_rows(path):
    import xlrd
    book = xlrd.open_workbook(path)
    for sh in book.sheets():
        rows = (sh.row_values(r) for r in range(sh.nrows))
        yield sh.name, rows


def _detect_header(rows):
    """返回 (colmap, header_idx) 或 (None, -1)"""
    for idx in range(min(3, len(rows))):
        row = rows[idx]
        colmap = {}
        hdr_text = {}
        for j, c in enumerate(row):
            h = _norm_header(c)
            if not h:
                continue
            f = _HLOOKUP.get(h)
            if not f:
                continue
            if f in colmap:
                # “url” 列是 52wmb 线索页，真正的官网列优先
                if f == 'website' and hdr_text.get(f) == 'url' and h != 'url':
                    colmap[f] = j
                    hdr_text[f] = h
                continue
            colmap[f] = j
            hdr_text[f] = h
        if len(colmap) >= 3:
            return colmap, idx
    return None, -1


def _detect_prefix(row):
    hits = 0
    for c in row:
        if isinstance(c, str) and _PREFIX_RE.match(c.strip()):
            hits += 1
    return hits >= 2


def _guess_layout(sample, ncol):
    """按样本内容推断每列角色（无表头/怪表头时使用）"""
    roles = {}
    stats = []
    for j in range(ncol):
        vals = [str(r[j]) if j < len(r) and r[j] is not None else '' for r in sample]
        vals = [v.strip() for v in vals if v.strip() and v.strip().lower() not in ('null', 'none', 'n/a', '-')]
        n = max(1, len(vals))
        em = sum(1 for v in vals if '@' in v and '.' in v.split('@')[-1]) / n
        ph = sum(1 for v in vals if re.search(r'\d', v) and len(re.sub(r'\D', '', v)) >= 7) / n
        wt = sum(1 for v in vals if 'http' in v.lower() or re.match(r'^www\.', v.lower()) or '.com' in v.lower()) / n
        cn = sum(1 for v in vals if v.lower().replace('+', ' ').strip() in _COUNTRYISH) / n
        co = sum(1 for v in vals if _COMPANY_SUFFIX_RE.search(v) and len(v) < 80) / n
        ad = sum(1 for v in vals if re.search(r'(?i)(street|st\.|ave|rd|road|blvd|suite|box|p\.?o\.?|zip|\d{5})', v)) / n
        avg = sum(len(v) for v in vals) / n if vals else 0
        stats.append(dict(em=em, ph=ph, wt=wt, cn=cn, co=co, ad=ad, avg=avg, n=len(vals)))

    def best(key, thr, exclude=()):
        cand = [(stats[j][key], j) for j in range(ncol) if j not in exclude]
        cand = [x for x in cand if x[0] >= thr]
        if not cand:
            return None
        return max(cand)[1]

    j = best('em', 0.5)
    if j is not None:
        roles['email'] = j
    j = best('wt', 0.35, exclude=tuple(roles.values()))
    if j is not None:
        roles['website'] = j
    j = best('cn', 0.5, exclude=tuple(roles.values()))
    if j is not None:
        roles['country'] = j
    j = best('co', 0.3, exclude=tuple(roles.values()))
    if j is not None:
        roles['company'] = j
    j = best('ad', 0.4, exclude=tuple(roles.values()))
    if j is not None:
        roles['address'] = j
    j = best('ph', 0.4, exclude=tuple(roles.values()))
    if j is not None:
        roles['phone'] = j
    return roles


def _cell(row, idx):
    if idx is None or idx < 0 or idx >= len(row):
        return ''
    v = row[idx]
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.strftime('%Y-%m-%d')
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return v


MANUAL_LAYOUTS = {
    '1.海关数据采集ring blower.xlsx': dict(
        mode='header',
        colmap={'email': 0, 'contact': 1, 'address': 3, 'phone': 5, 'website': 7,
                'bill': 9, 'date': 10, 'company': 11, 'supplier': 13, 'country': 17,
                'keyword': 18},
        header_idx=0,
    ),
}


def _find_wmb(row):
    """优先逐单元格找 52wmb 链接，避免每行拼整行字符串；必要时回退整行搜索"""
    has = False
    for c in row:
        if not isinstance(c, str):
            continue
        if '52wmb.com' in c:
            has = True
            m = _WMB_RE.search(c)
            if m:
                return m.group(1)
    if has:
        m = _WMB_RE.search(' '.join(str(c) for c in row if isinstance(c, str)))
        return m.group(1) if m else ''
    return ''


def extract(row, layout):
    """把一行原始单元格变成标准字段 dict"""
    mode = layout['mode']
    d = {}
    hdr = layout.get('colmap') or {}

    if mode == 'prefix':
        last_country = ''
        for c in row:
            if not isinstance(c, str):
                continue
            s = c.strip()
            m = _PREFIX_RE.match(s)
            if m:
                key = _PREFIX_KEY.get(m.group(1), '')
                if key and not d.get(key):
                    d[key] = m.group(2).strip()
            if not s or s.lower() in _NULL_CELLS:
                continue
            if '52wmb.com' in s:
                d.setdefault('url', s)
            if s.lower().replace('+', ' ').strip() in _COUNTRYISH:
                last_country = s
        d['wmb'] = _find_wmb(row)
        if not d.get('country') and last_country:
            d['country'] = last_country
        return d

    def get(field):
        j = hdr.get(field)
        if j is None:
            return ''
        return qclean.strip_label(_cell(row, j))

    # 网页检索线索类表格：网页标题是页面标题，不是公司名，单独标记，避免污染公司库
    if (layout.get('colmap') or {}).get('page_title') and not get('company'):
        d['lead'] = 1
        d['company'] = ''
    else:
        d['company'] = get('company') or get('page_title')
    d['contact'] = get('contact')
    d['title'] = get('title')
    d['email'] = get('email')
    d['phone'] = get('phone')
    ws = get('website')
    if '52wmb.com' in ws.lower():
        d['url'] = ws
        ws = ''
    d['website'] = ws
    d['address'] = get('address')
    d['country'] = get('country') or get('region_buy')
    d['product'] = get('product')
    d['supplier'] = get('supplier')
    d['hs'] = get('hs')
    d['date'] = get('date')
    d['amount'] = get('amount')
    d['industry_raw'] = get('industry')
    d['keyword'] = get('keyword')
    d['bill'] = get('bill')
    first = qclean.strip_label(_cell(row, hdr.get('name_first')))
    last = qclean.strip_label(_cell(row, hdr.get('name_last')))
    if first or last:
        d['person'] = (first + ' ' + last).strip()
        if not d['contact']:
            d['contact'] = d['person']
    if mode == 'guess':
        roles = layout.get('roles') or {}
        for f in ('company', 'contact', 'email', 'phone', 'website', 'address', 'country'):
            if not d.get(f) and roles.get(f) is not None:
                d[f] = qclean.strip_label(_cell(row, roles[f]))
    if d['company'] and not hdr.get('company'):
        d['company'] = re.split(r'\s*[|｜]\s*', d['company'])[0].strip()
    d['wmb'] = _find_wmb(row)
    if d.get('url') is None:
        d['url'] = ''
    return d


def open_reader(path):
    """返回 (kind, reader_fn)  reader_fn() 生成 (sheet_name, rows_iterator)"""
    ext = os.path.splitext(path)[1].lower()
    if ext == '.csv':
        return 'csv', lambda: iter([('csv', csv_rows(path))])
    if ext == '.xls':
        return 'xls', lambda: xls_sheet_rows(path)
    if (ext in ('.xlsx', '.xlsm') and CalamineWorkbook is not None
            and os.environ.get('HG_READER', '').lower() != 'openpyxl'):
        return 'xlsx-fast', lambda: xlsx_sheet_rows_fast(path)
    return 'xlsx', lambda: xlsx_sheet_rows(path)


def detect_layout(path, max_scan=40):
    fname = os.path.basename(path)
    if fname in MANUAL_LAYOUTS:
        lay = dict(MANUAL_LAYOUTS[fname])
        lay['kind'] = open_reader(path)[0]
        lay['mode_desc'] = '手工映射:' + ','.join(f'{k}=c{v}' for k, v in lay['colmap'].items())
        return lay
    kind, reader = open_reader(path)
    layout = dict(mode='header', colmap=None, header_idx=0, roles=None, kind=kind)
    first_rows = []
    for sheet, rows in reader():
        buf = []
        for r in rows:
            buf.append(list(r))
            if len(buf) >= 12:
                break
        first_rows.append((sheet, buf))
    if not first_rows:
        raise ValueError('空表')
    sheet, buf = first_rows[0]

    # 纯分隔行/空行跳过
    while buf and all((not c) or str(c).strip() == '' for c in buf[0]):
        buf.pop(0)
    if not buf:
        raise ValueError('空表')

    colmap, hidx = _detect_header(buf)
    if colmap:
        layout['mode'] = 'header'
        layout['colmap'] = colmap
        layout['header_idx'] = hidx
        layout['mode_desc'] = '表头:' + ','.join(sorted(colmap))
        return layout
    # 没有表头：看是否是“字段：值”式
    if _detect_prefix(buf[0]):
        layout['mode'] = 'prefix'
        layout['mode_desc'] = '前缀式(地址：/邮箱：)'
        return layout
    ncol = max(len(r) for r in buf)
    biggest = max(buf, key=len)
    layout['mode'] = 'guess'
    layout['roles'] = _guess_layout(buf, ncol)
    layout['mode_desc'] = '内容推断:' + ','.join(f'{k}=c{v}' for k, v in layout['roles'].items())
    return layout
# -*- coding: utf-8 -*-


def _layout_from_sample(path, kind, sample):
    """detect_layout 的判定部分，输入是首表前 12 行（性能优化 第3项：与读取合并）"""
    buf = [list(r) for r in sample]
    layout = dict(mode='header', colmap=None, header_idx=0, roles=None, kind=kind)
    while buf and all((not c) or str(c).strip() == '' for c in buf[0]):
        buf.pop(0)
    if not buf:
        raise ValueError('空表')
    colmap, hidx = _detect_header(buf)
    if colmap:
        layout['mode'] = 'header'
        layout['colmap'] = colmap
        layout['header_idx'] = hidx
        layout['mode_desc'] = '表头:' + ','.join(sorted(colmap))
        return layout
    if _detect_prefix(buf[0]):
        layout['mode'] = 'prefix'
        layout['mode_desc'] = '前缀式(地址：/邮箱：)'
        return layout
    ncol = max(len(r) for r in buf)
    layout['mode'] = 'guess'
    layout['roles'] = _guess_layout(buf, ncol)
    layout['mode_desc'] = '内容推断:' + ','.join(f'{k}=c{v}' for k, v in layout['roles'].items())
    return layout


def _chain(gen):
    for sheet, rows in gen:
        for r in rows:
            yield sheet, list(r)


def detect_and_stream(path, max_scan=12):
    """只加载一次工作簿：取首表前 12 行判定布局，其余行原样交给调用方
    返回 (layout, stream)；stream 逐条 yield (sheet, raw_row)，顺序与原读取完全一致
    """
    fname = os.path.basename(path)
    kind, reader = open_reader(path)
    if fname in MANUAL_LAYOUTS:
        lay = dict(MANUAL_LAYOUTS[fname])
        lay['kind'] = kind
        lay['mode_desc'] = '手工映射:' + ','.join(f'{k}=c{v}' for k, v in lay['colmap'].items())
        return lay, _chain(reader())
    gen = reader()
    try:
        sheet0, rows0 = next(gen)
    except StopIteration:
        raise ValueError('空表')
    it = iter(rows0)
    sample = []
    for _ in range(max_scan):
        try:
            sample.append(list(next(it)))
        except StopIteration:
            break
    lay = _layout_from_sample(path, kind, sample)

    def stream():
        for r in sample:
            yield sheet0, r
        for r in it:
            yield sheet0, list(r)
        for sheet, rows in gen:
            for r in rows:
                yield sheet, list(r)

    return lay, stream()

