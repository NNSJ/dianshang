# 架构设计

## 1. 分层结构

```
┌──────────────────────────────────────────────────────────────────────┐
│  接入层  CLI (argparse)          │  Web Demo (标准库 http.server)     │
│  ecoprice search/compare/...     │  POST /api/search → 子进程调用 CLI │
└──────────────────────┬───────────┴────────────────────┬──────────────┘
                       │                                │
                       ▼                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│  编排层  core/collector.py        build_report(FetchConfig)          │
│  并发调度 · 降级策略 · 阶段快照 · 统计聚合 · 历史落盘                  │
└──────────────────────┬──────────────────────────────────────────────┘
                       │
   ┌───────────────────┼───────────────────┬──────────────────────┐
   ▼                   ▼                   ▼                      ▼
┌─────────┐     ┌──────────────┐    ┌──────────────┐      ┌──────────────┐
│ 采集层  │     │  清洗层      │    │  去重层      │      │  分析层      │
│providers│     │core/cleaner  │    │core/dedup    │      │core/scoring  │
│jd/taobao│     │ 归一化/过滤  │    │ 同款聚类     │      │ 性价比/标注  │
│/pdd     │     └──────────────┘    └──────────────┘      │core/trend    │
│+simulator│                                                    趋势/快照  │
└─────────┘                                                     └──────────────┘
   │                                                              │
   ▼                                                              ▼
┌──────────────┐                                          ┌────────────────┐
│ HTTP 客户端   │                                          │  可视化层      │
│ 重试/限速/    │                                          │viz/charts      │
│ UA轮换/风控   │                                          │html_report     │
└──────────────┘                                          │web/static      │
                                                          └────────────────┘
```

## 2. 模块职责

| 模块 | 路径 | 职责 |
|------|------|------|
| 数据模型 | `models.py` | `Product`/`Offer`/`ProductGroup`/`RankedItem`/`TrendSummary`/`SearchReport`，全部 dataclass，序列化即 API 契约 |
| 配置 | `config.py` | 平台元数据（名称/配色/搜索 URL）、评分权重、抓取参数 |
| HTTP 客户端 | `providers/http_client.py` | 会话复用、UA 轮换、请求间隔抖动、指数退避重试、风控特征识别 |
| 适配器基类 | `providers/base.py` | `BaseProvider` 抽象接口 + `ProviderRegistry` 注册表 + 销量文本解析工具 |
| 平台适配器 | `providers/{jd,taobao,pdd}.py` | 各平台独立解析逻辑，命中风控时抛 `BlockedError` |
| 离线仿真 | `providers/simulator.py` | 确定性数据源，共享商品原型以复现跨平台同款场景 |
| 清洗 | `core/cleaner.py` | 价格/销量/评分解析归一化、营销词剥离、非法记录剔除 |
| 去重 | `core/dedup.py` | 型号签名优先 + 标题相似度聚类，跨平台同款合并 |
| 评分 | `core/scoring.py` | 三维归一化加权得分与推荐标注规则 |
| 趋势 | `core/trend.py` | 历史快照读写、序列补齐、涨跌方向与波动率计算 |
| 编排 | `core/collector.py` | 并发采集、清洗去重、评分排序、跨平台对比、统计汇总 |
| 图表 | `viz/charts.py` | 5 类 matplotlib 图表，中文字体自动探测 |
| 报告 | `report.py` / `html_report.py` | 终端表格（中文对齐）、CSV、JSON、自包含 HTML 报告 |
| Web | `web/server.py` + `web/static/*` | 演示站点，API 层以子进程真实调用 CLI |

## 3. 关键设计决策

### 3.1 适配器 + 降级双层采集

三大平台均有反爬策略（京东风控页 / 淘宝登录墙 / 拼多多 `anti_content` 签名）。若只实现真实抓取，工具在无 Cookie 环境下必然不可用。因此：

- **第一层**：真实适配器，各自解析平台页面/接口结构；风控时抛 `BlockedError`。
- **第二层**：确定性离线仿真器，按关键词生成**跨平台共享商品原型**的报价。

