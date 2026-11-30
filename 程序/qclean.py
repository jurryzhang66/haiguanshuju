# -*- coding: utf-8 -*-
"""字段清洗与标准化工具（公司名/域名/邮箱/电话/联系人/国家/产品）"""
import re
import unicodedata
from functools import lru_cache

NULLS = {'', 'null', 'none', 'n/a', 'na', 'nan', '-', '--', '0', 'nil', 'undefined', '无', '未知',
         '不限', 'unknown', 'not available', 'not applicable'}

_WS = re.compile(r'\s+')
_PUNCT = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_URL_RE = re.compile(r"(?:https?://)?(?:www\.)?([a-z0-9\-]+(?:\.[a-z0-9\-]+)+)", re.I)
_PHONE_RE = re.compile(r"\+?\d[\d \-().]{5,}\d")

# ---- 平台域名（不能当作公司身份） ----
PLATFORM_DOMAINS = {
    '52wmb.com', 'google.com', 'linkedin.com', 'facebook.com', 'youtube.com', 'twitter.com',
    'alibaba.com', 'aliexpress.com', 'made-in-china.com', 'globalsources.com', 'indiamart.com',
    'amazon.com', 'ebay.com', 'wikipedia.org', 'instagram.com', 'tiktok.com', 'pinterest.com',
    'zldatas.com', 'tradekey.com', 'ec21.com', 'dhgate.com', '1688.com', 'taobao.com',
    'hotmail.com', 'gmail.com', 'outlook.com', 'yahoo.com', 'qq.com', '163.com', '126.com',
    'sina.com', 'sohu.com', 'baidu.com', 'wechat.com', 'whatsapp.com', 'telegram.org',
}

GENERIC_MAIL = {
    'gmail', 'googlemail', 'yahoo', 'ymail', 'rocketmail', 'hotmail', 'outlook', 'live', 'msn',
    'aol', 'icloud', 'me', 'mac', 'protonmail', 'proton', 'gmx', 'web', 't-online', 'mail',
    'yandex', 'rambler', 'list', 'inbox', 'zoho', 'naver', 'hanmail', 'daum', 'qq', 'foxmail',
    '163', '126', 'sina', 'sohu', '139', '189', '21cn', 'aliyun', 'comcast', 'verizon', 'att',
    'sbcglobal', 'bellsouth', 'cox', 'charter', 'shaw', 'rogers', 'telus', 'bigpond', 'optus',
    'orange', 'free', 'sfr', 'wanadoo', 'laposte', 'libero', 'virgilio', 'tiscali', 'alice',
    'arcor', 'uol', 'terra', 'bol', 'rediffmail', 'hushmail', 'fastmail', 'mailbox', 'example',
    'test', 'email', 'info', 'sale', 'sales',
}

LEGAL_SUFFIX = [
    's a de c v', 's de r l de c v', 'de c v', 's a de c v', 'sapi de c v', 's a b de c v',
    'gmbh co kg', 'gmbh', 'mbh', 'ag', 'kg', 'ohg', 'ug', 'se', 's a', 'sa', 'sas', 'sarl',
    'srl', 's r l', 'spa', 's p a', 'bv', 'b v', 'nv', 'n v', 'plc', 'pty ltd', 'pty',
    'pvt ltd', 'pvt', 'pte ltd', 'pte', 'sdn bhd', 'bhd', 'kft', 'aps', 'oy', 'oyj', 'ab',
    'as', 'asa', 'sp z o o', 'z o o', 'lda', 'limitada', 'ltda', 'eirl', 'sas',
    'incorporated', 'inc', 'llc', 'l l c', 'ltd', 'limited', 'co ltd', 'co', 'company',
    'corp', 'corporation', 'corporations', 'group', 'holdings', 'holding', 'enterprise',
    'enterprises', 'enterprize', 'industries', 'industry', 'international', 'intl', 'trading',
    'imports', 'exports', 'import', 'export', 'distribution', 'distributors', 'wholesale',
    'the',
]
_SUFFIX_RE = re.compile(r'\b(' + '|'.join(re.escape(s) for s in sorted(LEGAL_SUFFIX, key=len, reverse=True)) + r')\b')


