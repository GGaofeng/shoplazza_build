# 本地 1688 采集流程

用于用户要求调用本机采集器，且提供 1688 店铺或商品链接时。本节记录在当前 Windows 环境验证过的入口；路径、接口和依赖可能变化，先检查实际项目及服务，不能假定其他机器相同。

## 区分两种采集

- `http://127.0.0.1:8889/shop-offers` 及 `POST /api/v1/shop-offers/collect` 接收 **1688 店铺全部商品页**，返回商品链接和 Excel；它不是商品详情、价格或 SKU 接口。用户已提供链接 Excel 时直接使用该文件，无须再采一次店铺链接。
- 本机详情采集代码位于 `D:\tools\vscode_demo\caijixitong-full\ecommerce_crawler_worker`，入口类为 `ecommerce_crawler_worker.services.crawler.platforms.shop1688.crawler.Shop1688Crawler`。`crawl(url)` 返回标准化 `ProductItem`；当前实现的 `_fetch_product_data(url)` 返回 `(ok, raw)`，再用同目录 `parser.parse_data_to_item(raw)` 生成商品数据。后者是私有方法，升级后先核对签名与返回结构。
- 另一种方式是 worker 的 `POST /api/v1/crawl`：它是异步任务，需有效 `X-API-Key`、task_id、链接列表、callback_url 和 webhook_secret，结果通过回调处理；`accepted` 仅代表任务接收。先检查服务的 `/api/openapi.json`、现有调用链和回调状态，勿凭猜测造密钥或回调。只做本地批处理且已有项目环境时，可直接调用上面的详情采集类。

## Excel 到详情结果

1. 检查 Excel 工作表、链接列、表头和排序，提取实际商品 URL 到 UTF-8 文本文件，每行一条，保留原顺序。以下仅适用于首工作表首列为链接且首行为表头的文件；先确认 `python` 环境有 `openpyxl`：

   ```powershell
   python -c "import openpyxl,sys,pathlib; s=openpyxl.load_workbook(sys.argv[1],read_only=True,data_only=True).active; rows=list(s.values); pathlib.Path(sys.argv[2]).write_text('\n'.join(str(r[0]).strip() for r in rows[1:] if r[0]),encoding='utf-8')" '商品表.xlsx' 'urls.txt'
   ```

2. 核对 worker 项目及 `.venv\Scripts\python.exe` 存在，使用项目虚拟环境和项目根作为 `PYTHONPATH`。本技能的辅助脚本按顺序去重、逐条调用详情采集器，将 URL、原始顺序、UTC 采集时间、标准化商品和 raw 写入 JSONL。先用 `--dry-run` 查看待采数，再去掉该选项执行；不要把真实密钥传入脚本或写入结果。

   ```powershell
   $env:PYTHONPATH = 'D:\tools\vscode_demo\caijixitong-full\ecommerce_crawler_worker'
   $env:PYTHONIOENCODING = 'utf-8'
   & 'D:\tools\vscode_demo\caijixitong-full\ecommerce_crawler_worker\.venv\Scripts\python.exe' 'C:\Users\123\.codex\skills\shoplazza-build-workflow\scripts\collect_1688.py' --urls 'urls.txt' --output 'collection.jsonl' --dry-run
   ```

3. 采集器先尝试 HTTP，再通过自身浏览器流程获取页面；出现 1688 登录或滑块时，请用户在弹出的 Chrome 完成，采集器等待后继续。不得代解验证码或绕过网站、浏览器的安全限制。如果仍被拦截、需要反复验证或进程卡住，记录状态，等待用户完成正常验证；必要时停止进程并从检查点续采，不猜测为成功。
4. JSONL 每行是一条尝试。正常重跑跳过已成功及已有错误记录；需要重试错误时追加 `--retry-errors`，不会重复采集成功链接。按 URL 读取最后一次记录判断结果，统计成功、失败、待处理；中断可能留下不完整行，脚本会报行号，先人工检查并修复该行后再续跑。原始采购库存仅为采集时快照。

## 核对原始数据

标准化结果包含标题、选项、价格、库存、主图和 `variant_image_src` 等，但字段缺失或解析回退时不能推断真实事实。`raw` 的实际结构由当前解析分支决定；可检查 `sku_map`、`sku_props`、`offerPriceRanges_data`、`temp_model` 和 `offer_detail`。例如本机曾返回 `sku_map[].priceAmount = 2`，表明相关价格涉及两件起订；该字段可能缺失或含义随来源变化，应结合页面和供应商信息核对。解析器在 SKU 价缺失时可能回退阶梯价或商品价，不能因此认定为单件采购价。

区分单件、成对、套装、左右手、尺寸及颜色，检查图片授权和图片与规格的对应。用户明确允许以两件起订价作为计价依据时，按该授权继续，并报告起订限制和未验证的单件价；缺少对应依据的规格不要编造。批量上架前先创建、回读并检查一个样品草稿，再按用户的发布授权继续。
