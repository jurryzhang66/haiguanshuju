# -*- coding: utf-8 -*-
"""优化后单文件阶段拆分：cProfile + 每行 SQL 条数
用法：python _perf_new.py <code_dir> <file_name>
"""
import sys
import os
import json
import time
import sqlite3
import cProfile
import pstats
import io

CODE = sys.argv[1]
NAME = sys.argv[2]
sys.path.insert(0, CODE)
import ingest  # noqa
assert ingest.__file__.startswith(CODE)

SRC = r'D:\BaiduNetdiskDownload\中国海关进出口贸易数据（2017-2025年）年\海关数据\海关数据采集'
DB = r'D:\waimao\海关数据整理\data\_ab\prof_new.sqlite3'
for ext in ('', '-wal', '-shm'):
    if os.path.exists(DB + ext):
        os.remove(DB + ext)
conn.close()
conn = sqlite3.connect(DB)
conn.execute('PRAGMA journal_mode=WAL')
conn.execute('PRAGMA synchronous=NORMAL')
ingest.init_db(conn)
ingest.register_files(conn, SRC)
ingest.set_state(conn, 'status', 'running')
g = ingest.Ingest(conn, verbose=False)
g.load_keys()
fid = conn.execute('SELECT id FROM files WHERE name=?', (NAME,)).fetchone()[0]

# 1) 每行 SQL 条数（trace）
counts = {}
def trace(sql, *_):
    s = sql.strip().split('\n')[0][:60]
    counts[s] = counts.get(s, 0) + 1
conn.set_trace_callback(trace)
t0 = time.time()
g.run_file(fid, os.path.join(SRC, NAME), NAME, ingest.file_keyword(NAME))
dt = time.time() - t0
conn.set_trace_callback(None)
rows = conn.execute('SELECT rows_done,rows_used FROM files WHERE id=?', (fid,)).fetchone()
print(f'\n[run] {rows[0]} 行 {dt:.1f}s → {rows[0]/dt:.0f} 行/秒')
for s, c in sorted(counts.items(), key=lambda x: -x[1])[:12]:
    print(f'  {c/rows[0]:6.3f} 条/行  {s}')

# 2) cProfile 单文件（新库重跑一次，同文件）
for ext in ('', '-wal', '-shm'):
    if os.path.exists(DB + ext):
        os.remove(DB + ext)
conn.close()
conn = sqlite3.connect(DB)
conn.execute('PRAGMA journal_mode=WAL')
conn.execute('PRAGMA synchronous=NORMAL')
ingest.init_db(conn)
ingest.register_files(conn, SRC)
ingest.set_state(conn, 'status', 'running')
g = ingest.Ingest(conn, verbose=False)
g.load_keys()
fid = conn.execute('SELECT id FROM files WHERE name=?', (NAME,)).fetchone()[0]
pr = cProfile.Profile()
pr.enable()
g.run_file(fid, os.path.join(SRC, NAME), NAME, ingest.file_keyword(NAME))
pr.disable()
s = io.StringIO()
pstats.Stats(pr, stream=s).sort_stats('tottime').print_stats(18)
print(s.getvalue())

