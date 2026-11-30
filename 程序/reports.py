"""从 haiguan.sqlite3 生成"宠物 / 宠物商店 / 垃圾袋"重点客户报表（Excel）。

用法：
  python reports.py                 # 输出到 ..\报告\宠物与垃圾袋客户_YYYYMMDD.xlsx
  python reports.py --out xxx.xlsx
"""
import argparse
import os
import sqlite3
import time

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DB = os.path.join(ROOT, 'data', 'haiguan.sqlite3')
OUT_DIR = os.path.join(ROOT, '报告')

HEAD = [
    ('seq', '序号', 6),
    ('grade', '开发优先级', 10),
    ('name', '公司名称', 34),
    ('domain', '域名', 24),
    ('country', '国家', 14),
    ('industry', '行业', 16),
    ('company_type', '公司性质', 12),
    ('tags', '标签', 14),
    ('records', '交易/记录数', 11),
    ('contact_count', '联系人数', 9),
    ('contacts', '联系人（姓名 / 邮箱 / 电话）', 46),
    ('emails', '全部邮箱', 34),
    ('email_primary', '主邮箱', 26),
    ('phones', '全部电话', 22),
    ('website', '网站', 30),
    ('address', '地址', 40),
    ('top_products', '主要产品', 40),
    ('hs_codes', 'HS 编码', 22),
    ('top_suppliers', '主要供应商', 26),
    ('trade_last', '最近交易', 12),
    ('source_files', '来源文件数', 10),
    ('data_source', '数据来源', 12),
]

THIN = Side(style='thin', color='D9DEE4')
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HDR_FILL = PatternFill('solid', fgColor='0E7490')
HDR_FONT = Font(color='FFFFFF', bold=True, size=10.5)
BODY_FONT = Font(size=10)


def grade(r):
    if r['email_primary'] and (r['contact_count'] >= 2 or r['records'] >= 10):
        return 'A 优先'
    if r['email_primary'] or r['contact_count'] >= 2:
        return 'B 可跟'
    return 'C 待补'


def fetch(conn, tag):
    sql = ("SELECT * FROM companies WHERE tags LIKE ? "
           "ORDER BY (email_primary<>'') DESC, contact_count DESC, records DESC, id")
    return [dict(r) for r in conn.execute(sql, (f'%{tag}%',))]


def load_contacts(conn, ids):
    out = {}
    if not ids:
        return out
    step = 900
    for i in range(0, len(ids), step):
        chunk = ids[i:i + step]
        q = ('SELECT company_id,name,title,email,phone FROM contacts WHERE company_id IN (%s) '
             'ORDER BY company_id, (email<>\'\') DESC, id' % ','.join('?' * len(chunk)))
        for r in conn.execute(q, chunk):
            out.setdefault(r[0], []).append(r)
    return out


def build_sheet(wb, title, rows, contacts_map):
    ws = wb.create_sheet(title[:31])
    ws.append([h[1] for h in HEAD])
    for c, (_, _, w) in enumerate(HEAD, 1):
        cell = ws.cell(row=1, column=c)
        cell.fill, cell.font, cell.alignment = HDR_FILL, HDR_FONT, Alignment('center', 'center', wrap_text=True)
        ws.column_dimensions[get_column_letter(c)].width = w
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = 'A2'

    for i, r in enumerate(rows, 1):
        cs = contacts_map.get(r['id'], [])
        cstr = ' | '.join(
            ' '.join(x for x in [c[1] or '', f'<{c[3]}>' if c[3] else '', c[4] or ''] if x)
            for c in cs[:8])
        emails = '; '.join(sorted({c[3] for c in cs if c[3]})) or r['email_primary']
        phones = '; '.join(sorted({c[4] for c in cs if c[4]})) or r['phone_primary']
        vals = [i, grade(r), r['name'], r['domain'], r['country'], r['industry'],
                r['company_type'], (r['tags'] or '').replace(';', ' / '), r['records'], r['contact_count'],
                cstr, emails, r['email_primary'], phones, r['website'], r['address'],
                r['top_products'], r['hs_codes'], r['top_suppliers'], r['trade_last'],
                r['source_files'], r['data_source']]
        ws.append(vals)
        row = ws.max_row
        for c in range(1, len(HEAD) + 1):
            cell = ws.cell(row=row, column=c)
            cell.font = BODY_FONT
            cell.border = BORDER
            cell.alignment = Alignment(vertical='top', wrap_text=c in (3, 10, 11, 16, 17),
                                       horizontal='center' if c in (1, 2, 9, 10, 20, 21) else 'left')
    ws.auto_filter.ref = f'A1:{get_column_letter(len(HEAD))}{max(ws.max_row, 1)}'
    return ws