def text(v):
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, str):
        s = v
        # 性能优化第二阶段：纯 ASCII 且无需空白/引号处理的单元格跳过 NFKC 与正则
        if s and s.isascii() and s.isprintable() and '  ' not in s \
                and not s[0].isspace() and not s[-1].isspace() \
                and s[0] not in '"\'' and s[-1] not in '"\'':
            if len(s) > 15:  # NULLS 中最长项也不是 16 字符，长文本无需 lower 查表
                return s
            return '' if s.lower() in NULLS else s
    s = str(v)
    s = s.replace('\u00a0', ' ').replace('\u3000', ' ')
    s = unicodedata.normalize('NFKC', s)
    s = _WS.sub(' ', s).strip().strip('"\'')
    if s.lower() in NULLS:
        return ''
    return s


def lower(s):
    if s.isascii():
        return s.lower()
    return unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode('ascii').lower()


@lru_cache(maxsize=100_000)
def name_key(name):
    """公司名去重键：去法律后缀、去标点、压缩空格"""
    s = lower(name)
    s = s.replace('&', ' and ')
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff ]+", ' ', s)
    s = _WS.sub(' ', s).strip()
    for _ in range(4):
        t = _SUFFIX_RE.sub(' ', s)
        t = _WS.sub(' ', t).strip()
        if t == s or len(t) < 3:
            break
        s = t
    return s[:120]


# 只用这些词构成的"公司名"没有区分度，不能拿来做去重键（否则 thousands 家公司被并成一家）
NAME_STOPWORDS = {
    'trade', 'trading', 'import', 'imports', 'export', 'exports', 'importer', 'exporter',
    'company', 'co', 'ltd', 'limited', 'group', 'international', 'intl', 'global', 'worldwide',
    'industries', 'industry', 'industrial', 'enterprise', 'enterprises', 'solutions',
    'services', 'service', 'supply', 'supplies', 'supplier', 'general', 'united', 'holding',
    'holdings', 'products', 'product', 'manufacturing', 'factory', 'store', 'shop', 'outlet',
    'unknown', 'none', 'na', 'test', 'customer', 'buyer', 'vendor', 'client', 'all', 'new',
    'company ltd', 'good', 'best', 'top', 'china', 'inc', 'llc', 'corp', 'corporation',
}


def name_key_ok(nm):
    """公司名规范化键是否足够有辨识度"""
    if not nm or len(nm) < 5:
        return False
    toks = nm.split()
    if len(toks) < 2:
        return False
    return not all(t in NAME_STOPWORDS for t in toks)


@lru_cache(maxsize=100_000)
def clean_company(name):
    s = text(name)
    if not s:
        return ''
    s = re.sub(r'^(company|公司名称|公司|采购商|buyer)\s*[：:]\s*', '', s, flags=re.I)
    s = s.strip(' .,;:-*')
    if len(s) < 2:
        return ''
    return s[:200]


_LABEL_RE = re.compile(
    r'^\s*(联系人|联系|contact(?:\s*person)?|attn|attention|邮箱|电子邮箱|e-?mail|email|电话|手机|'
    r'联系电话|tel|telephone|phone|mobile|传真|fax|官网|网站|网址|website|web\s?site|url|'
    r'地址|公司地址|address|国家|country|公司|公司名称|company|采购商|buyer)\s*[：:]\s*',
    re.I)


def strip_label(s):
    """去掉单元格里自带的“字段：”前缀"""
    t = text(s)
    if not t:
        return ''
    if not ('：' in t[:14] or ':' in t[:14]):
        return t
    for _ in range(2):
        t2 = _LABEL_RE.sub('', t).strip()
        if t2 == t:
            break
        t = t2
    return t


