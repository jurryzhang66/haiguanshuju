import sqlite3
c = sqlite3.connect(r'D:\waimao\海关数据整理\data\haiguan.sqlite3')
q = lambda s: c.execute(s).fetchone()[0]
print('文件总数', q('select count(*) from files'))
print('done', q("select count(*) from files where status='done'"))
print('非done', q("select count(*) from files where status<>'done'"))
print('error', q("select count(*) from files where status='error'"))
print('rows_done', q('select sum(rows_done) from files'))
print('rows_zero', q('select sum(rows_zero) from files'))
print('done但0行', q("select count(*) from files where status='done' and rows_done=0"))
print('公司', q('select count(*) from companies'))
print('联系人', q('select count(*) from contacts'))
print('空行业', q("select count(*) from companies where industry=''"))
print('空性质', q("select count(*) from companies where company_type=''"))
print('\n异常/零行文件:')
for r in c.execute("select name,rows_done,rows_zero,round(elapsed),status,error from files "
                   "where status<>'done' or rows_zero>0 order by rows_done desc limit 10"):
    print('  ', r)
print('\n最小 5 个文件:')
for r in c.execute("select name,rows_done,status from files order by rows_done limit 5"):
    print('  ', r)