降级是**显式且可追溯**的：每条记录带 `source` 字段（`live`/`offline`），报告 `warnings` 会说明哪些平台走了仿真，命令行 `--no-fallback` 可禁用降级直接失败。

仿真器不是装饰性假数据——它围绕同一批原型在三平台生成不同价格/店铺/销量，使**去重聚类、价差计算、性价比排序**这些核心逻辑被真实地走通与验证。

### 3.2 去重：型号签名优先

纯标题相似度易误判。策略：

1. 提取型号签名（`字母+数字` 组合，如 `A9`、`E5`），签名一致直接判定同款；
2. 否则用 `max(Jaccard(字符token), SequenceMatcher × 0.92)` 与阈值 0.62 比较。

簇内保留**全部报价**（`offers`）而非只留一条，这样跨平台价差才能算出来。

### 3.3 性价比评分

```
value_score = 100 × ( w_price × price_norm
                     + w_sales × sales_log_norm
                     + w_rating × rating_norm )

默认权重：price 0.50 / sales 0.25 / rating 0.25
```

- 价格线性归一化并**反向**（越低越好）；
- 销量用 `log1p` 压缩长尾后再归一化，避免爆款一家独大；
- 评分按簇内最高店铺评分取。

推荐标注由规则生成：全网最低价、高性价比（≥82）、口碑之选（≥4.8）、销量王、跨平台省 X 元。

### 3.4 趋势数据的两级来源

1. **真实历史**：`data/history/<slug>.json` 按日累积快照，多次运行后自然形成曲线；
2. **确定性补齐**：历史不足 3 个点时，用以 `uid` 为种子的随机游走补齐 30 天，并标记 `synthetic=True`，避免图表空白但不伪造"已发生的历史"。

### 3.5 Web 层不重新实现业务逻辑

演示网页的 `POST /api/search` 通过 `subprocess` 真实执行 `python -m ecoprice search ... --format json`，解析其 stdout。好处是**网页展示的一定是脚本真实产出**，不存在两套逻辑漂移。CLI 的 JSON 模式保证 stdout 纯净（提示信息一律走 stderr）。

## 4. 数据流

```
keyword ──► ThreadPoolExecutor(每平台一个任务)
              │
              ├─ JDProvider.search()      ┐
              ├─ TaobaoProvider.search()  ├─► 失败/风控 ──► simulator.simulate_products()
              └─ PDDProvider.search()     ┘
              │
              ▼
        raw: list[Product]  ──► cleaner.clean_all() ──► cleaned + dropped
              │
              ▼
        dedup.group_products() ──► list[ProductGroup]（跨平台同款簇）
              │
              ▼
        scoring.score_groups() + tag_offers() ──► score + tags
              │
              ├─► trend.build_trends() ──► 平台均价序列 + 单品趋势摘要
              │
              ▼
        items: list[RankedItem]（按 price 升序，附 rank）
              │
              ├─► compares: list[CompareRow]（同款跨平台价差，降序）
              ├─► stats: 各平台 count/min/max/avg/rating/sales
              └─► SearchReport ──► JSON / CSV / 终端表格 / HTML / Web JSON
```

## 5. 可扩展点

| 需求 | 扩展方式 |
|------|----------|
| 接入新平台 | 实现 `BaseProvider` 子类并 `@register_provider`，自动进入注册表与 CLI `--platforms` |
| 更换数据源（官方开放平台） | 新增 `providers/xxx.py`，在 `SearchRequest` 走同一清洗/去重/评分链路 |
| 调整推荐策略 | 改 `config.DEFAULT_WEIGHTS` 或 `core/scoring.py` 规则 |
| 接入数据库存储 | 替换 `core/trend.save_history` 的 JSON 落盘实现 |
| 换前端图表库 | `web/static/app.js` 的 SVG 渲染层是自包含的，可整体替换为 ECharts/Chart.js |
