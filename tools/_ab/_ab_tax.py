# -*- coding: utf-8 -*-
"""行业/公司性质 全量 A/B：把生产库里 finalize 的输入口径抽成 JSONL，再用新旧两版权杖逐家比对
用法：
  python _ab_tax.py extract <out.jsonl>       # 只读取生产库，抽 83.6 万家的输入
  python _ab_tax.py compare <in.jsonl> <out.json>
"""
import os
import sys
import json
import time
import sqlite3
import importlib.util
import multiprocessing as mp

PROD = r'D:\waimao\海关数据整理\data\haiguan.sqlite3'
OLD = r'D:\waimao\海关数据整理\tools\_ab\step0\taxonomy.py'
NEW = r'D:\waimao\海关数据整理\程序\taxonomy.py'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def extract(out):
    conn = sqlite3.connect('file:%s?mode=ro' % PROD.replace('\\', '/'), uri=True)
    cur = conn.cursor()
    pit = conn.cursor()
    pit.execute('SELECT company_id,kind,txt,cnt FROM company_products ORDER BY company_id')
    prow = pit.fetchone()
    fit = conn.cursor()
    fit.execute('SELECT company_id,file_kw,cnt FROM company_files ORDER BY company_id')
    frow = fit.fetchone()
    n = 0
    t0 = time.time()
    with open(out, 'w', encoding='utf-8') as fh:
        for cid, name, dom, fkw0, records in cur.execute(
                'SELECT id,name,domain,industry_kw,records FROM companies ORDER BY id'):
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
            while prow is not None and prow[0] < cid:
                prow = pit.fetchone()
            while prow is not None and prow[0] == cid:
                k, txt = prow[1], prow[2]
                if k == 'p':
                    if len(p_top) < 6:
                        p_top.append(txt)
                    if p_all_len < 800:
                        p_all.append(txt)
                        p_all_len += len(txt) + 3
                elif k == 'h':
                    if len(h_top) < 5:
                        h_top.append(txt)
                elif k == 's':
                    if len(s_top) < 4:
                        s_top.append(txt)
                prow = pit.fetchone()
            ctxt = ' ; '.join(p_all)
            fh.write(json.dumps([cid, name or '', ctxt, ' '.join(h_top),
                                 ' '.join(s_top), fkw, 1 if records else 0],
                                ensure_ascii=False) + '\n')
            n += 1
            if n % 100000 == 0:
                print(f'  抽取 {n} {time.time()-t0:.0f}s', flush=True)
    print(f'抽取完成 {n} 家 {time.time()-t0:.0f}s → {out}', flush=True)
    conn.close()


def one(line):
    row = json.loads(line)
    cid, name, ctxt, ht, st, fkw, hasrec = row
    out = []
    for mod in (one.old, one.new):
        t0 = time.perf_counter()
        inds = mod.classify(ctxt, ht, name, fkw or '')[0]
        if not inds:
            fb = mod.classify_any(ctxt, ht, name, fkw or '')
            inds = [(fb, 0.0)] if fb else []
        primary = inds[0][0] if inds else '其他/未分类'
        allinds = ';'.join(i[0] for i in inds) or primary
        ctype, ctypes, _ev = mod.classify_type(name, ctxt + ' ' + st, fkw or '', bool(hasrec))
        dt = time.perf_counter() - t0
        out.append((primary, allinds, ctype, ctypes, dt))
    o, nw = out
    return (cid, name[:60], o[:4], nw[:4], o[4], nw[4])


def _init():
    one.old = load(OLD, 'tax_old')
    one.new = load(NEW, 'tax_new')


def compare(inp, out):
    lines = open(inp, encoding='utf-8').read().splitlines()
    bad = []
    nmis = 0
    n = 0
    t_old = t_new = 0.0
    with mp.Pool(8, initializer=_init) as pool:
        for res in pool.imap_unordered(one, lines, chunksize=200):
            n += 1
            cid, name, o, nw, dto, dtn = res
            t_old += dto
            t_new += dtn
            if o != nw:
                nmis += 1
                if len(bad) < 20:
                    bad.append(dict(cid=cid, name=name, old=o, new=nw))
            if n % 100000 == 0:
                print(f'  比对 {n} 差异 {nmis}', flush=True)
    summary = dict(total=n, mismatch=nmis, samples=bad,
                   old_sec=round(t_old, 1), new_sec=round(t_new, 1),
                   old_ms=round(t_old * 1000 / max(n, 1), 3),
                   new_ms=round(t_new * 1000 / max(n, 1), 3),
                   speedup=round(t_old / max(t_new, 1e-9), 2))
    json.dump(summary, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in summary.items() if k != 'samples'},
                     ensure_ascii=False), flush=True)


if __name__ == '__main__':
    if sys.argv[1] == 'extract':
        extract(sys.argv[2])
    else:
        compare(sys.argv[2], sys.argv[3])
