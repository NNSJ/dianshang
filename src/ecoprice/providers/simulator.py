"""离线确定性数据源。

当平台触发风控（无 Cookie / 无签名）时，用该模块按关键词生成**可复现**的模拟商品集。
它不是"假数据装饰"：模拟器围绕同一批"同款原型商品"在三个平台上生成不同报价，
因此去重聚类、跨平台价差、性价比排名等核心逻辑都能被真实地走通与验证。
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass

from ..models import Product

BRANDS = [
    "小米", "华为", "苹果", "联想", "戴尔", "三星", "索尼", "漫步者", "安克", "罗技",
    "海尔", "美的", "格力", "小米有品", "京造", "网易严选", "苏宁易购", "耐克", "阿迪达斯",
]

GRADES = ["标准版", "尊享版", "旗舰版", "青春版", "至尊版", "入门版", "专业版"]

SPECS = {
    "耳机": ["主动降噪", "空间音频", "长续航", "低延迟游戏", "Hi-Res认证", "骨传导"],
    "手机": ["5G全网通", "12GB+512GB", "骁龙旗舰芯片", "徕卡影像", "120Hz高刷"],
    "笔记本": ["RTX独显", "2.8K OLED", "16G+1T", "轻薄本", "游戏本"],
    "空调": ["一级能效", "变频冷暖", "自清洁", "静音送风", "大风量"],
    "冰箱": ["超薄嵌入", "零嵌设计", "双循环", "风冷无霜", "一级能效"],
    "洗衣机": ["洗烘一体", "除菌螨", "超薄嵌入", "直驱变频", "大筒速洗"],
    "扫地机器人": ["自动集尘", "激光导航", "自动拖布", "避障升级", "长续航"],
    "显示器": ["2K高刷", "IPS广色域", "曲面屏", "HDR600", "旋转升降"],
    "键盘": ["客制化", "三模连接", "热插拔轴体", "Gasket结构", "RGB背光"],
    "手表": ["血氧监测", "独立通话", "长续航", "NFC门禁", "双频GPS"],
    "咖啡机": ["意式半自动", "家用研磨一体", "奶泡功能", "智能温控", "静音萃取"],
    "水杯": ["316不锈钢", "保温12h", "便携提手", "大容量", "防漏设计"],
    "跑鞋": ["缓震回弹", "透气网面", "碳板", "轻量", "马帮配色"],
    "纸巾": ["原生木浆", "柔韧亲肤", "家庭装", "无芯卷筒", "整箱囤货"],
    "牛奶": ["整箱装", "高蛋白", "0蔗糖", "纯牛奶", "早餐奶"],
}

DEFAULT_SPECS = ["官方旗舰", "全国联保", "顺丰包邮", "限时直降", "满减赠送"]

# 真实平台标题普遍带营销前缀/后缀，这里模拟以验证清洗逻辑
NOISE_TITLES = [
    "【正品包邮】",
    "【百亿补贴】",
    "官方旗舰店 ",
    "【京东自营】",
    "限时直降 ",
    "新品上市 ",
]


@dataclass
class Archetype:
    """一个"同款原型商品"，跨平台共享同一份基础属性。"""

    name: str
    base_price: float
    tier: float


def _seed(keyword: str, salt: str = "") -> int:
    digest = hashlib.sha256(f"{keyword}|{salt}".encode("utf-8")).hexdigest()
    return int(digest[:12], 16)


def _detect_specs(keyword: str) -> list[str]:
    for key, specs in SPECS.items():
        if key in keyword:
            return specs
    return DEFAULT_SPECS


def build_archetypes(keyword: str, count: int = 12) -> list[Archetype]:
    """依据关键词构造商品原型集合（同关键词结果稳定一致）。"""
    rnd = random.Random(_seed(keyword, "archetype"))
    specs = _detect_specs(keyword)
    archetypes: list[Archetype] = []
    seen: set[str] = set()
    for idx in range(count):
        brand = BRANDS[(idx * 3 + rnd.randint(0, 2)) % len(BRANDS)]
        spec = specs[idx % len(specs)]
        grade = GRADES[rnd.randrange(len(GRADES))]
        model = f"{keyword[:8]} {spec} {grade} {chr(65 + idx % 6)}{rnd.randint(1, 9)}"
        # 约四成标题带营销噪声，用于验证清洗环节确实生效
        noise = NOISE_TITLES[rnd.randrange(len(NOISE_TITLES))] if rnd.random() < 0.45 else ""
        name = f"{noise}{brand} {model}" if noise else f"{brand} {model}"
        if name in seen:
            continue
        seen.add(name)
        tier = 0.55 + rnd.random() * 2.6
        archetypes.append(
            Archetype(name=name, base_price=round(69 * tier, 2), tier=tier)
        )
    return archetypes


SHOP_PREFIX = ["官方旗舰店", "自营专区", "专营店", "品牌直营", "工厂直供", "京东自营", "优选好店"]
SHOP_SUFFIX = ["数码专营店", "电器专卖店", "生活馆", "官方店", "优品店", "严选店"]


def _make_shops(keyword: str) -> list[tuple[str, float]]:
    rnd = random.Random(_seed(keyword, "shop"))
    shops: list[tuple[str, float]] = []
    for idx in range(9):
        prefix = SHOP_PREFIX[idx % len(SHOP_PREFIX)]
        suffix = SHOP_SUFFIX[rnd.randrange(len(SHOP_SUFFIX))]
        rating = round(rnd.uniform(4.3, 4.99), 1)
        shops.append((f"{prefix}{suffix}", rating))
    return shops


PLATFORM_FACTORS = {
    "jd": {"price": 1.02, "sales": 0.85, "count": 0.9},
    "taobao": {"price": 0.97, "sales": 1.15, "count": 1.0},
    "pdd": {"price": 0.91, "sales": 1.35, "count": 0.85},
}


def simulate_products(keyword: str, platform: str, limit: int = 20) -> list[Product]:
    """为指定平台生成关键词相关的商品列表（确定性）。"""
    archetypes = build_archetypes(keyword)
    shops = _make_shops(keyword)
    factor = PLATFORM_FACTORS.get(platform, PLATFORM_FACTORS["jd"])
    rnd = random.Random(_seed(keyword, platform))
    take = max(6, int(len(archetypes) * factor["count"]))
    picked = rnd.sample(archetypes, min(take, len(archetypes)))
    products: list[Product] = []
    for idx, arch in enumerate(picked):
        price = arch.base_price * factor["price"] * rnd.uniform(0.88, 1.14)
        price = round(max(9.9, price), 2)
        sales = int(max(12, (900 * arch.tier * factor["sales"] * rnd.uniform(0.25, 2.6))))
        shop, rating = shops[rnd.randrange(len(shops))]
        original = round(price * rnd.uniform(1.12, 1.75), 2)
        gid = hashlib.md5(f"{keyword}|{arch.name}".encode()).hexdigest()[:10]
        products.append(
            Product(
                platform=platform,
                product_id=f"{platform}-{gid}",
                title=arch.name,
                url=f"https://example-{platform}.com/item/{gid}",
                price=price,
                original_price=original,
                sales=sales,
                shop_name=shop,
                shop_rating=rating,
                review_count=int(sales * rnd.uniform(0.6, 2.4)),
                image=None,
                tags=["模拟数据"] if True else [],
                source="offline",
                raw={"keyword": keyword, "archetype": arch.name},
            )
        )
    products.sort(key=lambda p: p.price)
    return products[:limit]
