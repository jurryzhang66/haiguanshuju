# 海关客户库（haiguan.sqlite3）

把 `D:\BaiduNetdiskDownload\中国海关进出口贸易数据（2017-2025年）年\海关数据\海关数据采集`
下的 527 个外贸客户表格清洗、去重、分类，落成一个可查询的 SQLite 库，并提供本地网页界面做
「按国家 / 行业筛选 + 导出 Excel」和「宠物、垃圾袋重点名单」报表。

## 目录

```
D:\waimao\海关数据整理\
├─ 程序\
│  ├─ qclean.py      字段清洗（公司名/域名/邮箱/电话/国家/地址解析）
│  ├─ taxonomy.py    行业关键词 + HS 编码 + 打分分类，宠物/垃圾袋规则
│  ├─ sheetmap.py    8 类表格版式识别与取数（xlsx/xls/csv，含错位表头特例）
│  ├─ ingest.py      入库主程序（建表、去重合并、断点续跑、汇总分类）
│  ├─ app.py         Flask 查询界面 + 导出入（端口 8777）
│  ├─ reports.py     宠物 / 宠物商店 / 垃圾袋 Excel 报表
│  ├─ 打开界面.bat    启动界面并打开浏览器
│  └─ 导入数据.bat    命令行全量导入（可 Ctrl+C 中断，下次续跑）
├─ data\
│  ├─ haiguan.sqlite3   主库
│  └─ ingest.log        导入日志
├─ 报告\              宠物与垃圾袋客户_YYYYMMDD.xlsx
└─ tools\             排错、统计用的小脚本
```

## 怎么用

1. 双击 `程序\打开界面.bat`（或 `python app.py`），浏览器打开 http://127.0.0.1:8777
2. 首次导入：界面右上「开始 / 继续导入」→ 后台跑，可随时「暂停」「停止」
3. 中断（关机、关窗口、点停止）后再点「开始 / 继续导入」，会从每个文件上次写完的行继续，不会重头
4. 查询页选国家 / 行业 / **公司性质** / 标签 / 关键词，直接「导出 CSV」或「导出 Excel」
5. 重点名单：`python reports.py`，生成 `报告\宠物与垃圾袋客户_日期.xlsx`（三张表：宠物客户 / 宠物商店 / 垃圾袋客户）
6. 命令行导入：`python ingest.py --workers=10`（10 个进程并行解析表格，入库仍单写者，保证去重正确）；`--only=关键词` 只跑某个文件，`--limit=N` 只跑前 N 个，`--finalize` 只重算行业/性质/标签（改词库后用这个，不用重跑数据）

解释器固定用 `D:\Users\admin\AppData\Local\Programs\Python\Python313\python.exe`
（有 flask / openpyxl / pandas；PATH 里的 `python` 是另一套运行时，跑不了界面）。

## 数据规模

源目录 527 个文件（xlsx/xls/csv，约 1.4 GB），版式分四类：

| 版式 | 数量 | 特征 |
|---|---|---|
| 9 列带表头 | 157 | `0,url,公司,地址,联系人,手机,email,网站,国家`（52wmb 公司页） |
| 16 列带表头 | 135 | 采购商 / 供应商 / 金额 / 提单号 / 港口（真实提单） |
| 领英 18 列 | ~20 | 姓名、职位、公司、行业、领英主页 |
| 无表头前缀式 | ~100+ | 每行 `0, https://52wmb.com/lbuyer/<id>, 地址：…, 联系人：…` |
| 特例 | 14 | 7 列公司表、6 列网页线索、1 个 GBK CSV、1 个 19 列错位表、1 个损坏文件 |

## 去重规则

身份键按优先级：

1. **52wmb 链接里的 buyer/company id**（同一采购商跨文件最可靠的身份）
2. **公司域名**（去 www、去平台域名，如 facebook/alibaba/gmail 不算）
3. **规范化公司名**（转小写、去标点、剥离 inc/llc/ltd/co/gmbh/sa/srl/bv/group/international 等后缀）

三者命中不同公司时执行合并：记录数、金额累加；空字段用更完整的值补；联系人、产品、来源文件全部迁移到保留的那条公司上。

同一公司有 2 个以上联系人时**全部保留**，存在 `contacts` 表；公司主邮箱/主电话取最先出现的有效值。

## 行业分类

`taxonomy.py` 里 52 个中文行业（宠物用品、塑料包装、家用电器、机械加工、汽车配件、医疗器械、电线电缆、钢铁与金属材料、木制品与托盘…），词库含英语 + 西语/葡语提单常用词，可按拼音/多语种命中。
对每家公司汇总后的产品文本、HS 前 4 位、公司名特征、来源文件名关键词加权打分，取前 3 个行业：

