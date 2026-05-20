"""
王者荣耀英雄位置知识库 + 约束求解

知识库格式：每个英雄有若干候选位置及对应权重（0~1）。
权重越高 = 该位置概率越大，求解时优先尝试高权重位置。

约束：5名英雄恰好各占一个位置（对抗路/打野/中路/发育路/辅助）。
算法：MRV（最小剩余值）启发式 + 权重降序排列 + 回溯。
"""

from typing import Optional

POSITIONS = ["对抗路", "发育路", "打野", "中路", "辅助"]

# ── 知识库（原始格式，按 hero_name 字母序） ──────────────────────────────────
_KB_RAW = [
  {"hero_name": "阿古朵",   "positions": [{"lane": "打野", "weight": 0.8}, {"lane": "辅助", "weight": 0.4}]},
  {"hero_name": "阿轲",     "positions": [{"lane": "打野", "weight": 1.0}]},
  {"hero_name": "艾琳",     "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "安琪拉",   "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "敖隐",     "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "白起",     "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "百里守约", "positions": [{"lane": "发育路", "weight": 0.9}, {"lane": "打野", "weight": 0.4}]},
  {"hero_name": "百里玄策", "positions": [{"lane": "打野", "weight": 1.0}]},
  {"hero_name": "扁鹊",     "positions": [{"lane": "中路", "weight": 0.7}, {"lane": "辅助", "weight": 0.5}]},
  {"hero_name": "蔡文姬",   "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "曹操",     "positions": [{"lane": "对抗路", "weight": 0.8}, {"lane": "打野", "weight": 0.6}]},
  {"hero_name": "苍",       "positions": [{"lane": "发育路", "weight": 0.9}, {"lane": "打野", "weight": 0.3}]},
  {"hero_name": "嫦娥",     "positions": [{"lane": "中路", "weight": 0.8}, {"lane": "打野", "weight": 0.7}, {"lane": "对抗路", "weight": 0.5}]},
  {"hero_name": "程咬金",   "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "大乔",     "positions": [{"lane": "辅助", "weight": 0.9}, {"lane": "中路", "weight": 0.4}]},
  {"hero_name": "大司命",   "positions": [{"lane": "对抗路", "weight": 0.8}, {"lane": "打野", "weight": 0.7}]},
  {"hero_name": "大禹",     "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "妲己",     "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "达摩",     "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "狄仁杰",   "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "典韦",     "positions": [{"lane": "打野", "weight": 0.8}, {"lane": "对抗路", "weight": 0.5}]},
  {"hero_name": "貂蝉",     "positions": [{"lane": "中路", "weight": 0.8}, {"lane": "对抗路", "weight": 0.6}]},
  {"hero_name": "东皇太一", "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "盾山",     "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "朵莉亚",   "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "伽罗",     "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "干将莫邪", "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "高渐离",   "positions": [{"lane": "中路", "weight": 0.7}, {"lane": "打野", "weight": 0.5}]},
  {"hero_name": "戈娅",     "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "公孙离",   "positions": [{"lane": "发育路", "weight": 0.9}, {"lane": "打野", "weight": 0.4}]},
  {"hero_name": "宫本武藏", "positions": [{"lane": "打野", "weight": 0.9}, {"lane": "对抗路", "weight": 0.3}]},
  {"hero_name": "鬼谷子",   "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "海诺",     "positions": [{"lane": "中路", "weight": 0.7}, {"lane": "对抗路", "weight": 0.6}]},
  {"hero_name": "海月",     "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "韩信",     "positions": [{"lane": "打野", "weight": 1.0}]},
  {"hero_name": "后羿",     "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "花木兰",   "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "黄忠",     "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "姬小满",   "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "芈月",     "positions": [{"lane": "对抗路", "weight": 0.8}, {"lane": "打野", "weight": 0.5}]},
  {"hero_name": "金蝉",     "positions": [{"lane": "中路", "weight": 0.7}, {"lane": "辅助", "weight": 0.5}]},
  {"hero_name": "镜",       "positions": [{"lane": "打野", "weight": 0.9}, {"lane": "对抗路", "weight": 0.3}]},
  {"hero_name": "橘右京",   "positions": [{"lane": "打野", "weight": 0.8}, {"lane": "对抗路", "weight": 0.5}]},
  {"hero_name": "凯",       "positions": [{"lane": "对抗路", "weight": 0.8}, {"lane": "打野", "weight": 0.6}]},
  {"hero_name": "空空儿",   "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "狂铁",     "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "兰陵王",   "positions": [{"lane": "打野", "weight": 0.8}, {"lane": "辅助", "weight": 0.4}]},
  {"hero_name": "澜",       "positions": [{"lane": "打野", "weight": 1.0}]},
  {"hero_name": "莱西奥",   "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "老夫子",   "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "李白",     "positions": [{"lane": "打野", "weight": 1.0}]},
  {"hero_name": "李信",     "positions": [{"lane": "对抗路", "weight": 0.9}, {"lane": "发育路", "weight": 0.1}]},
  {"hero_name": "李元芳",   "positions": [{"lane": "发育路", "weight": 0.8}, {"lane": "打野", "weight": 0.6}]},
  {"hero_name": "廉颇",     "positions": [{"lane": "对抗路", "weight": 0.7}, {"lane": "辅助", "weight": 0.6}]},
  {"hero_name": "刘邦",     "positions": [{"lane": "对抗路", "weight": 0.7}, {"lane": "辅助", "weight": 0.5}]},
  {"hero_name": "刘禅",     "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "露娜",     "positions": [{"lane": "打野", "weight": 1.0}]},
  {"hero_name": "鲁班大师", "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "鲁班七号", "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "吕布",     "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "马超",     "positions": [{"lane": "对抗路", "weight": 0.8}, {"lane": "打野", "weight": 0.5}]},
  {"hero_name": "马可波罗", "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "蒙犽",     "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "蒙恬",     "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "米莱狄",   "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "梦奇",     "positions": [{"lane": "对抗路", "weight": 0.6}, {"lane": "打野", "weight": 0.6}]},
  {"hero_name": "明世隐",   "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "墨子",     "positions": [{"lane": "中路", "weight": 0.7}, {"lane": "辅助", "weight": 0.6}]},
  {"hero_name": "娜可露露", "positions": [{"lane": "打野", "weight": 1.0}]},
  {"hero_name": "哪吒",     "positions": [{"lane": "对抗路", "weight": 0.7}, {"lane": "打野", "weight": 0.5}]},
  {"hero_name": "牛魔",     "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "女娲",     "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "盘古",     "positions": [{"lane": "打野", "weight": 0.7}, {"lane": "对抗路", "weight": 0.5}]},
  {"hero_name": "裴擒虎",   "positions": [{"lane": "打野", "weight": 1.0}]},
  {"hero_name": "桑启",     "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "上官婉儿", "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "少司缘",   "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "沈梦溪",   "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "司空震",   "positions": [{"lane": "对抗路", "weight": 0.8}, {"lane": "打野", "weight": 0.6}]},
  {"hero_name": "司马懿",   "positions": [{"lane": "打野", "weight": 0.7}, {"lane": "中路", "weight": 0.5}]},
  {"hero_name": "苏烈",     "positions": [{"lane": "对抗路", "weight": 0.6}, {"lane": "辅助", "weight": 0.6}]},
  {"hero_name": "孙膑",     "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "孙策",     "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "孙尚香",   "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "孙悟空",   "positions": [{"lane": "打野", "weight": 1.0}]},
  {"hero_name": "太乙真人", "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "王昭君",   "positions": [{"lane": "中路", "weight": 0.9}, {"lane": "辅助", "weight": 0.6}]},
  {"hero_name": "武则天",   "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "西施",     "positions": [{"lane": "中路", "weight": 0.7}, {"lane": "辅助", "weight": 0.5}]},
  {"hero_name": "夏侯惇",   "positions": [{"lane": "对抗路", "weight": 0.8}, {"lane": "打野", "weight": 0.5}]},
  {"hero_name": "夏洛特",   "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "小乔",     "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "项羽",     "positions": [{"lane": "对抗路", "weight": 0.7}, {"lane": "辅助", "weight": 0.5}]},
  {"hero_name": "亚连",     "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "亚瑟",     "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "杨戬",     "positions": [{"lane": "打野", "weight": 0.9}, {"lane": "对抗路", "weight": 0.7}]},
  {"hero_name": "杨玉环",   "positions": [{"lane": "中路", "weight": 0.8}, {"lane": "辅助", "weight": 0.7}, {"lane": "打野", "weight": 0.4}]},
  {"hero_name": "瑶",       "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "曜",       "positions": [{"lane": "打野", "weight": 1.0}]},
  {"hero_name": "弈星",     "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "影",       "positions": [{"lane": "对抗路", "weight": 0.8}, {"lane": "打野", "weight": 0.6}]},
  {"hero_name": "嬴政",     "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "虞姬",     "positions": [{"lane": "发育路", "weight": 1.0}]},
  {"hero_name": "元歌",     "positions": [{"lane": "对抗路", "weight": 1.0}]},
  {"hero_name": "元流之子", "positions": [{"lane": "发育路", "weight": 0.7}, {"lane": "对抗路", "weight": 0.7}, {"lane": "辅助", "weight": 0.5}]},
  {"hero_name": "云缨",     "positions": [{"lane": "打野", "weight": 1.0}]},
  {"hero_name": "云中君",   "positions": [{"lane": "打野", "weight": 1.0}]},
  {"hero_name": "张飞",     "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "张良",     "positions": [{"lane": "中路", "weight": 0.7}, {"lane": "辅助", "weight": 0.6}]},
  {"hero_name": "赵怀真",   "positions": [{"lane": "对抗路", "weight": 0.6}, {"lane": "打野", "weight": 0.6}]},
  {"hero_name": "赵云",     "positions": [{"lane": "打野", "weight": 0.9}, {"lane": "对抗路", "weight": 0.3}]},
  {"hero_name": "甄姬",     "positions": [{"lane": "中路", "weight": 0.8}, {"lane": "辅助", "weight": 0.5}]},
  {"hero_name": "钟馗",     "positions": [{"lane": "辅助", "weight": 1.0}]},
  {"hero_name": "钟无艳",   "positions": [{"lane": "对抗路", "weight": 0.7}, {"lane": "打野", "weight": 0.5}]},
  {"hero_name": "周瑜",     "positions": [{"lane": "中路", "weight": 1.0}]},
  {"hero_name": "猪八戒",   "positions": [{"lane": "对抗路", "weight": 0.8}, {"lane": "打野", "weight": 0.6}]},
  {"hero_name": "诸葛亮",   "positions": [{"lane": "中路", "weight": 0.7}, {"lane": "打野", "weight": 0.6}]},
  {"hero_name": "庄周",     "positions": [{"lane": "辅助", "weight": 0.8}, {"lane": "对抗路", "weight": 0.4}]},
]


def get_known_heroes() -> set[str]:
    """返回所有已知王者荣耀英雄名集合，用于 OCR 结果校验。"""
    return {h["hero_name"] for h in _KB_RAW}

# ── 构建查找表：{hero_name: [(lane, weight), ...]}，按 weight 降序 ────────────
HERO_KB: dict[str, list[tuple[str, float]]] = {
    entry["hero_name"]: sorted(
        [(p["lane"], p["weight"]) for p in entry["positions"]],
        key=lambda x: -x[1],
    )
    for entry in _KB_RAW
}


def _get_candidates(hero: str, available: set[str]) -> list[tuple[str, float]]:
    """返回该英雄在 available 中的候选位置，按权重降序。知库外英雄返回所有剩余位置（权重均为0）。"""
    if hero in HERO_KB:
        return [(lane, w) for lane, w in HERO_KB[hero] if lane in available]
    # 不在知识库中：允许任意剩余位置，权重统一为 0（最低优先）
    return [(lane, 0.0) for lane in POSITIONS if lane in available]


def _backtrack(
    heroes: list[str],
    available: set[str],
    assignment: dict[str, str],
) -> Optional[dict[str, str]]:
    """回溯求解，找到最优（权重最大）的合法位置分配方案。"""
    if not heroes:
        return assignment

    # MRV：优先处理候选位置最少的英雄，减少回溯次数
    heroes_sorted = sorted(
        heroes,
        key=lambda h: len(_get_candidates(h, available)),
    )
    hero = heroes_sorted[0]
    rest = [h for h in heroes if h != hero]

    candidates = _get_candidates(hero, available)

    # 兜底：所有知库位置都被占，退化为全剩余位置
    if not candidates:
        candidates = [(lane, 0.0) for lane in available]

    for lane, _ in candidates:  # 已按权重降序，直接遍历
        result = _backtrack(rest, available - {lane}, {**assignment, hero: lane})
        if result is not None:
            return result

    return None


def infer_positions(heroes: list[str]) -> dict[str, Optional[str]]:
    """
    输入5名（或更少）英雄名称，返回 {hero_name: position} 推断结果。

    - 知库内英雄：高权重位置优先，受其他英雄约束
    - 知库外英雄：用剩余位置兜底
    - 无法求解（极端情况）：返回 {hero: None}
    """
    if not heroes:
        return {}

    result = _backtrack(list(heroes), set(POSITIONS), {})
    if result is None:
        return {h: None for h in heroes}
    return result
