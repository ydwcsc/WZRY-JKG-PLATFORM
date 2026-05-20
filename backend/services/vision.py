import json
import base64
from openai import OpenAI
from config import settings

client = OpenAI(
    api_key=settings.vision_api_key,
    base_url=settings.vision_base_url,
)


def _to_base64_url(image_bytes: bytes) -> str:
    mime = "image/png" if image_bytes[:4] == b'\x89PNG' else "image/jpeg"
    b64 = base64.b64encode(image_bytes).decode("utf-8")
    return f"data:{mime};base64,{b64}"


async def scan_screenshot(image_bytes: bytes) -> dict:
    """轻量扫描单张截图（用于批量自动配对），返回 type + 英雄/昵称指纹"""
    prompt = """这是一张王者荣耀对局结算截图。请判断页面类型并提取所有可见的英雄名和玩家昵称。

仅返回以下 JSON（不要包含 markdown 代码块）：

{
  "type": "kda 或 damage 或 unknown",
  "heroes": ["英雄1", "英雄2", ...],
  "game_ids": ["昵称1", "昵称2", ...]
}

type 判断：
- "kda"   ：页面主要显示 击杀/死亡/助攻 数字
- "damage"：页面主要显示 英雄伤害、承受伤害、治疗量、金币 等详细数值
- "unknown"：无法判断

heroes：图中所有英雄名称，最多10个
game_ids：图中所有玩家昵称，最多10个"""

    response = client.chat.completions.create(
        model=settings.vision_model,
        messages=[{
            "role": "user",
            "content": [
                {"type": "text",      "text": prompt},
                {"type": "image_url", "image_url": {"url": _to_base64_url(image_bytes)}},
            ],
        }],
    )

    text = response.choices[0].message.content.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()

    try:
        return json.loads(text)
    except Exception:
        return {"type": "unknown", "heroes": [], "game_ids": []}


async def extract_game_data(kda_bytes: bytes, damage_bytes: bytes) -> dict:
    """
    发送两张截图给 Qwen-VL，提取全部 10 名玩家的数据。

    KDA 结语页（第一张）：
      - 页面分左、右两列，每列各 5 行
      - 每行从左到右依次为：段位标 → 头像 → 玩家昵称(game_id) → 英雄图标 → 英雄名称(hero) → K/D/A 数值 → 金币
      - 顶级/金牌/银牌/铜牌 识别框显示在头像下方

    详细数据页（第二张）：
      - 每行显示：英雄图标 → 英雄名称 → 玩家昵称 → 综合评分(score) → 英雄伤害 → 承伤 → 治疗 → 金币
      - 综合评分是一个数字（如 13.5、8.2），这是王者荣耀每局结算时系统给的评分
      - 两张图的玩家排列顺序可能不同，请通过匹配 game_id 来确定同一人

    注意：每行中 game_id 和 hero 必须配对正确，它们属于同一个玩家。
    """
    prompt = """这是两张王者荣耀对局结算截图。第一张是KDA结算页，第二张是详细数据页。

【最关键的要求】
返回一个包含全部 10 名玩家的平铺数组，每名玩家用 team 字段标记属于哪一队。
不要分成 team_a / team_b 两个独立数组。

【已知我方战队成员的游戏昵称（识别昵称时参考，用于自我纠错）】
- YG: 赤豸胤八, 奈茶的雪
- ZHX: 你干嘛
- AS: 3Ni+2Co, 难道我是蛆？
- FG: 白鲤诗曰
- KG: 八旬轮椅打野
- JY: TES.jackl0ve, 态度兑现承诺
- W: 钝角仙人掌

特别注意：
- 上述昵称中有容易读错的字符："豸"（不是"多"）、"胤"（不是"印"）、"曰"（不是"日"）
- "3Ni+2Co" 中的 "Ni" 是 N 大写 + i 小写，"Co" 是 C 大写 + o 小写
- "TES.jackl0ve" 中的 "l0ve" 是字母 l + 数字 0 + ve，不是 love
- 如果你读到的昵称和上述列表中的某个很接近（只有一两个字不同），请优先使用列表中的正确写法
- 这七个人在某一局中最多出现 5 人（不是每局全部 7 人都在）

【如何读取两列布局】
KDA页和详细数据页都分为左、右两列，每列各5行。
读取顺序：先读左列的全部5行（从上到下），再读右列的全部5行（从上到下）。
千万不要左右交替读取。请严格按照「读完一列再读另一列」的顺序。

【关于两张截图的重要区别——列顺序不同】
第一张（KDA页）每行从左到右：段位标 → 头像 → 【玩家昵称 → 英雄图标 → 英雄名称】 → K/D/A → 金币
  → 在这张图上，玩家昵称在前，英雄名称在后

第二张（详细数据页）每行从左到右：英雄图标 → 【英雄名称 → 玩家昵称】 → 评分 → 伤害 → 承伤 → 治疗 → 金币
  → 在这张图上，英雄名称在前，玩家昵称在后

关键规则：
- 每行中"玩家昵称"和"英雄名称"属于同一个人
- 两页的列顺序相反，请务必注意区分。在详细数据页上，英雄名称在左侧，玩家昵称在右侧
- 建议优先使用详细数据页来做配对，因为它的表格结构更清晰
- 逐行读取，不要跨行配对。每行的数据独立解析
- 综合评分(score) 会显示为"综合评分"旁边的数字（如 13.5），是数值类型，不要带"分"字
- 英雄名称和玩家昵称不会重复出现在不同行，请检查你不会把同一行读了两遍也没读漏任何一行

返回以下 JSON（不要包含任何 markdown 代码块）：

{
  "result": "win 或 loss",
  "players": [
    {
      "team": "a 或 b（标记这支队伍属于左列还是右列，仅作参考）",
      "game_id": "玩家昵称",
      "hero": "英雄名称",
      "mvp": false（始终填 false，不需要从图中识别MVP，MVP由后端根据评分自动计算），
      "rating": "完整的评价标签文字，如"金牌游走""金牌打野""银牌对抗路""铜牌发育路""顶级对抗路"等。没有则填 null。注意：这是显示在评分数字上方的彩色文字标签，如"金牌游走"表示该玩家获得了游走位的金牌评价。不是每局每个人都有。",
      "score": 综合评分数值（从详细数据页读取，如 12.5，没有则填 0），
      "kills": 击杀数,
      "deaths": 死亡数,
      "assists": 助攻数,
      "damage": 英雄伤害数值,
      "damage_taken": 承受伤害数值,
      "healing": 治疗量,
      "gold": 金币数
    }
  ]
}

规则：
- players 数组包含全部 10 人，不要遗漏
- 数值去掉逗号，返回纯整数；score 返回数值（如 12.5）
- mvp 与 rating 互不干扰：MVP 是单独的图标标识，金牌/银牌是另一种评价标签
- rating 只填 金牌/银牌/铜牌/顶级 之一，没有则填 null，不是每局每个人都有
- 看不到的字段填 0"""

    response = client.chat.completions.create(
        model=settings.vision_model,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": _to_base64_url(kda_bytes)}},
                    {"type": "image_url", "image_url": {"url": _to_base64_url(damage_bytes)}},
                ],
            }
        ],
    )

    text = response.choices[0].message.content.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()

    return json.loads(text)