@lru_cache(maxsize=100_000)
def domain_of(url):
    """从网址/邮箱域名取注册域名，过滤平台站"""
    if not url:
        return ''
    s = text(url).lower()
    if 'http' in s or 'www.' in s:
        m = re.search(r'(?:https?://)?(?:www\.)?([a-z0-9\-]+(?:\.[a-z0-9\-]+)+)', s)
        if m:
            s = m.group(1)
    s = re.sub(r'^[a-z]+://', '', s)
    s = s.split('/')[0].split('?')[0].split('#')[0].split('@')[-1]
    s = s.split(':')[0]
    if s.startswith('www.'):
        s = s[4:]
    if not re.match(r'^[a-z0-9\-]+(\.[a-z0-9\-]+)+$', s):
        return ''
    if s.endswith('.cn') and s.count('.') > 2:
        pass
    # 取主域（保留二级，如 co.uk / com.br 视为一体）
    parts = s.split('.')
    if len(parts) > 3:
        tld2 = '.'.join(parts[-2:])
        if tld2 in ('co.uk', 'com.br', 'com.au', 'co.nz', 'co.za', 'com.mx', 'com.ar', 'com.tr',
                    'com.sg', 'com.my', 'co.id', 'com.ph', 'co.th', 'com.vn', 'com.pk', 'com.eg',
                    'com.sa', 'com.ua', 'com.pl', 'com.ru', 'co.jp', 'co.kr', 'com.tw', 'com.hk'):
            s = '.'.join(parts[-4:]) if len(parts) >= 4 else s
        else:
            s = '.'.join(parts[-3:])
    if s in PLATFORM_DOMAINS:
        return ''
    if any(s == p or s.endswith('.' + p) for p in PLATFORM_DOMAINS):
        return ''
    # 纯数字/IP 排除
    if re.match(r'^\d+\.\d+', s):
        return ''
    if len(s) < 5:
        return ''
    label = s.split('.')[0]
    if len(label) <= 2:
        return ''
    if re.search(r'\.(jpg|jpeg|png|gif|pdf|doc|docx|xls|xlsx|zip)$', s):
        return ''
    return s


def email_ok(email):
    e = text(email).lower().strip('.,;')
    if not _EMAIL_RE.fullmatch(e):
        return ''
    dom = e.split('@')[-1]
    label = dom.split('.')[0]
    if label in GENERIC_MAIL or dom in PLATFORM_DOMAINS:
        # 通用邮箱仍保留邮箱，但不能当域名
        return e
    if any(x in e for x in ('example.com', 'test.com', 'sentry.io', 'domain.com', 'yourdomain')):
        return ''
    return e


def email_domain(email):
    e = text(email).lower()
    if '@' not in e:
        return ''
    return domain_of(e.split('@')[-1])


def is_generic_mail_domain(dom):
    if not dom:
        return True
    return dom.split('.')[0] in GENERIC_MAIL


def split_multi(s):
    s = text(s)
    if not s:
        return []
    s = re.sub(r'(?i)(^|\s)(tel|telephone|phone|fax|mobile|mob|e-?mail|email|contact|attn|联系人|电话|手机|邮箱|传真|地址)\s*[：:.]', ' ; ', s)
    parts = re.split(r'[;；,，、|/]|(?:\s+and\s+)', s)
    out = []
    for p in parts:
        p = text(p)
        if p and p.lower() not in NULLS:
            out.append(p)
    return out


TITLE_WORDS = [
    'president', 'vice president', 'executive vice president', 'ceo', 'cfo', 'coo', 'cto',
    'owner', 'co owner', 'founder', 'co founder', 'partner', 'managing partner',
    'chairman', 'chairwoman', 'managing director', 'director', 'general manager',
    'operation manager', 'operations manager', 'office manager', 'export manager',
    'import manager', 'project manager', 'product manager', 'regional manager',
    'branch manager', 'plant manager', 'it manager', 'finance manager', 'logistics manager',
    'marketing manager', 'sales manager', 'purchasing manager', 'purchase manager',
    'sourcing manager', 'manager', 'assistant manager', 'department manager',
    'purchaser', 'buyer', 'procurement', 'purchasing', 'sourcing', 'buyer manager',
    'sales', 'sales director', 'sales executive', 'account manager', 'account executive',
    'marketing', 'assistant', 'secretary', 'receptionist', 'accountant', 'controller',
    'engineer', 'supervisor', 'coordinator', 'representative', 'rep', 'boss', 'chief',
    'head', 'leader', 'operator', 'consultant', 'specialist', 'executive', 'administrator',
    'admin', 'foreman', 'presidente', 'vicepresidente', 'gerente', 'director general',
    'jefe', 'encargado', 'proprietario', 'titolare', 'responsable',
    '老板', '经理', '总经理', '董事长', '总裁', '采购', '采购经理', '主管', '总监', '负责人',
    '销售', '业务', '业务员', '法人', '董事',
]
_TITLE_RE = re.compile(r'^(' + '|'.join(re.escape(t) for t in sorted(TITLE_WORDS, key=len, reverse=True)) + r')\s*(?:of\s+\w+\s*)?[：:]?\s*(.*)$', re.I)