- 产品描述命中词 +1，复合短语 +1.6
- HS 前 4 位 +2.4
- 公司名特征 +1.0
- 来源文件名关键词 +0.5
- 门槛：最高分 ≥ 1.2，且候选 ≥ 最高分 55%；不够门槛时用 `classify_any` 兜底（0.3），仍无线索才写「其他/未分类」

**每家公司必有行业字段**，没有空白。分类在汇总阶段按公司做一次（不是逐行），改词库后点「重新汇总分类」或 `python ingest.py --finalize`，几分钟即可，不用重跑数据。

## 公司性质

`taxonomy.classify_type()` 判定，一家公司可同时有多个性质，主性质按优先级取：

制造商（manufacturer/factory/plant/производство 等）→ 连锁店（chain/store/outlet/retail chain）→ 进出口贸易商（import/export/trading/forwarder）→ 批发商（wholesale/distributor）→ 零售商（retail/store/shop）

判据权重：公司名 1.0、产品描述 0.55、来源文件名 0.35；有提单记录但无任何特征时默认「进出口贸易商」。
`company_type` 存主性质，`company_types` 存全部性质（分号分隔），`industry_kw` 存命中的文件名关键词。

## 表结构（要点）

- `companies` 公司主表：名称、域名、国家、地址、主邮箱/电话、行业、行业副标签、**公司性质 / 全部性质**、标签、记录数、交易区间、金额、主要产品、HS、供应商、来源文件数
- `company_keys` 身份键（`key_type` = wmb / domain / name），去重靠它
- `contacts` 联系人（`UNIQUE(company_id,name,email,phone)`，同公司多人全存）
- `company_products` 产品 / HS / 供应商词频（`kind` = p / h / s）
- `company_files` 公司与来源文件对应
- `files` 每个源文件的进度：`status`、`rows_done`（已消费数据行）、`rows_total`、`error`
- `job_state` 任务状态：`status`（idle/running/paused/stopped/completed）、`pid`、`current_file`、`message`

## 性能与多进程

解析（读 Excel）和入库（去重写库）是两件事：

- 解析用 `multiprocessing` 多进程（`--workers=N`，默认 CPU-2），一个进程一个文件转成 `data\_parsed\<id>.jsonl`
- 入库仍是**单写者**（一个进程），因为身份键去重、跨文件合并必须串行，否则会把同一家公司并成两条

所以在多核机器上并行的是"读表"，写库受 SQLite 单写者限制。实测（i5-13500H，12 核 16 线程，NVMe）：
单进程约 2000 行/秒；10 进程预解析后依旧约 2000~2400 行/秒——后端卡在写入不在解析。
换更快的 CPU / 更大内存提升有限；要再快只能按国家或按文件分多个库并行跑，最后合并（合并时还得重新去重）。

## 断点续跑怎么实现

每 4000 行一个事务：写数据 + 更新 `files.rows_done` 同时提交。恢复时重开该文件，跨 sheet 用全局行号跳过 `gidx <= rows_done` 的行。
控制信号在每个批次边界读 `job_state.status`：`paused` 原地等待，`stopped` 退出进程。所以断电最多丢最后一个未提交批次（<4000 行），不会从头再来。

## 重点名单口径

- **宠物客户**：行业命中 宠物用品 / 宠物食品，或产品文本命中 pet food、dog、cat、pet supply、宠物 等
- **宠物商店**：宠物客户中，公司名/域名命中 pet shop、pet store、pet supply、pet center、petland、petco、petsmart 等零售特征
- **垃圾袋客户**：产品文本命中 trash bag、garbage bag、bin liner、refuse sack、polybag、compostable/biodegradable bag、dog poop bag、垃圾袋、连卷袋 等
- **开发优先级**：A = 有邮箱且（多联系人或 ≥10 条交易）；B = 有邮箱或多联系人；C = 只有公司名

## 常见问题

- 端口被占：设环境变量 `HG_PORT=8788` 再启动
- 某文件报错：`files.status='error'` 且 `error` 字段写了原因，其它文件不受影响；修好后把该行状态改回 `pending` 即可重跑
- 领英目录（`...\海关数据\领英`，476 个文件）当前**没有**并入；要并入就把 `job_state` 里的 `source_dir` 改成该目录再启动（增量注册）
- `ingest.log` 里 `used=0` 只是日志统计变量被批次清零的显示问题，入库数据不受影响