def notes_sheet(wb, info):
    ws = wb.create_sheet('说明', 0)
    ws.column_dimensions['A'].width = 22
    ws.column_dimensions['B'].width = 92
    ws['A1'] = '海关客户库 · 宠物与垃圾袋重点名单'
    ws['A1'].font = Font(size=15, bold=True, color='0E7490')
    ws.merge_cells('A1:B1')
    r = 2
    for k, v in info:
        ws.cell(row=r, column=1, value=k).font = Font(bold=True, size=10.5)
        c = ws.cell(row=r, column=2, value=v)
        c.font = Font(size=10.5)
        c.alignment = Alignment(wrap_text=True, vertical='top')
        ws.row_dimensions[r].height = 30 if len(str(v)) > 60 else 18
        r += 1
    ws['A' + str(r + 1)] = '筛选口径'
    ws['A' + str(r + 1)].font = Font(bold=True, size=11)
    lines = [
        '宠物客户：行业分类命中"宠物用品 / 宠物食品"，或公司产品/HS/供应商文本命中宠物关键词（pet food, dog, cat, pet supply, 宠物…）。',
        '宠物商店：在宠物客户基础上，公司名或域名命中 pet shop / pet store / pet supply / pet center / petland / petco / petsmart 等零售特征。',
        '垃圾袋：产品文本命中 trash bag / garbage bag / bin liner / refuse sack / polybag / compostable bag / dog poop bag / 垃圾袋 / 连卷袋 等。',
        '去重规则：优先按公司域名（去掉 www、同名不同后缀视为同一），其次按规范化公司名（剥离 inc/llc/ltd/co/gmbh/sa/srl 等法律后缀）；同一公司多联系人全部保留。',
        '优先级：A=有邮箱且（多联系人或 10 条以上交易），可直接开发；B=有邮箱或有多联系人；C=仅有公司名，需补联系方式。',
        '公司性质：按公司名、产品描述、来源文件名判定 制造商 / 连锁店 / 进出口贸易商 / 批发商 / 零售商，优先取制造商→连锁店→进出口商→批发商→零售商；有提单记录但无其它特征默认计为进出口贸易商。',
    ]
    for i, t in enumerate(lines, 1):
        ws.cell(row=r + 1 + i, column=1, value=f'{i}.').font = Font(size=10)
        c = ws.cell(row=r + 1 + i, column=2, value=t)
        c.font = Font(size=10)
        c.alignment = Alignment(wrap_text=True, vertical='top')
        ws.row_dimensions[r + 1 + i].height = 28


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    if not os.path.exists(DB):
        raise SystemExit(f'数据库不存在：{DB}')
    out = args.out or os.path.join(OUT_DIR, f'宠物与垃圾袋客户_{time.strftime("%Y%m%d")}.xlsx')
    os.makedirs(os.path.dirname(out), exist_ok=True)

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    pet = fetch(conn, '宠物')
    store = fetch(conn, '宠物商店')
    trash = fetch(conn, '垃圾袋')
    cmap = load_contacts(conn, [r['id'] for r in pet + trash])
    total = conn.execute('SELECT COUNT(*) FROM companies').fetchone()[0]

    wb = Workbook()
    wb.remove(wb.active)
    notes_sheet(wb, [
        ('生成时间', time.strftime('%Y-%m-%d %H:%M')),
        ('数据库', DB),
        ('公司总数', f'{total:,}'),
        ('宠物相关客户', f'{len(pet):,}（其中宠物商店 {len(store):,}）'),
        ('垃圾袋 / 塑料袋客户', f'{len(trash):,}'),
        ('工作表', '宠物客户 / 宠物商店 / 垃圾袋客户 三张名单，可筛选、可直接打电话发邮件'),
    ])
    build_sheet(wb, '宠物客户', pet, cmap)
    build_sheet(wb, '宠物商店', store, cmap)
    build_sheet(wb, '垃圾袋客户', trash, cmap)
    wb.save(out)
    print(f'已生成：{out}')
    print(f'宠物 {len(pet)} 家（含宠物商店 {len(store)} 家），垃圾袋 {len(trash)} 家')


if __name__ == '__main__':
    main()