def parse_contacts(raw):
    """联系人字段 -> [(name, title)]"""
    s = text(raw)
    if not s:
        return []
    s = re.sub(r'(?i)^(联系人|contact|attn|attention|contacter)\s*[：:]\s*', '', s)
    out = []
    for seg in re.split(r'[;；,，、|/]', s):
        seg = text(seg).strip(' .-')
        if not seg or seg.lower() in NULLS:
            continue
        title, name = '', seg
        m = _TITLE_RE.match(seg)
        if m and m.group(2).strip():
            title = m.group(1).strip()
            name = (m.group(2) or '').strip(' .:')
        elif re.search(r'[:：]', seg):
            left, right = re.split(r'[:：]', seg, 1)
            left, right = left.strip(), right.strip(' .:')
            if left and right and len(left) <= 30 and re.match(r"[A-Za-z\u4e00-\u9fff]", right) \
                    and not re.search(r'@|http', left, re.I):
                title, name = left, right
        else:
            # "张三 manager" 形式
            m2 = re.search(r'(' + '|'.join(re.escape(t) for t in TITLE_WORDS) + r')$', seg, re.I)
            if m2:
                title = m2.group(1)
                name = seg[:m2.start()].strip(' .:')
        name = text(name).strip(' .:-')
        if not name or name.lower() in NULLS:
            continue
        if re.search(r'@|http|www\.', name, re.I):
            continue
        if re.match(r'^[0-9\W]+$', name):
            continue
        if len(name) > 60:
            name = name[:60]
        if re.search(r'(ltd|llc|inc|gmbh|corp|co\.|company)$', name, re.I) and len(name.split()) >= 2:
            # 明显是公司名而非人名，保留但不作为联系人姓名? 仍然写入
            pass
        out.append((name, title[:60]))
    return out


def find_emails(raw):
    s = text(raw).replace('，', ',').replace('；', ';')
    cands = _EMAIL_RE.findall(s)
    out = []
    seen = set()
    for e in cands:
        e = e.lower().strip('.,;')
        e = e.replace('@www.', '@')
        if e in seen:
            continue
        seen.add(e)
        local, dom = e.split('@', 1) if '@' in e else (e, '')
        if dom.endswith(('.alt', '.invalid', '.example', '.test')):
            continue
        if local in ('input', 'submit', 'your', 'yourname', 'name', 'test', 'example', 'user'):
            continue
        if 'example.com' in e or 'domain.com' in e:
            continue
        out.append(e)
    return out


def find_phones(raw):
    s = text(raw)
    if not s:
        return []
    s = re.sub(r'(?i)(tel|telephone|phone|fax|mobile|mob|电话|手机|传真)\s*[：:.]?\s*', ' ', s)
    out, seen = [], set()
    for m in _PHONE_RE.finditer(s):
        p = m.group(0).strip()
        digits = re.sub(r'\D', '', p)
        if len(digits) < 7 or len(digits) > 18:
            continue
        if p in seen:
            continue
        seen.add(p)
        out.append(p)
    if not out:
        d = re.sub(r'\D', '', s)
        if 7 <= len(d) <= 18:
            out.append(s.strip()[:40])
    return out


