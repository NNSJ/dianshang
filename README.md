# ecoprice · 电商商品价格自动化采集与对比工具

按关键词批量采集京东 / 淘宝 / 拼多多的商品价格、销量、店铺评分与链接，自动清洗去重、按价格从低到高排序，输出性价比推荐标注、价格趋势图表与同款跨平台价差。

```
采集 → 清洗 → 去重 → 排序 → 评分 → 趋势 → 可视化 / 报告
```

## 特性

- **三平台适配器**：京东、淘宝/天猫、拼多多独立解析逻辑，统一 `BaseProvider` 接口
- **优雅降级**：平台触发反爬风控时自动切换到确定性离线仿真，工具在任何网络环境都能跑通；每条记录标记 `source`（live/offline），降级情况在报告告警中明示
- **跨平台去重**：型号签名 + 标题相似度聚类，把三平台的同款合并成商品簇，保留全部报价以计算价差
- **性价比评分**：价格/销量/店铺评分三维加权（对数压缩销量长尾），生成"全网最低价/高性价比/口碑之选/销量王"推荐标注
- **价格趋势**：按日累积历史快照，计算涨跌方向、波动率与平台均价走势
- **双重可视化**：matplotlib 静态图表（5 张 PNG）+ 演示网页手写 SVG 图表（零外部依赖，离线可用）
- **命令行 + 网页**：CLI 6 个子命令；网页输入关键词即可现场调用脚本

## 快速开始

```bash
# 依赖
pip install -r requirements.txt

# 安装（推荐，可直接用 ecoprice 命令）
pip install -e .

# 或不安装，直接运行
export PYTHONPATH=src
python -m ecoprice --help
```

### 常用命令

```bash
# 采集并对比（终端表格 + JSON/CSV + 图表）
ecoprice search 无线耳机

# 指定平台与过滤条件
ecoprice search 机械键盘 --platforms jd,pdd --min-price 100 --max-price 800

# 强制离线仿真（不触网，秒回）
ecoprice search 蓝牙耳机 --offline

# JSON 输出（stdout 纯净，可管道处理）
ecoprice search 扫地机器人 --format json | jq '.items[0]'

# 生成 HTML 报告
ecoprice report output/无线耳机-xxxxxxxx.json -o report.html

# 对比两个关键词的历史结果
ecoprice compare output/A.json output/B.json

# 查看价格趋势快照
ecoprice trend 无线耳机 --days 30

# 启动演示网页
ecoprice serve --port 8000
```

### 命令行输出示例

```
关键词: 《无线耳机》    生成时间: 2026-12-30T08:44:36
原始记录 32 条 → 清洗后 32 条 → 去重后 8 款 (移除重复 24 条)
最低价商品: 索尼 无线耳机长续 青春版 C1
性价比最高: 索尼 无线耳机长续 青春版 C1
跨平台同款可比对 8 款

┌─────┬────────────────────────────────────┬────────────┬──────────┬────────────┬───────────┬──────────┬────────────────────────┐
│ #   │ 商品名称                           │ 价格       │ 平台     │ 店铺评分   │ 销量      │ 性价比   │ 推荐标注               │
├─────┼────────────────────────────────────┼────────────┼──────────┼────────────┼───────────┼──────────┼────────────────────────┤
│ 1   │ 索尼 无线耳机长续 青春版 C1        │ ¥52.26     │ 拼多多   │ 4.6        │ 2432      │ 88.7     │ 全网最低价,高性价比    │
│ 2   │ 小米 无线耳机主动 专业版 A9        │ ¥55.40     │ 拼多多   │ 4.9        │ 2701      │ 88.5     │ 高性价比,口碑之选      │
...
```

## 演示网页

```bash
ecoprice serve --port 8000
# 打开 http://127.0.0.1:8000/
```

- 页面初始化即展示**输入数据示例**与**对应结果示例**（两个 Tab 可切换）
- 输入任意关键词点击「开始采集」→ 后端以子进程真实执行 `python -m ecoprice search ...`，返回真实 JSON
- 实时渲染 4 张 SVG 图表 + 横向对比表 + 跨平台价差表
- 「离线仿真模式」开关可在无网络环境复现完整流程

## 项目结构

```
src/ecoprice/
├── models.py              # 数据模型（同时是 API 契约）
├── config.py              # 平台元数据、评分权重、抓取参数
├── cli.py                 # 命令行入口（search/compare/trend/report/serve/demo）
├── report.py              # 终端表格 / CSV / JSON
├── html_report.py         # 自包含 HTML 报告
├── providers/             # 采集层
│   ├── base.py            # BaseProvider 抽象 + 注册表
│   ├── http_client.py     # 重试 / 限速 / UA 轮换 / 风控识别
│   ├── jd.py taobao.py pdd.py
│   └── simulator.py       # 确定性离线仿真（含跨平台同款原型）
├── core/                  # 处理层
│   ├── collector.py       # 并发编排 + 降级 + 统计
│   ├── cleaner.py         # 字段归一化
│   ├── dedup.py           # 同款聚类
│   ├── scoring.py         # 性价比评分与标注
│   └── trend.py           # 历史快照与趋势
├── viz/charts.py          # matplotlib 图表
└── web/                   # 演示网页（标准库 HTTP 服务 + 原生 SVG 前端）
```

## 文档

| 文档 | 内容 |
|------|------|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 分层结构、模块职责、关键设计决策、数据流 |
| [docs/DATA_COLLECTION.md](docs/DATA_COLLECTION.md) | 抓取流程、HTTP 细节、三平台解析实现、降级与清洗规则 |
| [docs/VISUALIZATION.md](docs/VISUALIZATION.md) | 6 类图表的维度/编码/取数、配色规范、网页布局与数据契约 |

## 分支与协作流程

本仓库以 `main` 为发布主干，`dev` 为开发线。**新功能一律走 feature 分支 + PR，评审通过后才合并进 `main`**：

```bash
git checkout -b feature/<功能名>          # ① 从 main 拉分支
#   ... 在分支上写代码 ...
git commit -am "feat: ..."
git push -u origin feature/<功能名>        # ② 推分支
gh pr create --base main --head feature/<功能名> --title "..." --body "..."   # ③ 开 PR
#   ④ 评审 + CI 通过后
gh pr merge --squash                      # ⑤ 合并进 main
```

约定要点：

- **合并是评审的结果**，评审未通过不合并；PR 未通过前不得直接推 `main`
- 分支命名 `feature/<功能名>`，提交信息用 `feat:` / `fix:` / `docs:` 前缀
- PR 描述需写清改动动机、影响范围与验证方式
- `main` 保持随时可发布状态，不接受未评审的直接提交

## 测试

```bash
python -m pytest tests/ -q
```

20 个用例覆盖清洗解析、去重聚类、评分排序、趋势计算与端到端流程。

## 接入真实数据

当前三个平台在无登录态环境均会触发风控，工具会自动降级。拿到 Cookie 后即可真实抓取：

```bash
export ECOPRICE_COOKIE="你的cookie字符串"
ecoprice search 无线耳机 --platforms jd --delay 2
```

也可在 `providers/` 下新增适配器接入平台官方开放平台 API，复用全部下游清洗/去重/评分链路。

## 合规提示

请遵守各平台服务条款与 `robots.txt`，控制抓取频率（默认请求间隔 ≥1.2s），采集数据仅用于个人比价分析。
