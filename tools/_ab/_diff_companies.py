# -*- coding: utf-8 -*-
"""逐行比对两个库的 companies 表，打印差异行"""
import sqlite3
import sys

A, B = sys.argv[1], sys.argv[2]
cols = ('id,name,name_norm,domain,country,country_raw,address,website,email_primary,phone_primary,'
        'industry,industries,industry_kw,contact_count,email_count,records,trade_first,trade_last,'
        'amount_sum,top_products,hs_codes,top_suppliers,source_files,files_sample,tags,company_type,'
        'company_types,name_source').split(',')
qa = 'SELECT %s FROM companies ORDER BY id' % ','.join(cols)
ca = sqlite3.connect('file:%s?mode=ro' % A.replace('\\', '/'), uri=True).execute(qa)
cb = sqlite3.connect('file:%s?mode=ro' % B.replace('\\', '/'), uri=True).execute(qa)
n = 0
d = 0
while True:
    ra = ca.fetchone()
    rb = cb.fetchone()
    if ra is None and rb is None:
        break
    n += 1
    if ra != rb:
        d += 1
        if d <= 5:
            diffs = [(c, ra[i] if ra else None, rb[i] if rb else None)
                     for i, c in enumerate(cols) if (ra or ())[i:i+1] != (rb or ())[i:i+1]]
            print('id', ra[0] if ra else None, diffs)
print('rows', n, 'diff', d)