# ---------------- 国家 ----------------
COUNTRY_ALIASES = {
    '美国': ['united states', 'united states of america', 'usa', 'u.s.a', 'u.s.', 'us', 'america', 'united+states', 'united state'],
    '加拿大': ['canada', 'canadian'],
    '墨西哥': ['mexico', 'méxico', 'mexican'],
    '巴西': ['brazil', 'brasil', 'brazilian'],
    '阿根廷': ['argentina'],
    '智利': ['chile'],
    '秘鲁': ['peru', 'perú'],
    '哥伦比亚': ['colombia'],
    '委内瑞拉': ['venezuela'],
    '厄瓜多尔': ['ecuador'],
    '乌拉圭': ['uruguay'],
    '巴拉圭': ['paraguay'],
    '玻利维亚': ['bolivia'],
    '危地马拉': ['guatemala'],
    '洪都拉斯': ['honduras'],
    '萨尔瓦多': ['salvador', 'el salvador'],
    '尼加拉瓜': ['nicaragua'],
    '哥斯达黎加': ['costa rica'],
    '巴拿马': ['panama', 'panamá'],
    '多米尼加': ['dominican republic'],
    '古巴': ['cuba'],
    '牙买加': ['jamaica'],
    '海地': ['haiti'],
    '特立尼达和多巴哥': ['trinidad'],
    '巴哈马': ['bahamas'],
    '巴巴多斯': ['barbados'],
    '波多黎各': ['puerto rico'],
    '英国': ['united kingdom', 'uk', 'u.k.', 'great britain', 'england', 'scotland', 'wales', 'britain'],
    '爱尔兰': ['ireland'],
    '德国': ['germany', 'deutschland', 'german'],
    '法国': ['france', 'francia', 'french'],
    '意大利': ['italy', 'italia', 'italian'],
    '西班牙': ['spain', 'españa', 'espana', 'spanish'],
    '葡萄牙': ['portugal', 'português', 'portuguese'],
    '荷兰': ['netherlands', 'holland', 'the netherlands', 'dutch'],
    '比利时': ['belgium', 'belgique'],
    '卢森堡': ['luxembourg'],
    '瑞士': ['switzerland', 'swiss', 'suisse'],
    '奥地利': ['austria', 'österreich'],
    '瑞典': ['sweden'],
    '挪威': ['norway'],
    '丹麦': ['denmark'],
    '芬兰': ['finland'],
    '冰岛': ['iceland'],
    '波兰': ['poland', 'polska'],
    '捷克': ['czech', 'czech republic', 'czechia'],
    '斯洛伐克': ['slovakia'],
    '匈牙利': ['hungary'],
    '罗马尼亚': ['romania'],
    '保加利亚': ['bulgaria'],
    '希腊': ['greece', 'hellas'],
    '克罗地亚': ['croatia'],
    '斯洛文尼亚': ['slovenia'],
    '塞尔维亚': ['serbia'],
    '波黑': ['bosnia'],
    '黑山': ['montenegro'],
    '阿尔巴尼亚': ['albania'],
    '北马其顿': ['macedonia'],
    '乌克兰': ['ukraine'],
    '俄罗斯': ['russia', 'russian federation', 'россия'],
    '白俄罗斯': ['belarus'],
    '立陶宛': ['lithuania'],
    '拉脱维亚': ['latvia'],
    '爱沙尼亚': ['estonia'],
    '摩尔多瓦': ['moldova'],
    '土耳其': ['turkey', 'türkiye', 'turkiye'],
    '以色列': ['israel'],
    '沙特阿拉伯': ['saudi arabia', 'saudi', 'ksa'],
    '阿联酋': ['united arab emirates', 'uae', 'dubai', 'abu dhabi', 'sharjah'],
    '卡塔尔': ['qatar'],
    '科威特': ['kuwait'],
    '阿曼': ['oman'],
    '巴林': ['bahrain'],
    '约旦': ['jordan'],
    '黎巴嫩': ['lebanon'],
    '叙利亚': ['syria'],
    '伊朗': ['iran'],
    '伊拉克': ['iraq'],
    '也门': ['yemen'],
    '巴基斯坦': ['pakistan'],
    '印度': ['india', 'bharat'],
    '孟加拉国': ['bangladesh'],
    '斯里兰卡': ['sri lanka'],
    '尼泊尔': ['nepal'],
    '马尔代夫': ['maldives'],
    '阿富汗': ['afghanistan'],
    '哈萨克斯坦': ['kazakhstan'],
    '乌兹别克斯坦': ['uzbekistan'],
    '吉尔吉斯斯坦': ['kyrgyzstan'],
    '塔吉克斯坦': ['tajikistan'],
    '土库曼斯坦': ['turkmenistan'],
    '阿塞拜疆': ['azerbaijan'],
    '格鲁吉亚': ['georgia'],
    '亚美尼亚': ['armenia'],
    '蒙古': ['mongolia'],
    '中国': ['china', '中国', 'mainland china', "china's"],
    '香港': ['hong kong', 'hongkong', '香港'],
    '台湾': ['taiwan', '台湾', 'taipei'],
    '澳门': ['macau', 'macao', '澳门'],
    '日本': ['japan', '日本'],
    '韩国': ['south korea', 'korea', 'republic of korea', 'korea, south', '韩国'],
    '朝鲜': ['north korea', 'dprk'],
    '越南': ['vietnam', 'viet nam'],
    '泰国': ['thailand'],
    '柬埔寨': ['cambodia'],
    '老挝': ['laos'],
    '缅甸': ['myanmar', 'burma'],
    '马来西亚': ['malaysia'],
    '新加坡': ['singapore'],
    '印度尼西亚': ['indonesia'],
    '菲律宾': ['philippines'],
    '文莱': ['brunei'],
    '澳大利亚': ['australia', 'aussie'],
    '新西兰': ['new zealand'],
    '斐济': ['fiji'],
    '南非': ['south africa'],
    '埃及': ['egypt'],
    '尼日利亚': ['nigeria'],
    '肯尼亚': ['kenya'],
    '坦桑尼亚': ['tanzania'],
    '摩洛哥': ['morocco'],
    '阿尔及利亚': ['algeria'],
    '突尼斯': ['tunisia'],
    '利比亚': ['libya'],
    '苏丹': ['sudan'],
    '埃塞俄比亚': ['ethiopia'],
    '加纳': ['ghana'],
    '科特迪瓦': ['ivory coast', "côte d'ivoire", 'cote d ivoire'],
    '塞内加尔': ['senegal'],
    '喀麦隆': ['cameroon'],
    '乌干达': ['uganda'],
    '赞比亚': ['zambia'],
    '津巴布韦': ['zimbabwe'],
    '莫桑比克': ['mozambique'],
    '安哥拉': ['angola'],
    '刚果': ['congo'],
    '卢旺达': ['rwwanda', 'rwanda'],
    '毛里求斯': ['mauritius'],
    '马达加斯加': ['madagascar'],
    '塞尔维亚和黑山': ['serbia and montenegro'],
}

