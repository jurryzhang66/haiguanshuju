# -*- coding: utf-8 -*-
"""阶段拆分：A=纯读表+extract，B=完整入库，差值即清洗+SQL
用法：python _perf_stage.py <code_dir> <file_name> <tag>
"""
import sys
import os
import time
import sqlite3

CODE = sys.argv[1]
NAME = sys.argv[2]
TAG = sys.argv[3]
sys.path.insert(0, CODE)
import ingest  # noqa
import sheetmap  # noqa
assert ingest.__file__.startswith(CODE)

SRC = r'D:\BaiduNetdiskDownload\中国海关进出口贸易数据（2017-2025年）年\海关数据\海关数据采集'
PATH = os.path.join(SRC, NAME)
DB = r'D:\waimao\海关数据整理\data\_ab\stage_%s.sqlite3' % TAG

# A) 纯读取 + 抽取
t0 = time.time()
if hasattr(sheetmap, 'detect_and_stream'):
    layout, stream = sheetmap.detect_and_stream(PATH)
    gen = ((s, r) for s, rows in [(None, None)] for r in ()) if False else stream
    n = 0
    for sheet, raw in gen:
        if not isinstance(raw, (list, tuple)):
            continue
        try:
            sheetmap.extract(raw, layout)
        except Exception:
            pass
        n += 1
else:
    layout = sheetmap.detect_layout(PATH)
    n = 0
    for sheet, rows in sheetmap.open_reader(PATH)[1]():
        for raw in rows:
            if not isinstance(raw, (list, tuple)):
                continue
            try:
                sheetmap.extract(raw, layout)
            except Exception:
                pass
            n += 1
tA = time.time() - t0
print(f'[A 读表+抽取] {n} 行 {tA:.1f}s → {n/tA:.0f} 行/秒  layout={layout.get("mode_desc")}')

# B) 完整入库
for ext in ('', '-wal', '-shm'):
    if os.path.exists(DB + ext):
        os.remove(DB + ext)
conn = sqlite3.connect(DB)
conn.execute('PRAGMA journal_mode=WAL')
conn.execute('PRAGMA synchronous=NORMAL')
ingest.init_db(conn)
ingest.register_files(conn, SRC)
ingest.set_state(conn, 'status', 'running')
g = ingest.Ingest(conn, verbose=False)
g.load_keys()
fid = conn.execute('SELECT id FROM files WHERE name=?', (NAME,)).fetchone()[0]
t0 = time.time()
g.run_file(fid, PATH, NAME, ingest.file_keyword(NAME))
tB = time.time() - t0
rows = conn.execute('SELECT rows_done,rows_used FROM files WHERE id=?', (fid,)).fetchone()[0]
print(f'[B 完整入库] {rows} 行 {tB:.1f}s → {rows/tB:.0f} 行/秒')
print(f'[C 差值 清洗/去重/SQL] {tB-tA:.1f}s → {rows/max(tB-tA,1e-9):.0f} 行/秒; '
      f'读取占比 {tA/tB*100:.0f}%')
conn.close()
