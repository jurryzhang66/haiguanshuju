# -*- coding: utf-8 -*-
"""A/B 跑批：用指定代码目录在独立临时库上跑同样 12 个文件，输出各表摘要哈希
用法：python ab_run.py <code_dir> <db_path> <out_json> [--tag=xxx]
"""
import os, sys, json, time, sqlite3, hashlib

CODE_DIR = os.path.abspath(sys.argv[1])
DB_PATH = os.path.abspath(sys.argv[2])
OUT = os.path.abspath(sys.argv[3])
TAG = ''
WORKERS = 1
for a in sys.argv[4:]:
    if a.startswith('--tag='):
        TAG = a.split('=', 1)[1]
    elif a.startswith('--workers='):
        WORKERS = max(1, int(a.split('=', 1)[1]))

sys.path.insert(0, CODE_DIR)
import ingest  # noqa
assert os.path.abspath(ingest.__file__).startswith(CODE_DIR), ingest.__file__

SRC = r'D:\BaiduNetdiskDownload\中国海关进出口贸易数据（2017-2025年）年\海关数据\海关数据采集'
NAMES = [
    'Silica gel daily articles.xlsx',
    '海关数据7.Determinate Beam of previse numerical control planorgrinder.xlsx',
    'air knife for drying.xlsx',
    '海关数据004.ring blower.xlsx',
    '海关数据开发版 glitter powder.xlsx',
    'Pantalones pull up para adultos.xlsx',
    'precision medical devices compoments.xlsx',
    '海关数据19.T-shirt.xlsx',
    '海关数据15.metal chain tape.xlsx',
    '海关数据1.Automation in Mechanical Working.xlsx',
    '海关数据013.air drying.xlsx',
    'pañales para adultos.xlsx',
]


def digest(cur, sql, cols=None):
    """按固定顺序遍历行做 md5"""
    h = hashlib.md5()
    n = 0
    for row in cur.execute(sql):
        n += 1
        h.update(('\x1f'.join('' if v is None else str(v) for v in row)).encode('utf-8'))
        h.update(b'\x1e')
    return n, h.hexdigest()


def main():
    for ext in ('', '-wal', '-shm'):
        p = DB_PATH + ext
        if os.path.exists(p):
            os.remove(p)
    conn = sqlite3.connect(DB_PATH)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA synchronous=NORMAL')
    ingest.init_db(conn)
    ingest.register_files(conn, SRC)
    ingest.set_state(conn, 'status', 'running')
    g = ingest.Ingest(conn, verbose=False)
    g.load_keys()

    job_rows = []
    for name in NAMES:
        row = conn.execute("SELECT id,path FROM files WHERE name=?", (name,)).fetchone()
        if row:
            job_rows.append((row[0], row[1], name, os.path.getsize(row[1])))
    if WORKERS > 1 and job_rows:
        if hasattr(ingest, 'Preparser'):
            prep = ingest.Preparser(WORKERS)
            prep.submit_all(job_rows)
            for fid, _path, name, _size in job_rows:
                n, err = prep.get(fid)
                print(f'  [解析] {name[:40]}: {n} 行{("  ERR " + err) if err else ""}',
                      flush=True)
            prep.close()
        else:
            ingest.preparse_batch([(fid, path, name) for fid, path, name, _size in job_rows],
                                  WORKERS, verbose=True)

    per_file = []
    t_all0 = time.time()
    for name in NAMES:
        row = conn.execute("SELECT id,path FROM files WHERE name=?", (name,)).fetchone()
        fid, path = row
        fkw = ingest.file_keyword(name)
        t0 = time.time()
        g.run_file(fid, path, name, fkw)
        dt = time.time() - t0
        rd = conn.execute('SELECT rows_done,rows_used FROM files WHERE id=?', (fid,)).fetchone()
        per_file.append(dict(name=name, rows=rd[0], used=rd[1], sec=round(dt, 1),
                             rps=round(rd[0] / dt, 0) if dt else 0))
        print(f'  {name[:40]:<42}{rd[0]:>8} 行 {dt:6.1f}s {rd[0]/dt:8.0f} 行/秒', flush=True)
    t_ingest = time.time() - t_all0
    rows = conn.execute('SELECT SUM(rows_done) FROM files').fetchone()[0]
    print(f'入库阶段 {rows} 行 {t_ingest:.1f}s → {rows/t_ingest:.0f} 行/秒', flush=True)

    t0 = time.time()
    ingest.finalize_fast(conn)
    t_fin = time.time() - t0
    nco = conn.execute('SELECT COUNT(*) FROM companies').fetchone()[0]
    print(f'finalize {t_fin:.1f}s  {nco} 家公司 → {nco/t_fin:.0f} 家/秒', flush=True)

    cur = conn.cursor()
    res = {}
    res['companies'] = digest(cur, "SELECT id,name,name_norm,domain,country,country_raw,address,"
        "website,email_primary,phone_primary,industry,industries,industry_kw,contact_count,"
        "email_count,records,trade_first,trade_last,amount_sum,top_products,hs_codes,"
        "top_suppliers,source_files,files_sample,tags,company_type,company_types,name_source "
        "FROM companies ORDER BY id")
    res['contacts'] = digest(cur, "SELECT company_id,name,title,email,phone,source_file "
        "FROM contacts ORDER BY company_id,name,email,phone,source_file")
    res['company_keys'] = digest(cur, "SELECT key_type,key,company_id FROM company_keys "
        "ORDER BY key_type,key,company_id")
    res['company_products'] = digest(cur, "SELECT company_id,kind,txt,cnt FROM company_products "
        "ORDER BY company_id,kind,txt,cnt")
    res['company_files'] = digest(cur, "SELECT company_id,file_name,file_kw,cnt FROM company_files "
        "ORDER BY company_id,file_name,file_kw,cnt")
    res['companies_records_sum'] = conn.execute('SELECT SUM(records) FROM companies').fetchone()[0]
    res['industry_dist'] = [list(x) for x in cur.execute(
        "SELECT industry,COUNT(*) FROM companies GROUP BY industry ORDER BY industry")]
    res['type_dist'] = [list(x) for x in cur.execute(
        "SELECT company_type,COUNT(*) FROM companies GROUP BY company_type ORDER BY company_type")]
    res['counts'] = {t: conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
                     for t in ('companies', 'contacts', 'company_keys', 'company_products',
                               'company_files', 'files')}
    res['timing'] = dict(ingest_sec=round(t_ingest, 1), rows=rows,
                         rps=round(rows / t_ingest, 0),
                         finalize_sec=round(t_fin, 1), companies=nco,
                         finalize_cps=round(nco / t_fin, 0),
                         per_file=per_file, tag=TAG, code_dir=CODE_DIR)
    res['rss_note'] = 'windows: rss not sampled'
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)
    print(f'摘要写入 {OUT}')
    conn.close()


if __name__ == '__main__':
    main()