COUNTRY_LOOKUP = {}
for cn, alist in COUNTRY_ALIASES.items():
    for a in alist:
        COUNTRY_LOOKUP[a] = cn

# 性能优化第二阶段：预排序一次，避免 country_norm 每次未命中都排序约 300 条别名
_COUNTRY_SORTED = sorted(COUNTRY_LOOKUP.items(), key=lambda x: -len(x[0]))

US_STATES = {
    'al', 'ak', 'az', 'ar', 'ca', 'co', 'ct', 'de', 'fl', 'ga', 'hi', 'id', 'il', 'in', 'ia',
    'ks', 'ky', 'la', 'me', 'md', 'ma', 'mi', 'mn', 'ms', 'mo', 'mt', 'ne', 'nv', 'nh', 'nj',
    'nm', 'ny', 'nc', 'nd', 'oh', 'ok', 'or', 'pa', 'ri', 'sc', 'sd', 'tn', 'tx', 'ut', 'vt',
    'va', 'wa', 'wv', 'wi', 'wy', 'dc', 'pr', 'gu',
}
US_CITIES = {
    'new york', 'los angeles', 'chicago', 'houston', 'philadelphia', 'phoenix', 'san diego',
    'san jose', 'austin', 'jacksonville', 'columbus', 'boston', 'seattle', 'miami', 'atlanta',
    'dallas', 'denver', 'detroit', 'toronto'  # toronto是加拿大，放这里会误判，单独处理
} - {'toronto'}


