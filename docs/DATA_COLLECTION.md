# 数据获取核心逻辑

## 1. 抓取流程

```
        ┌─────────────┐
        │ FetchConfig │  keyword / platforms / pages / limit / 权重 / 过滤器
        └──────┬──────┘
               ▼
   ┌───────────────────────┐
   │ ThreadPoolExecutor    │  每平台一个独立任务，互不阻塞
   └───────────┬───────────┘
               ▼
      ┌────────────────────┐
      │  HttpClient.get()  │  ①限速 ②UA轮换 ③超时 ④指数退避重试 ⑤风控检测
      └─────────┬──────────┘
                ▼
      ┌────────────────────┐
      │ Provider.search()  │  各平台独立解析
      └─────────┬──────────┘
                │ BlockedError / 异常
                ▼
      ┌────────────────────┐
      │ 降级决策           │  cfg.fallback=True → simulator
      └─────────┬──────────┘
                ▼
        list[Product]（带 source 标记）
```

## 2. HTTP 客户端细节

`providers/http_client.py`：

| 机制 | 实现 |
|------|------|
| 会话复用 | `requests.Session` 复用 TCP 连接 |
| 请求间隔 | `delay + random.uniform(0, 0.6)`，多线程下按实例记账 |
| UA 轮换 | 4 组桌面/移动 UA，每次请求随机选取 |
| 重试 | 网络异常与 5xx 走 `time.sleep(1.2 * (attempt+1))` 退避，最多 `retries` 次 |
| 风控检测 | 响应前 4000 字符匹配 `请输入验证码 / 当前人数过多 / captcha / anti_content / 风险` 等特征，命中即抛 `BlockedError` |
| Cookie | 支持 `ECOPRICE_COOKIE` 环境变量或 `--cookie`，用于带登录态抓取 |

## 3. 各平台采集实现

### 京东 `providers/jd.py`

- 端点：`https://search.jd.com/Search?keyword={kw}&enc=utf-8&page={n}`
- 解析：以 `<li class="gl-item">` 为切分单元，逐块抽取
  - 标题：`div.p-name` → 去标签
  - 价格：`div.p-price` 文本取数字，兜底读 `data-price` 属性
  - 店铺：`div.p-shop`
  - 评价/销量：`div.p-commit`（如"已有2.3万人评价"）
  - 评分：`data-score` 属性
  - SKU：`data-sku` / `data-spu`，链接拼 `https://item.jd.com/{sku}.html`
- 风控判定：页面不含 `gl-item` → 视为风控拦截

### 淘宝/天猫 `providers/taobao.py`

- 端点：`https://s.taobao.com/search?q={kw}&s=0`（翻页改 `s` 偏移）
- 解析：按商品卡片容器切分，抽取标题、`price` 容器、`sales/realSales` 容器、`shop` 链接、评分（`N分`）、`itemId`
- 风控判定：页面无 `g_page_config` 且无 `items` → 登录墙/风控

### 拼多多 `providers/pdd.py`

- 首选：`https://mobile.yangkeduo.com/proxy/api/search?keyword=&page=&size=`（JSON）
  - 字段：`goods_name` / `min_group_price`（分→元）/ `sales_tip` / `mall_name` / `goods_comment_count` / `hd_thumb_url`
  - 返回 `error_code` → 抛 `BlockedError`
- 回落：解析 SSR 页面的 `window.rawData` JSON
- 两者都失败 → 降级仿真

## 4. 降级：确定性离线仿真

`providers/simulator.py` 的设计目标是**复现真实的跨平台比价场景**：

1. **商品原型池**：`build_archetypes(keyword)` 按关键词品类（耳机/手机/空调/…共 14 类，各带专属规格词）生成 12 个"同款原型"，品牌、型号、基础价确定；
2. **平台差异系数**：

   | 平台 | 价格系数 | 销量系数 | 上架比例 |
   |------|---------|---------|---------|
   | 京东 | ×1.02 | ×0.85 | 90% |
   | 淘宝 | ×0.97 | ×1.15 | 100% |
   | 拼多多 | ×0.91 | ×1.35 | 85% |

   符合实际电商格局：拼多多最低价但口碑参差，京东偏贵但稳定；
3. **随机扰动**：价格 ±14%、销量 0.25~2.6 倍，店铺从 9 个店铺池抽取；
4. **确定性**：所有随机数以 `sha256(keyword|salt)` 播种，同关键词结果完全可复现。

因为三平台共享同一批原型，去重模块会真实地把它们合并成跨平台商品簇，价差与性价比排名得以真实计算。

## 5. 清洗规则

| 字段 | 规则 |
|------|------|
| 价格 | 剥离 `￥¥$元`、千分位、空白 → 取首个数字；无有效价（≤0）整条丢弃 |
| 原价 | 若 < 现价则视为无效并置空，避免折扣率失真 |
| 销量 | 支持 `1.2万+人付款` → 12000；纯数字直接取 |
| 评分 | 支持 `4.9分` / `店铺评分 4.5`；缺失时按销量反推 `4.3~4.9` 区间，避免 0 分污染排名 |
| 标题 | NFKC 全角转半角 → 剥离【】() 等括号 → 移除 20+ 个营销词（正品/包邮/百亿补贴/…）→ 压缩空白 |

## 6. 去重算法

```
for each product (按价格升序):
    sig = 型号签名(字母+数字)          # 如 "A9"
    if sig in model_index:  归入该簇
    elif 标题相似度 >= 0.62: 归入首个相似簇
    else: 新建簇

簇内 offers 按价格升序 → offers[0] 即该簇的最低价报价
```

相似度公式：

```
sim = max( Jaccard(字符token集合), SequenceMatcher(标题) × 0.92 )
```

## 7. 增量历史与趋势

每次运行把当轮所有报价写入 `data/history/<slug>.json`：

```json
{
  "keyword": "无线耳机",
  "snapshots": [
    { "date": "2026-12-29", "records": [ {"uid": "jd:1001", "price": 199.0}, ... ] },
    { "date": "2026-12-30", "records": [ ... ] }
  ]
}
```

- 同日重复运行覆盖当天快照；
- 保留最近 30 天；
- 趋势摘要：当前价、区间高低、均价、较首日涨跌%、方向（up/down/flat）、波动率（标准差/均值）。

## 8. 反爬与合规说明

工具内置的风控识别与降级机制用于保证**可运行性**，但使用者需自行确保：

- 遵守目标平台的服务条款与 `robots.txt`；
- 控制抓取频率（默认每平台请求间隔 ≥1.2s，可 `--delay` 调整）；
- 商用场景优先接入平台官方开放平台 / 联盟 API，替换对应适配器即可复用全部下游链路；
- 采集到的数据仅用于个人比价分析，不做二次分发。