@lru_cache(maxsize=20_000)
def country_norm(raw):
    s = text(raw).lower().strip('.')
    s = s.replace('+', ' ').strip()
    if not s:
        return ''
    if s in COUNTRY_LOOKUP:
        return COUNTRY_LOOKUP[s]
    # 去掉括号内容
    s2 = re.sub(r'\(.*?\)', '', s).strip()
    if s2 in COUNTRY_LOOKUP:
        return COUNTRY_LOOKUP[s2]
    # 部分匹配：如 "united states (usa)"
    for a, cn in _COUNTRY_SORTED:
        if len(a) >= 4 and re.search(r'\b' + re.escape(a) + r'\b', s):
            return cn
    return text(raw)[:40]


_US_STATE_ZIP_RE = re.compile(
    r'[,\s](al|ak|az|ar|ca|co|ct|de|fl|ga|hi|id|il|in|ia|ks|ky|la|me|md|ma|mi|mn|ms|mo|mt|ne|nv|nh|nj|nm|ny|nc|nd|oh|ok|or|pa|ri|sc|sd|tn|tx|ut|vt|va|wa|wv|wi|wy|dc)[\s.,\-]+\d{5}\b')
_CA_POSTAL_RE = re.compile(
    r'\b(bc|on|qc|ab|mb|sk|ns|nb|nl|pe|yt|nt|nu)\s+[a-z]\d[a-z][\s\-]?\d[a-z]\d\b')
_AU_POSTAL_RE = re.compile(r'\b(nsw|vic|qld|wa|sa|tas|act)\s+\d{4}\b')


def country_from_address(addr):
    a = text(addr).lower()
    if not a:
        return ''
    # 美国：州缩写 + 5位邮编
    if _US_STATE_ZIP_RE.search(a):
        return '美国'
    # 加拿大：省缩写 + 邮编 A1A 1A1
    if _CA_POSTAL_RE.search(a):
        return '加拿大'
    # 澳大利亚：州缩写 + 4位邮编
    if _AU_POSTAL_RE.search(a):
        return '澳大利亚'
    # 逐段判断：最后 3 段中是否有纯国家名
    segs = [s.strip(' .;') for s in re.split(r'[,;，；]', a) if s.strip()]
    for seg in reversed(segs[-3:]):
        clean = re.sub(r'\d[\d\s\-]*$', '', seg).strip(' .-')
        clean = re.sub(r'\b(p\.?o\.? box|zip|postal code)\b.*$', '', clean).strip()
        if clean in COUNTRY_LOOKUP:
            return COUNTRY_LOOKUP[clean]
        words = clean.split()
        if words:
            tail2 = ' '.join(words[-2:])
            if tail2 in COUNTRY_LOOKUP:
                return COUNTRY_LOOKUP[tail2]
            if words[-1] in COUNTRY_LOOKUP and len(words[-1]) >= 4:
                return COUNTRY_LOOKUP[words[-1]]
    return ''


def guess_city(addr):
    a = text(addr)
    m = re.search(r',\s*([A-Za-z][A-Za-z .\-]{1,30})\s*,\s*[A-Z]{2}\b', a)
    if m:
        return text(m.group(1))[:40]
    return ''


_TAG_RE = re.compile(r'<[^>]+>')


@lru_cache(maxsize=100_000)
def clean_product(s):
    s = _TAG_RE.sub(' ', text(s))
    s = re.sub(r'(?i)\b(as per invoice|freight prepaid|f\.o\.b|cfr|cif)\b', ' ', s)
    s = _WS.sub(' ', s).strip()
    if s.lower() in NULLS:
        return ''
    return s[:200]
