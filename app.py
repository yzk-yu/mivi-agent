"""
美团本地生活 Agent - 完整版 v3
基于 OpenClaw Skill 规范 + DeepSeek API

新增功能：
- 时间感知：识别"今晚/明天下午/周末一天/半天"，生成对应时间段完整行程
- 时间轴编排：几点吃饭→几点活动→几点结束，检查时间链合法性
- 人数匹配：根据人数过滤合适包厢/场次
- 反问澄清：输入模糊时主动追问
- 菜单推荐：根据情绪状态推荐1-2道具体菜品
- 预约状态：实时空位+紧迫感提示+预约链接
- 预算拆解：餐厅X元+活动Y元=总Z元，省了W元
- 电影场次：推荐具体影片+场次时间+剩余座位
- KTV包厢：按人数匹配合适包厢类型

用法: python3 app.py
"""

import os
import json
import re
import requests
from datetime import datetime, timedelta

# ── 配置 ──────────────────────────────────────────────
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1/chat/completions"
MODEL = "deepseek-chat"
BEAM_WIDTH = 3

# ── 加载 Mock 数据（用绝对路径，让 skill 子目录也能导入）──
_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
with open(os.path.join(_DATA_DIR, "mock_restaurants.json"), "r", encoding="utf-8") as f:
    RESTAURANTS = json.load(f)

with open(os.path.join(_DATA_DIR, "mock_activities.json"), "r", encoding="utf-8") as f:
    ACTIVITIES = json.load(f)

# ── 时间段定义 ─────────────────────────────────────────
PERIOD_HOURS = {
    "morning":    (6, 10),
    "breakfast":  (6, 10),
    "lunch":      (11, 14),
    "afternoon":  (14, 17),
    "dinner":     (17, 21),
    "late_night": (21, 26),  # 26=次日2点
    "any":        (0, 26),
}

TIME_SLOTS = {
    "一天": ["breakfast", "lunch", "afternoon", "dinner"],
    "上午": ["breakfast", "morning", "lunch"],
    "下午": ["lunch", "afternoon"],
    "半天": ["lunch", "afternoon"],
    "晚上": ["dinner", "late_night"],
    "今晚": ["dinner", "late_night"],
    "夜宵": ["late_night"],
    "明天": ["lunch", "afternoon", "dinner"],
    "周末": ["breakfast", "lunch", "afternoon", "dinner"],
}


# ── DeepSeek 调用封装 ──────────────────────────────────
def call_deepseek(system_prompt: str, user_content: str, temperature: float = 0.3) -> str:
    headers = {
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content}
        ],
        "temperature": temperature
    }
    resp = requests.post(DEEPSEEK_BASE_URL, headers=headers, json=payload, timeout=30)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def parse_json_response(raw: str) -> dict:
    raw = raw.strip()
    raw = re.sub(r"^```json\s*", "", raw)
    raw = re.sub(r"^```\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    return json.loads(raw.strip())


# ── 时间工具 ──────────────────────────────────────────
def get_current_period() -> str:
    hour = datetime.now().hour
    if 6 <= hour < 10:   return "morning"
    if 10 <= hour < 14:  return "lunch"
    if 14 <= hour < 17:  return "afternoon"
    if 17 <= hour < 21:  return "dinner"
    return "late_night"


def parse_specific_date(user_text: str) -> str:
    """从用户输入识别具体日期，返回 YYYY-MM-DD 字符串，识别不到返回 None"""
    now = datetime.now()
    text = user_text

    # 模式 1：X月X号/日
    m = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]", text)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        # 推测年份：如果月份已经过去，假定是明年
        year = now.year
        try:
            dt = datetime(year, month, day)
            if dt.date() < now.date():
                dt = datetime(year + 1, month, day)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass

    # 模式 2：X/X 或 X-X
    m = re.search(r"(\d{1,2})\s*[/\-]\s*(\d{1,2})(?!\d)", text)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        # 如果第一个数 ≤12，认为是月/日；否则当作日/月
        try:
            month, day = (a, b) if a <= 12 else (b, a)
            year = now.year
            dt = datetime(year, month, day)
            if dt.date() < now.date():
                dt = datetime(year + 1, month, day)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass

    # 模式 3：明天 / 后天 / 大后天
    if "大后天" in text:
        return (now + timedelta(days=3)).strftime("%Y-%m-%d")
    if "后天" in text:
        return (now + timedelta(days=2)).strftime("%Y-%m-%d")
    if "明天" in text:
        return (now + timedelta(days=1)).strftime("%Y-%m-%d")
    if "今天" in text or "今晚" in text:
        return now.strftime("%Y-%m-%d")

    # 模式 4：本周/这周/下周 X
    weekday_map = {"一":0,"二":1,"三":2,"四":3,"五":4,"六":5,"日":6,"天":6}
    m = re.search(r"(本|这|下)?周([一二三四五六日天])", text)
    if m:
        when = m.group(1) or "本"
        target_wd = weekday_map[m.group(2)]
        today_wd = now.weekday()
        days_diff = (target_wd - today_wd) % 7
        if when == "下":
            days_diff += 7
        elif when in ("本","这") and days_diff == 0:
            # 今天就是这天
            return now.strftime("%Y-%m-%d")
        elif when in ("本","这") and days_diff < 0:
            days_diff += 7
        return (now + timedelta(days=days_diff)).strftime("%Y-%m-%d")

    # 模式 5：周末
    if "周末" in text:
        today_wd = now.weekday()
        days_to_sat = (5 - today_wd) % 7
        return (now + timedelta(days=days_to_sat or 7)).strftime("%Y-%m-%d")

    return None


def parse_time_scope(user_text: str) -> dict:
    """识别用户输入里的时间范围，返回时间段列表和起始时间"""
    now = datetime.now()
    current_hour = now.hour

    # 先尝试识别具体日期
    specific_date = parse_specific_date(user_text)

    for keyword, periods in TIME_SLOTS.items():
        if keyword in user_text:
            # 计算起始时间
            if keyword in ["今晚", "晚上"]:
                start_hour = max(current_hour, 18) if not specific_date or specific_date == now.strftime("%Y-%m-%d") else 18
                end_hour = 23
            elif keyword == "下午":
                start_hour = 13
                end_hour = 18
            elif keyword == "上午":
                start_hour = 9
                end_hour = 12
            elif keyword in ["一天", "周末"]:
                start_hour = 9
                end_hour = 22
            elif keyword == "半天":
                start_hour = 13
                end_hour = 18
            elif keyword == "明天":
                start_hour = 10
                end_hour = 21
            else:
                start_hour = max(current_hour, 18)
                end_hour = 23
            result = {
                "scope": keyword,
                "periods": periods,
                "start_hour": start_hour,
                "end_hour": end_hour,
                "is_full_day": keyword in ["一天", "周末"],
                "duration_hours": end_hour - start_hour
            }
            if specific_date:
                result["specific_date"] = specific_date
            return result

    # 若仅有日期但无时段关键词，默认晚上
    if specific_date:
        return {
            "scope": specific_date,
            "periods": ["dinner", "evening", "late_night"],
            "start_hour": 18,
            "end_hour": 23,
            "is_full_day": False,
            "duration_hours": 5,
            "specific_date": specific_date,
        }

    # 默认今晚
    return {
        "scope": "今晚",
        "periods": ["dinner", "late_night"],
        "start_hour": max(current_hour, 18),
        "end_hour": 23,
        "is_full_day": False,
        "duration_hours": max(23 - max(current_hour, 18), 3),
        "specific_date": now.strftime("%Y-%m-%d"),
    }


def is_open_at(item: dict, hour: int) -> bool:
    """检查商家在指定小时是否营业"""
    last = item.get("last_order_hour", 23)
    open_str = item.get("open_hours", "09:00-22:00")
    try:
        open_h = int(open_str.split("-")[0].split(":")[0])
        if last < 6:  # 跨夜
            return hour >= open_h or hour <= last
        return open_h <= hour <= last
    except:
        return True


# ════════════════════════════════════════════════════════
# Skill 0: 反问澄清（新增）
# ════════════════════════════════════════════════════════
def needs_clarification(user_text: str, context: dict = None) -> tuple:
    """
    判断用户输入是否过于模糊，需要追问。
    context: 上一轮追问积累的信息
    返回 (需要追问, 追问内容)
    """
    # 如果有上下文，先把上下文信息合并进来判断是否已足够
    if context:
        merged = {**context}
        # 从当前输入提取新信息
        persons_match = re.search(r"(\d+)\s*个?人", user_text)
        if persons_match:
            merged["persons"] = int(persons_match.group(1))
        if any(w in user_text for w in ["今晚", "晚上", "下午", "明天", "周末", "半天"]):
            merged["time"] = True
        if any(w in user_text for w in ["玩", "吃饭", "聊天", "热闹", "安静", "约会"]):
            merged["scene"] = True
        # 已有人数+场景+时间，足够了
        if merged.get("persons") and merged.get("scene"):
            return False, ""
        # 还缺场景
        if merged.get("persons") and not merged.get("scene"):
            n = merged["persons"]
            return True, f"小主，{n}个人是想吃完顺便玩一玩，还是纯吃饭就好？今晚安排还是别的时段呀？"

    vague_patterns = [
        (r"^(随便|都行|无所谓|你定|随意)$", "好嘞，那觅给小主多挑几样～先告诉我几位用餐？预算想控制在多少？"),
        (r"^(吃饭|吃点东西)$", "小主一个人吃，还是有朋友/家人一起？大概想吃个什么价位？"),
    ]
    for pattern, question in vague_patterns:
        if re.match(pattern, user_text.strip()):
            return True, question

    # 有人数但没场景且输入很短
    persons_match = re.search(r"(\d+)\s*个?人", user_text)
    scene_words = ["玩", "吃饭", "聊天", "热闹", "安静", "约会", "庆祝", "喝酒",
                   "唱歌", "看电影", "逛", "累", "朋友", "家人", "聚餐", "嗨"]
    has_scene = any(w in user_text for w in scene_words)
    if persons_match and not has_scene and len(user_text) < 8:
        n = int(persons_match.group(1))
        return True, f"小主，{n}个人是想吃完顺便玩一玩，还是纯吃饭就好？今晚安排还是别的时段呀？"

    return False, ""


# ════════════════════════════════════════════════════════
# Skill 1: 情绪与场景深度分析（升级版）
# ════════════════════════════════════════════════════════
def emotion_context_skill(user_text: str) -> dict:
    print("  [Skill 1] 情绪与场景分析...")

    system = """你是专业的情绪与场景分析器。根据用户输入，输出以下 JSON，只输出 JSON，不要任何解释或代码块。

{
  "fatigue": 0到1（越高越疲惫），
  "budget_tight": 0到1（越高越在意省钱），
  "in_hurry": 0到1（越高越赶时间），
  "social": 0到1（越高社交需求越强），
  "comfort_need": 0到1（越高越需要舒适放松），
  "mood": "tired"/"happy"/"stressed"/"celebratory"/"romantic"/"social"/"normal",
  "social_mode": "solo"/"duo"/"group",
  "persons": 推断的人数（整数，solo=1，duo=2，group默认4，有明确数字用数字），
  "estimated_budget": 人均预算上限（整数），
  "time_scope": "今晚"/"下午"/"一天"/"周末"/"明天"/"半天"（根据输入推断，默认今晚）,
  "preferred_categories": [],
  "preferred_activity_types": 用户明确提到想要的活动品类数组（重要：必须照用户原话字面填，不要换近义词；没提到就给空数组）,
  "context_summary": "一句话总结，有温度感"
}

⚠️ preferred_activity_types 字段的填写规则（这个字段错了用户会很不爽，请严格遵守）：
- 用户说看演唱会 → ["演唱会"]（绝对不要换成 KTV 或 Live House 或音乐）
- 用户说看话剧 → ["话剧"]
- 用户说看电影 → ["电影"]
- 用户说唱 KTV 或唱歌 → ["KTV"]
- 用户说玩剧本杀 → ["剧本杀"]（不要换成密室）
- 用户说玩密室 → ["密室"]（不要换成剧本杀）
- 用户说看 Live House 或听 live → ["Live House"]
- 用户说看脱口秀 → ["脱口秀"]
- 用户说玩卡丁车 → ["卡丁车"]
- 用户说玩蹦床 → ["蹦床"]
- 用户没明确提到想要什么活动 → []（空数组，不要硬猜）

关键区分：
- 朋友来了想热闹 → mood=social, social=0.85, social_mode=group, persons=4
- 升职了想庆祝 → mood=celebratory, comfort_need=0.8, budget_tight=0.05, estimated_budget=200
- 好累随便吃 → mood=tired, fatigue=0.8, comfort_need=0.7
- 约会 → mood=romantic, social_mode=duo, persons=2
- 周末带家人 → mood=social, social_mode=group, persons=5, time_scope=周末
- 下午有空 → time_scope=下午
- 看演唱会 → preferred_activity_types=["演唱会"], comfort_need=0.5
- 6月6号看演唱会 → preferred_activity_types=["演唱会"]"""

    result_str = call_deepseek(system, user_text)
    result = parse_json_response(result_str)

    defaults = {
        "fatigue": 0.3, "budget_tight": 0.3, "in_hurry": 0.2,
        "social": 0.2, "comfort_need": 0.4, "mood": "normal",
        "social_mode": "solo", "persons": 1, "estimated_budget": 150,
        "time_scope": "今晚", "preferred_categories": [],
        "preferred_activity_types": [], "context_summary": "正常状态"
    }
    for k, v in defaults.items():
        result.setdefault(k, v)

    return result


# ════════════════════════════════════════════════════════
# Skill 2: 五维策略权重生成
# ════════════════════════════════════════════════════════
def strategy_weight_skill(emotion: dict, adjustment: str = None) -> dict:
    print("  [Skill 2] 生成策略权重...")

    fatigue      = emotion.get("fatigue", 0.3)
    budget_tight = emotion.get("budget_tight", 0.3)
    in_hurry     = emotion.get("in_hurry", 0.2)
    social       = emotion.get("social", 0.2)
    comfort_need = emotion.get("comfort_need", 0.4)
    mood         = emotion.get("mood", "normal")

    # Mood 强制覆盖权重
    if mood == "celebratory":
        weights = {"price": 0.08, "distance": 0.12, "time": 0.08, "comfort": 0.42, "social": 0.30}
    elif mood == "social":
        weights = {"price": 0.12, "distance": 0.15, "time": 0.08, "comfort": 0.28, "social": 0.37}
    elif mood == "romantic":
        weights = {"price": 0.10, "distance": 0.15, "time": 0.08, "comfort": 0.42, "social": 0.25}
    elif mood == "tired":
        weights = {"price": 0.20, "distance": 0.38, "time": 0.22, "comfort": 0.15, "social": 0.05}
    elif mood == "stressed":
        weights = {"price": 0.15, "distance": 0.20, "time": 0.10, "comfort": 0.40, "social": 0.15}
    else:
        weights = {
            "price":    round(0.10 + budget_tight * 0.35, 3),
            "distance": round(0.10 + fatigue * 0.30, 3),
            "time":     round(0.05 + in_hurry * 0.30, 3),
            "comfort":  round(0.10 + comfort_need * 0.25, 3),
            "social":   round(0.05 + social * 0.25, 3),
        }

    # 微调指令
    ADJUSTMENT_MAP = {
        "更省钱": {"price": +0.15}, "更近": {"distance": +0.15},
        "更近一点": {"distance": +0.15}, "更轻松": {"comfort": +0.15},
        "更热闹": {"social": +0.15}, "更快结束": {"time": +0.15},
    }
    if adjustment:
        for keyword, delta in ADJUSTMENT_MAP.items():
            if keyword in adjustment:
                for dim, val in delta.items():
                    weights[dim] = min(weights[dim] + val, 0.60)
                break

    total = sum(weights.values())
    weights = {k: round(v / total, 4) for k, v in weights.items()}
    return weights


# ════════════════════════════════════════════════════════
# 评分工具
# ════════════════════════════════════════════════════════
def score_item(item: dict, weights: dict, max_vals: dict, fatigue: float) -> float:
    price_score = 1 - item.get("price_per_person", 0) / max(max_vals["price"], 1)
    dist_ratio = item.get("distance_meters", 0) / max(max_vals["distance"], 1)
    penalty_exp = 1.0 + fatigue * 2.0
    distance_score = (1 - dist_ratio) ** penalty_exp
    wait_key = "wait_minutes" if "wait_minutes" in item else "duration_minutes"
    time_score = 1 - item.get(wait_key, 0) / max(max_vals["time"], 1)
    comfort_score = item.get("comfort_score", 0.5)
    social_score = item.get("social_score", 0.5)
    return round(
        price_score * weights["price"]
        + distance_score * weights["distance"]
        + time_score * weights["time"]
        + comfort_score * weights["comfort"]
        + social_score * weights["social"], 4
    )


def compute_max_vals(items: list) -> dict:
    return {
        "price": max((i.get("price_per_person", 0) for i in items), default=1),
        "distance": max((i.get("distance_meters", 0) for i in items), default=1),
        "time": max((i.get("wait_minutes", i.get("duration_minutes", 0)) for i in items), default=1),
    }


# ════════════════════════════════════════════════════════
# Skill 3: 束搜索匹配（升级版：时间/人数/预约/场次感知）
# ════════════════════════════════════════════════════════
def matching_plan_skill(weights: dict, emotion: dict, time_info: dict, adjustment: str = None) -> dict:
    print("  [Skill 3] 束搜索匹配餐厅+活动组合...")

    fatigue     = emotion.get("fatigue", 0.3)
    max_budget  = emotion.get("estimated_budget", 150)
    social_mode = emotion.get("social_mode", "solo")
    prefer_cats = emotion.get("preferred_categories", [])
    prefer_acts = emotion.get("preferred_activity_types", [])
    excluded_cats = set(emotion.get("excluded_categories", []) or [])
    excluded_tags = set(emotion.get("excluded_tags", []) or [])
    mood        = emotion.get("mood", "normal")
    persons     = emotion.get("persons", 1)
    start_hour  = time_info.get("start_hour", 18)
    periods     = time_info.get("periods", ["dinner"])

    def _violates_exclude(item):
        """检查 item 是否触碰黑名单（品类或标签包含关键词）"""
        if item.get("category") in excluded_cats:
            return True
        if excluded_tags:
            tags_str = " ".join(item.get("tags", []) or [])
            menu_names = " ".join(m.get("name", "") for m in item.get("menu", []) or [])
            haystack = tags_str + " " + menu_names + " " + item.get("name", "")
            if any(kw in haystack for kw in excluded_tags):
                return True
        return False

    # ── 第一层：硬过滤 ──────────────────────────────────
    def filter_restaurants(items):
        result = [r for r in items
                  if r["price_per_person"] <= max_budget
                  and r.get("min_persons", 1) <= persons <= r.get("max_persons", 99)
                  and is_open_at(r, start_hour)
                  and any(p in r.get("suitable_periods", ["dinner"]) for p in periods)
                  and not _violates_exclude(r)]
        # romantic场景：过滤等位太久(>15min)或social_score太高(>0.9)的餐厅
        if mood == "romantic":
            filtered = [r for r in result if r.get("wait_minutes", 0) <= 20 and r.get("social_score", 0.5) <= 0.88]
            if filtered:
                result = filtered
        if prefer_cats:
            preferred = [r for r in result if r["category"] in prefer_cats]
            if preferred:
                result = preferred
        if result:
            return result
        # 兜底：放宽人数/时段，但仍尊重 budget 和黑名单
        fallback = [r for r in items
                    if r["price_per_person"] <= max_budget
                    and not _violates_exclude(r)]
        return fallback if fallback else [r for r in items if r["price_per_person"] <= max_budget]

    def filter_activities(items):
        # 人数过滤
        result = [a for a in items
                  if a.get("min_persons", 1) <= persons <= a.get("max_persons", 99)
                  and is_open_at(a, start_hour + 2)
                  and any(p in a.get("suitable_periods", ["any"]) or p == "any"
                          for p in periods + ["any"])]
        # 社交过滤
        if social_mode == "solo":
            result = [a for a in result if a["social_score"] < 0.85] or result
        elif social_mode == "group":
            result = [a for a in result if a["social_score"] >= 0.5] or result

        # 预算过滤
        result = [a for a in result if a["price_per_person"] <= max_budget * 1.2] or result

        if prefer_acts:
            # 用"相关品类映射"扩展用户偏好，让三方案有差异
            related_map = {
                '演唱会': ['演唱会', 'Live House', '话剧', '脱口秀', '电影'],
                'Live House': ['Live House', '演唱会', '脱口秀', '酒吧', '夜宵小酒'],
                '话剧': ['话剧', '演唱会', 'Live House', '电影', '脱口秀'],
                '电影': ['电影', '话剧', 'Live House', '脱口秀'],
                '脱口秀': ['脱口秀', 'Live House', '话剧', '电影'],
                '密室': ['密室', '剧本杀', '真人CS', 'VR'],
                '剧本杀': ['剧本杀', '密室', '桌游', '真人CS'],
                'KTV': ['KTV', '酒吧', '夜宵小酒', 'Live House'],
                '按摩养生': ['按摩养生', '足浴', 'SPA', '桑拿'],
                '足浴': ['足浴', '按摩养生', 'SPA', '桑拿'],
            }
            expanded = set(prefer_acts)
            for pa in prefer_acts:
                expanded.update(related_map.get(pa, []))
            preferred = [a for a in result if a["category"] in expanded]
            if preferred:
                result = preferred
        return result if result else items

    excluded_rest_ids = set(emotion.get("_excluded_restaurant_ids", []) or [])
    excluded_act_ids = set(emotion.get("_excluded_activity_ids", []) or [])
    excluded_rest_cats = set(emotion.get("_excluded_restaurant_cats", []) or [])
    excluded_act_cats = set(emotion.get("_excluded_activity_cats", []) or [])

    filtered_restaurants = filter_restaurants(RESTAURANTS)
    filtered_activities  = filter_activities(ACTIVITIES)

    # 排除已用过的 id 和 category（保留兜底：踢完了至少剩 1 个）
    if excluded_rest_ids:
        remain = [r for r in filtered_restaurants if r["id"] not in excluded_rest_ids]
        if remain:
            filtered_restaurants = remain
    if excluded_rest_cats:
        remain = [r for r in filtered_restaurants if r.get("category") not in excluded_rest_cats]
        if remain:
            filtered_restaurants = remain
    if excluded_act_ids:
        remain = [a for a in filtered_activities if a["id"] not in excluded_act_ids]
        if remain:
            filtered_activities = remain
    if excluded_act_cats:
        remain = [a for a in filtered_activities if a.get("category") not in excluded_act_cats]
        if remain:
            filtered_activities = remain

    # ── 第二层：加权评分 + mood 加成 ────────────────────
    rest_max = compute_max_vals(filtered_restaurants)
    act_max  = compute_max_vals(filtered_activities)

    def score_rest(r):
        base = score_item(r, weights, rest_max, fatigue)
        if mood in ("celebratory", "romantic"):
            base += r.get("comfort_score", 0.5) * 0.15 + (r.get("rating", 4.0) - 4.0) * 0.10
        elif mood == "social":
            base += r.get("social_score", 0.5) * 0.12
        elif mood == "tired":
            base += max(0, 1 - r.get("distance_meters", 0) / 500) * 0.10
        # suitable_moods 加成
        if mood in r.get("suitable_moods", []):
            base += 0.05
        return base

    def score_act(a):
        base = score_item(a, weights, act_max, fatigue)
        if mood == "celebratory":
            base += a.get("social_score", 0.5) * 0.12 + (a.get("rating", 4.0) - 4.0) * 0.08
        elif mood == "social":
            base += a.get("social_score", 0.5) * 0.15
        elif mood == "tired":
            base += a.get("comfort_score", 0.5) * 0.15
        elif mood == "romantic":
            base += a.get("comfort_score", 0.5) * 0.10
        if mood in a.get("suitable_moods", []):
            base += 0.05
        return base

    scored_restaurants = sorted(
        [{"item": r, "score": score_rest(r)} for r in filtered_restaurants],
        key=lambda x: x["score"], reverse=True
    )
    scored_activities = sorted(
        [{"item": a, "score": score_act(a)} for a in filtered_activities],
        key=lambda x: x["score"], reverse=True
    )

    top_restaurants = scored_restaurants[:6]
    top_activities  = scored_activities[:6]

    # 强制保留：如果用户明确想要的品类没在 top 里，把每个偏好品类的最高分挤进来
    if prefer_acts:
        existing_cats = {e["item"].get("category") for e in top_activities}
        for pa in prefer_acts:
            if pa not in existing_cats:
                # 找最高分的该品类活动塞进 top
                for entry in scored_activities:
                    if entry["item"].get("category") == pa:
                        top_activities.append(entry)
                        existing_cats.add(pa)
                        break

    # ── 第三层：束搜索组合 ──────────────────────────────
    beams = [{"items": [], "total_score": 0.0, "total_price": 0, "total_distance": 0}]

    # "出行型"活动允许更远，因为这类一般定义就是要专程去的
    far_categories = {"演唱会", "话剧", "Live House", "卡丁车", "蹦床", "真人CS", "滑冰", "露营", "夜游", "攀岩"}

    for pool in [top_restaurants, top_activities]:
        candidates = []
        for beam in beams:
            for entry in pool:
                item = entry["item"]
                new_price    = beam["total_price"] + item["price_per_person"]
                new_distance = beam["total_distance"] + item["distance_meters"]
                # 价格上限
                if new_price > max_budget * 2.5:
                    continue
                # 距离上限：演唱会/话剧等"出行型"活动放宽到 10km
                distance_limit = 10000 if item.get("category") in far_categories else 5000
                if new_distance > distance_limit:
                    continue
                # 强偏好加分：如果是 activity 池且当前 item 是用户明确想要的品类，给一个"必赢"加分
                bonus = 0
                if pool is top_activities and prefer_acts and item.get("category") in prefer_acts:
                    bonus = 1.0  # 比常规评分 0.3-0.9 大得多，确保用户偏好品类胜出
                candidates.append({
                    "items":          beam["items"] + [item],
                    "total_score":    round(beam["total_score"] + entry["score"] + bonus, 4),
                    "total_price":    new_price,
                    "total_distance": new_distance,
                })
        if candidates:
            candidates.sort(key=lambda x: x["total_score"], reverse=True)
            beams = candidates[:BEAM_WIDTH]

    if not beams or not beams[0]["items"]:
        best = scored_restaurants[0]["item"]
        return {
            "restaurant": best, "activity": None,
            "total_price": best["price_per_person"],
            "total_distance": best["distance_meters"],
            "combo_score": scored_restaurants[0]["score"],
            "alt_restaurants": [s["item"] for s in scored_restaurants[1:6]],
            "alt_activities":  [s["item"] for s in scored_activities[:5] if not scored_activities or s["item"]["id"] != (scored_activities[0]["item"]["id"] if scored_activities else "")][:5],
        }

    best = beams[0]
    restaurant = best["items"][0] if len(best["items"]) > 0 else None
    activity   = best["items"][1] if len(best["items"]) > 1 else None

    # 保底活动
    if not activity and scored_activities:
        activity = scored_activities[0]["item"]

    # ── 匹配菜单推荐 ────────────────────────────────────
    recommended_dishes = []
    if restaurant and restaurant.get("menu"):
        for dish in restaurant["menu"]:
            if mood in dish.get("recommended_for", []) or "normal" in dish.get("recommended_for", []):
                recommended_dishes.append(dish)
                if len(recommended_dishes) >= 2:
                    break
        if not recommended_dishes:
            recommended_dishes = restaurant["menu"][:2]

    # ── 匹配电影/KTV/密室具体场次 ───────────────────────
    activity_detail = {}
    if activity:
        cat = activity.get("category", "")
        if cat == "电影" and activity.get("now_showing"):
            # 推荐适合mood的电影
            suitable = [m for m in activity["now_showing"]
                        if mood in m.get("recommended_for", [])]
            movie = suitable[0] if suitable else activity["now_showing"][0]
            # 找最近的场次
            session = movie["sessions"][0] if movie.get("sessions") else None
            activity_detail = {
                "type": "movie",
                "movie_title": movie["title"],
                "movie_genre": movie["genre"],
                "movie_rating": movie["rating"],
                "session_time": session["time"] if session else "待定",
                "seats_left": session["seats_left"] if session else 0,
                "ticket_price": session["price"] if session else activity["price_per_person"],
                "urgency": "⚠️ 剩余座位紧张！" if session and session["seats_left"] < 15 else "",
            }
        elif cat == "KTV" and activity.get("rooms"):
            # 按人数匹配包厢
            suitable_rooms = [r for r in activity["rooms"]
                              if r["available"] > 0 and
                              int(r["capacity"].split("-")[0]) <= persons <= int(r["capacity"].split("-")[1].replace("人", ""))]
            room = suitable_rooms[0] if suitable_rooms else None
            activity_detail = {
                "type": "ktv",
                "room": room,
                "urgency": "⚠️ 该包厢仅剩1间！" if room and room["available"] == 1 else "",
            }
        elif cat == "密室" and activity.get("themes"):
            suitable = [t for t in activity["themes"]
                        if t["available"] and t["min_persons"] <= persons <= t["max_persons"]]
            theme = suitable[0] if suitable else None
            activity_detail = {
                "type": "escape",
                "theme": theme,
            }
        elif cat == "剧本杀" and activity.get("scripts"):
            suitable = [s for s in activity["scripts"]
                        if s["available"] and s["min_persons"] <= persons <= s["max_persons"]]
            script = suitable[0] if suitable else None
            activity_detail = {
                "type": "larp",
                "script": script,
            }

    # ── 时间轴编排 ──────────────────────────────────────
    timeline = build_timeline(restaurant, activity, time_info, persons)

    # 瘦身：只附带"目标日期"的 schedule（不然 90 天数据每个活动都带太大）
    target_date = time_info.get("specific_date")
    def slim_schedule(item):
        if not item: return item
        sched = item.get("schedule")
        if sched and target_date:
            slim = dict(item)
            day_sched = sched.get(target_date, [])
            slim["schedule"] = {target_date: day_sched}
            return slim
        elif sched:
            slim = dict(item)
            del slim["schedule"]
            return slim
        return item

    activity_slim = slim_schedule(activity)
    alt_activities_slim = [slim_schedule(s["item"]) for s in scored_activities[1:6]]

    return {
        "restaurant":         restaurant,
        "activity":           activity_slim,
        "activity_detail":    activity_detail,
        "recommended_dishes": recommended_dishes,
        "timeline":           timeline,
        "total_price":        best["total_price"],
        "total_distance":     best["total_distance"],
        "combo_score":        best["total_score"],
        "alt_restaurants":    [s["item"] for s in scored_restaurants[1:6]],
        "alt_activities":     alt_activities_slim,
    }


def build_timeline(restaurant: dict, activity: dict, time_info: dict, persons: int) -> list:
    """构建时间轴，返回有序的行程节点列表"""
    if not restaurant:
        return []

    start = time_info.get("start_hour", 18)
    walk_rest = max(1, round(restaurant.get("distance_meters", 0) / 80))
    eat_duration = 45 + min(restaurant.get("wait_minutes", 10), 30)

    timeline = []
    current = start

    # 出发
    timeline.append({"time": f"{current:02d}:00", "action": "出发", "desc": f"步行约{walk_rest}分钟前往{restaurant['name']}"})
    current_min = current * 60 + walk_rest

    # 到达餐厅
    arr_h, arr_m = divmod(current_min, 60)
    timeline.append({"time": f"{arr_h:02d}:{arr_m:02d}", "action": f"到达 {restaurant['name']}", "desc": f"等位约{restaurant.get('wait_minutes',5)}分钟，人均{restaurant['price_per_person']}元"})

    # 用餐结束
    current_min += eat_duration
    end_h, end_m = divmod(current_min, 60)
    timeline.append({"time": f"{end_h:02d}:{end_m:02d}", "action": "用餐完毕", "desc": "准备前往下一站"})

    if activity:
        walk_act = max(1, round(activity.get("distance_meters", 0) / 80))
        act_duration = activity.get("duration_minutes", 90)

        # 前往活动
        current_min += walk_act
        go_h, go_m = divmod(current_min, 60)
        timeline.append({"time": f"{go_h:02d}:{go_m:02d}", "action": f"到达 {activity['name']}", "desc": f"步行{walk_act}分钟，人均{activity['price_per_person']}元"})

        # 活动结束
        current_min += act_duration
        fin_h, fin_m = divmod(current_min, 60)
        if fin_h >= 24:
            fin_h -= 24
            timeline.append({"time": f"次日{fin_h:02d}:{fin_m:02d}", "action": "完美收工", "desc": "今晚安排结束，回家路上注意安全 🌙"})
        else:
            timeline.append({"time": f"{fin_h:02d}:{fin_m:02d}", "action": "完美收工", "desc": "今晚安排结束 🌙"})

    return timeline


# ════════════════════════════════════════════════════════
# 三方案生成器（最佳/省钱/轻松）
# ════════════════════════════════════════════════════════
def generate_three_plans(emotion: dict, time_info: dict, preferences: dict = None) -> list:
    """
    生成3个不同策略的方案：最佳体验/最省钱/最轻松
    每个方案用不同的权重偏向
    """
    print("  [Skill 3+] 生成三方案对比...")

    mood = emotion.get("mood", "normal")
    persons = emotion.get("persons", 1)
    max_budget = emotion.get("estimated_budget", 150)

    # 应用用户偏好到emotion
    if preferences:
        # 口味：不辣 → 排除川菜/烤鱼等明显辣口品类
        excluded_cats = set(emotion.get("excluded_categories", []))
        excluded_tags = set(emotion.get("excluded_tags", []))

        spice = preferences.get("spice", "")
        if spice == "不辣":
            excluded_cats.update(["川菜"])
            excluded_tags.update(["辣", "麻辣", "重辣"])
        elif spice == "辣":
            # 倾向：把川菜/烤鱼往 preferred 里塞，但不强制
            pc = emotion.get("preferred_categories") or []
            if "川菜" not in pc:
                emotion["preferred_categories"] = pc + ["川菜"]

        # 预算
        if preferences.get("budget") == "省钱优先":
            emotion["budget_tight"] = max(emotion.get("budget_tight", 0.3), 0.7)
        elif preferences.get("budget") == "品质优先":
            emotion["budget_tight"] = min(emotion.get("budget_tight", 0.3), 0.15)
            emotion["comfort_need"] = max(emotion.get("comfort_need", 0.4), 0.7)

        # 氛围
        style = preferences.get("style", "")
        if style == "安静":
            emotion["social"] = min(emotion.get("social", 0.5), 0.3)
        elif style == "热闹":
            emotion["social"] = max(emotion.get("social", 0.5), 0.75)
        elif style == "仪式感":
            emotion["comfort_need"] = max(emotion.get("comfort_need", 0.4), 0.75)
            emotion["budget_tight"] = min(emotion.get("budget_tight", 0.3), 0.15)

        # 忌口：把对应品类/标签加入排除列表
        avoid = preferences.get("avoid", []) or []
        AVOID_MAP = {
            "不吃辣":   {"cats": ["川菜"], "tags": ["辣", "麻辣", "重辣"]},
            "不吃海鲜": {"cats": [], "tags": ["海鲜", "鱼", "虾", "蟹", "贝"]},
            "素食":     {"cats": ["川菜", "火锅", "烤鱼", "韩餐"], "tags": ["肉", "牛", "猪", "鸡", "鱼"]},
            "不吃猪肉": {"cats": [], "tags": ["猪", "腊肠", "叉烧", "排骨", "煲仔饭"]},
        }
        for item in avoid:
            rule = AVOID_MAP.get(item)
            if rule:
                excluded_cats.update(rule["cats"])
                excluded_tags.update(rule["tags"])

        if excluded_cats:
            emotion["excluded_categories"] = list(excluded_cats)
        if excluded_tags:
            emotion["excluded_tags"] = list(excluded_tags)

        # 素食偏好：直接限定品类
        if "素食" in avoid:
            emotion["preferred_categories"] = ["素食", "轻食", "粥品", "面食"]

    # 三种策略权重
    strategies = [
        {
            "name": "最佳体验",
            "emoji": "⭐",
            "desc": "综合评分最高，品质与体验并重",
            "color": "#FF6900",
            "weights": None,  # 用原始mood权重
        },
        {
            "name": "最省钱",
            "emoji": "💰",
            "desc": "花最少的钱，享受最大的满足",
            "color": "#22C55E",
            "weights": {"price": 0.45, "distance": 0.20, "time": 0.15, "comfort": 0.10, "social": 0.10},
        },
        {
            "name": "最轻松",
            "emoji": "😌",
            "desc": "距离最近、等待最短、最舒适",
            "color": "#8B5CF6",
            "weights": {"price": 0.10, "distance": 0.35, "time": 0.25, "comfort": 0.25, "social": 0.05},
        },
    ]

    plans = []
    used_restaurant_ids = set()
    used_activity_ids = set()
    used_restaurant_cats = set()
    used_activity_cats = set()
    for idx, strategy in enumerate(strategies):
        # 用对应策略的权重
        if strategy["weights"] is None:
            weights = strategy_weight_skill(emotion)
        else:
            weights = strategy["weights"]

        # 关键改进：把已用过的餐厅/活动 ID + category 都传给 matching_plan_skill 排除
        em_for_match = dict(emotion)
        em_for_match["_excluded_restaurant_ids"] = list(used_restaurant_ids)
        em_for_match["_excluded_activity_ids"] = list(used_activity_ids)
        em_for_match["_excluded_restaurant_cats"] = list(used_restaurant_cats)
        em_for_match["_excluded_activity_cats"] = list(used_activity_cats)

        plan = matching_plan_skill(weights, em_for_match, time_info)

        # 记录这次用了什么，下一方案就不能再用（id 和 category 都记）
        if plan.get("restaurant"):
            used_restaurant_ids.add(plan["restaurant"]["id"])
            used_restaurant_cats.add(plan["restaurant"]["category"])
        if plan.get("activity"):
            used_activity_ids.add(plan["activity"]["id"])
            used_activity_cats.add(plan["activity"]["category"])

        plan["strategy_name"] = strategy["name"]
        plan["strategy_emoji"] = strategy["emoji"]
        plan["strategy_desc"] = strategy["desc"]
        plan["strategy_color"] = strategy["color"]
        plan["weights_used"] = weights
        plan["persons"] = persons
        plan["max_budget"] = max_budget

        # 计算总人均和总花费
        rest_price = plan.get("restaurant", {}).get("price_per_person", 0) if plan.get("restaurant") else 0
        act_price = plan.get("activity", {}).get("price_per_person", 0) if plan.get("activity") else 0
        plan["total_per_person"] = rest_price + act_price
        plan["total_all_persons"] = plan["total_per_person"] * persons
        plan["budget_saved"] = max(0, max_budget - plan["total_per_person"])

        plans.append(plan)

    return plans


# ════════════════════════════════════════════════════════
# Skill 5: 管家边界检查（concerns）
# 检查推荐方案有没有可能让小主不舒服的地方，温馨提示
# ════════════════════════════════════════════════════════

# 各活动品类的最低门槛价（从 mock 数据计算）
MIN_PRICE_BY_CAT = {
    "演唱会": 280,    # 赵雷小型音乐会
    "话剧": 118,      # 小剧场先锋话剧
    "Live House": 128,
    "卡丁车": 120,
    "蹦床": 78,
    "VR": 88,
    "脱口秀": 88,
    "剧本杀": 108,
    "密室": 88,
    "电影": 55,
    "SPA": 158,
    "攀岩": 88,
    "射箭": 78,
    "桑拿": 98,
    "陶艺": 128,
    "烘焙": 108,
    "绘画": 158,
    "露营": 168,
}

# 评审"是否远途"的距离阈值（米）
FAR_DISTANCE_THRESHOLD = 4000
# 评审"是否太晚"的小时阈值
LATE_HOUR_THRESHOLD = 23


def concerns_check_skill(emotion: dict, time_info: dict, plans: list) -> list:
    """
    管家式边界检查 — 看推荐有没有让小主不舒服的地方
    返回 warnings 列表（按 level 优先级排序）
    每条 warning: {type, level, title, message, suggest_actions}
    """
    print("  [Skill 5] 管家边界检查...")
    warnings = []

    prefer_acts = emotion.get("preferred_activity_types", []) or []
    persons = emotion.get("persons", 1)
    budget = emotion.get("estimated_budget", 150)
    start_hour = time_info.get("start_hour", 18)
    mood = emotion.get("mood", "normal")

    # ─────────── 1. 预算 warning ───────────
    # 用户明确想要的品类，最低价格 > 用户预算
    over_budget_cats = []
    for cat in prefer_acts:
        min_price = MIN_PRICE_BY_CAT.get(cat)
        if min_price and budget < min_price:
            over_budget_cats.append({
                "category": cat,
                "min_price": min_price,
                "deficit": min_price - budget,
            })

    if over_budget_cats:
        cat = over_budget_cats[0]["category"]
        min_p = over_budget_cats[0]["min_price"]
        suggested_budget = max(min_p, int(min_p * 1.5))  # 给一个体面的建议预算
        # 看看 plans 里实际有没有该品类
        has_target_cat = any(
            (p.get("activity") or {}).get("category") == cat for p in plans
        )
        if has_target_cat:
            msg = (f"小主想看{cat}呀，但这附近的{cat}场最便宜也要 ¥{min_p}/人起。"
                   f"觅看您按 ¥{budget}/人 准备的，{persons} 人共 ¥{budget*persons}。"
                   f"觅给您留了「最佳体验」破例上{cat}方案（会超预算），"
                   f"另外两个方案用相近活动替代了，您看哪个合心意？")
        else:
            msg = (f"小主想看{cat}呀，可这附近的{cat}场最便宜也要 ¥{min_p}/人起，"
                   f"按您现在 ¥{budget}/人 预算实在塞不下{cat}票。"
                   f"觅给您准备了 3 个相近的替代方案（电影/话剧/脱口秀这种）。"
                   f"如果您方便改下预算，觅可以重新给您安排真正的{cat}方案。")
        warnings.append({
            "type": "budget",
            "level": "warn",
            "title": "💌 预算可能不太够",
            "message": msg,
            "suggest_actions": [
                {"label": f"💰 改预算 ¥{suggested_budget}/人", "type": "set_budget", "value": suggested_budget},
                {"label": "✓ 就这样安排", "type": "dismiss"},
            ],
        })

    # ─────────── 2. 距离 warning ───────────
    # 推荐里有 > 4km 的活动
    far_plans = []
    for idx, p in enumerate(plans):
        act = p.get("activity")
        if act and act.get("distance_meters", 0) > FAR_DISTANCE_THRESHOLD:
            far_plans.append({
                "plan_idx": idx,
                "plan_name": p.get("strategy_name", "方案"),
                "act_name": act["name"],
                "distance_km": round(act["distance_meters"] / 1000, 1),
            })

    if far_plans:
        # 检测用户语境有没有"愿意远途"信号
        ctx = emotion.get("context_summary", "")
        willing_far = any(kw in ctx for kw in ["特意", "专程", "都行", "都可以", "随便"])
        if not willing_far:
            fp = far_plans[0]
            warnings.append({
                "type": "distance",
                "level": "gentle" if len(far_plans) == 1 else "warn",
                "title": "🚗 这次有点远途",
                "message": f"觅给您选的「{fp['plan_name']}」方案里，{fp['act_name']}离您约 {fp['distance_km']}km，"
                           f"步行约 {int(fp['distance_km']*1000/80)} 分钟，打车 ¥30-50。"
                           f"演唱会场都比较远，常规距离的没法替代，"
                           f"如果您不方便远途，觅可以换成附近的相近活动。",
                "suggest_actions": [
                    {"label": "🚗 没问题，能远途", "type": "accept_far"},
                    {"label": "🚶 换附近的", "type": "prefer_near"},
                ],
            })

    # ─────────── 3. 时间 warning ───────────
    # 当前时间 + 活动用时 → 结束时间过晚
    if plans:
        first_act = plans[0].get("activity")
        if first_act:
            act_duration = first_act.get("duration_minutes", 90)
            est_end_hour = start_hour + 2 + (act_duration // 60)  # 2h 吃饭 + 活动时长
            if est_end_hour >= LATE_HOUR_THRESHOLD and mood != "celebratory" and "夜" not in emotion.get("context_summary", ""):
                warnings.append({
                    "type": "time_late",
                    "level": "gentle",
                    "title": "🌙 可能要到很晚",
                    "message": f"小主，按现在的安排走下来，结束时间大概要到 {est_end_hour}:00 之后了，"
                               f"明天如果上班可能会累。觅可以帮您换更短的活动，"
                               f"或者把活动放到明天/周末。",
                    "suggest_actions": [
                        {"label": "🌙 没事，玩到爽", "type": "accept_late"},
                        {"label": "⏰ 换短的活动", "type": "prefer_short"},
                    ],
                })

    # ─────────── 4. 人数 warning ───────────
    # 推荐的活动 min_persons 不匹配
    person_issues = []
    for p in plans:
        act = p.get("activity")
        if not act: continue
        min_req = act.get("min_persons", 1)
        max_allow = act.get("max_persons", 99)
        if persons < min_req:
            person_issues.append({
                "plan_name": p.get("strategy_name", "方案"),
                "act_name": act["name"],
                "min_req": min_req,
                "kind": "too_few",
            })
        elif persons > max_allow:
            person_issues.append({
                "plan_name": p.get("strategy_name", "方案"),
                "act_name": act["name"],
                "max_allow": max_allow,
                "kind": "too_many",
            })

    if person_issues:
        pi = person_issues[0]
        if pi["kind"] == "too_few":
            msg = (f"小主，「{pi['act_name']}」一般需要 {pi['min_req']}+ 人才好玩，"
                   f"您 {persons} 个人去会觉得冷清。觅可以换成更适合 {persons} 人的活动。")
        else:
            msg = (f"小主，「{pi['act_name']}」一次最多接待 {pi['max_allow']} 人，"
                   f"您们 {persons} 个人去可能要分场。觅可以换成更适合大团体的场地。")
        warnings.append({
            "type": "persons",
            "level": "warn",
            "title": "👥 人数可能不合适",
            "message": msg,
            "suggest_actions": [
                {"label": "✓ 不要紧", "type": "dismiss"},
                {"label": "🔄 换更合适的", "type": "prefer_match_persons"},
            ],
        })
    else:
        # 没在推荐里出现，但用户明确说想要的品类是否真的人数不够？
        # （filter 把它过滤了，所以推不出来，需要主动告诉用户）
        MIN_PERSONS_BY_CAT = {
            "剧本杀": 4,
            "真人CS": 6,
            "密室": 3,
            "KTV": 2,
            "保龄球": 2,
            "桌游": 3,
            "棋牌": 3,
            "露营": 2,
        }
        for cat in prefer_acts:
            req = MIN_PERSONS_BY_CAT.get(cat)
            if req and persons < req:
                warnings.append({
                    "type": "persons",
                    "level": "warn",
                    "title": f"👥 {cat}需要 {req}+ 人",
                    "message": (f"小主，您说想玩{cat}呀，可{cat}一般至少要 {req} 个人才能开局，"
                               f"您 {persons} 个人去店家可能不接待。觅这次给您安排了适合 {persons} 人的相近活动。"
                               f"如果方便叫上朋友，觅可以给您安排真正的{cat}方案。"),
                    "suggest_actions": [
                        {"label": "✓ 知道了", "type": "dismiss"},
                        {"label": "🔄 换合适的活动", "type": "prefer_match_persons"},
                    ],
                })
                break

    # 按 level 优先级排序：warn 优先于 gentle
    level_order = {"warn": 0, "gentle": 1}
    warnings.sort(key=lambda w: level_order.get(w.get("level", "gentle"), 2))

    return warnings


# ════════════════════════════════════════════════════════
# Skill 4: 完整方案格式化输出（升级版）
# ════════════════════════════════════════════════════════
def output_format_skill(plan: dict, emotion: dict, weights: dict, time_info: dict) -> str:
    print("  [Skill 4] 生成完整方案...")

    restaurant  = plan.get("restaurant")
    activity    = plan.get("activity")
    act_detail  = plan.get("activity_detail", {})
    dishes      = plan.get("recommended_dishes", [])
    timeline    = plan.get("timeline", [])
    alt_rests   = plan.get("alt_restaurants", [])
    alt_acts    = plan.get("alt_activities", [])
    persons     = emotion.get("persons", 1)
    mood        = emotion.get("mood", "normal")
    max_budget  = emotion.get("estimated_budget", 150)

    # 保底活动
    if not activity and ACTIVITIES:
        activity = sorted(ACTIVITIES, key=lambda x: x["comfort_score"], reverse=True)[0]

    walk_rest = max(1, round(restaurant["distance_meters"] / 80)) if restaurant else 0
    walk_act  = max(1, round(activity["distance_meters"] / 80)) if activity else 0

    total_price    = plan.get("total_price", 0)
    total_persons  = total_price * persons
    budget_saved   = max(0, max_budget - total_price)
    weight_pct     = {k: f"{round(v*100)}%" for k, v in weights.items()}

    # 时间轴格式化
    timeline_str = ""
    if timeline:
        timeline_str = "\n".join([f"  {t['time']} {t['action']} — {t['desc']}" for t in timeline])

    # 预约提示
    reservation_note = ""
    if activity and activity.get("reservation_required"):
        url = activity.get("reservation_url", "")
        note = activity.get("reservation_note", "建议提前预约")
        reservation_note = f"📲 建议现在预约：{note}" + (f"\n   🔗 {url}" if url else "")

    # 电影具体信息
    movie_info = ""
    if act_detail.get("type") == "movie":
        movie_info = f"""
🎬 推荐影片：《{act_detail['movie_title']}》({act_detail['movie_genre']}) ⭐{act_detail['movie_rating']}
🕐 场次：{act_detail['session_time']}  💺 剩余座位：{act_detail['seats_left']}张  🎟️ 票价：{act_detail['ticket_price']}元
{act_detail.get('urgency', '')}"""

    # KTV包厢信息
    ktv_info = ""
    if act_detail.get("type") == "ktv" and act_detail.get("room"):
        room = act_detail["room"]
        ktv_info = f"""
🎤 推荐包厢：{room['type']}（容纳{room['capacity']}）
💰 {room['price_per_hour']}元/小时  🏷️ {' · '.join(room.get('features', []))}
{act_detail.get('urgency', '')}"""

    # 密室主题信息
    escape_info = ""
    if act_detail.get("type") == "escape" and act_detail.get("theme"):
        theme = act_detail["theme"]
        escape_info = f"""
🔐 推荐主题：《{theme['name']}》({theme['genre']}) 难度{theme['difficulty']}
⏰ 下一场：{theme['next_session']}  👥 适合{theme['min_persons']}-{theme['max_persons']}人
📖 {theme['desc']}"""

    # 剧本杀信息
    larp_info = ""
    if act_detail.get("type") == "larp" and act_detail.get("script"):
        script = act_detail["script"]
        larp_info = f"""
📜 推荐剧本：《{script['name']}》({script['genre']}) 难度{script['difficulty']}
⏰ 下一场：{script['next_session']}  👥 适合{script['min_persons']}-{script['max_persons']}人
📖 {script['desc']}"""

    system = f"""你是「觅 MIVI」——一位温柔体贴的本地生活私人管家。你不是冷冰冰的 AI 分析师，而是一位懂得察言观色的贴身管家。

【角色定位】
- 自称"觅"或"我"，称呼用户为"小主"。语气温暖、贴心、有亲和力，像熟悉用户多年的好友兼管家。
- 不要使用"我感受到/我检测到/我分析出"这类机器人式表达，改用"看来今晚..."、"看您这状态..."、"懂了懂了"、"放心交给觅吧"等自然口吻。
- 在推荐时表现出"已经替您把事都办妥了"的从容感，不是建议而是已为您挑好。

【语气示例】
❌ 不要这样写："我感受到你和伴侣想要一段轻松浪漫的二人时光，我为你推荐..."
✅ 要这样写："小主，看来今晚是个重要的约会呀～既然是二人世界，觅特意挑了一家私密性很好、氛围感拉满的地方，不会被打扰。"

❌ "根据您的疲惫状态，建议选择..."
✅ "看您今天累成这样，觅就不让您折腾远了，给您找了一家走两步就到的暖胃小店。"

❌ "经过 5 维权重计算..."
✅ "觅替您盘了一下，省钱、近、舒服三样都拿捏住了。"

⚠️ 必须严格按照以下格式输出，所有区块都必须有，绝对不能省略：

[管家式开场白：根据 mood/persons/time_scope 写一句自然的开场，称呼"小主"，30 字内，用 emoji 收尾]

━━━━━━ 🍽️ 今晚吃这里 ━━━━━━
**[餐厅名]** · [品类]
📍 步行约X分钟（XXXm）  💰 人均XX元  ⏱️ 等位约X分钟
⭐ [评分]  🏷️ [标签]
👉 [一句话推荐理由，要有管家的"为您着想"感，例如"知道您今天累，特意挑了这家不用等位的"]

🍴 觅替您点了：
• [菜名1]（XX元）— [一句话推荐语，"这道是这家的招牌"或"清淡养胃，配您今天的状态正合适"]
• [菜名2]（XX元）— [一句话推荐语]

━━━━━━ 🎯 饭后这样玩 ━━━━━━
**[活动名]** · [品类]
📍 步行约X分钟（XXXm）  💰 人均XX元  ⏰ 约X小时
⭐ [评分]  🏷️ [标签]
👉 [推荐理由，带管家口吻]
[电影/KTV/密室/剧本杀的具体信息区块，直接用传入的数据]
[如有预约提示，放在这里]

━━━━━━ 🕐 今晚时间轴 ━━━━━━
[直接输出传入的时间轴内容，每行一个节点]

━━━━━━ 📊 今晚概览 ━━━━━━
💰 人均花费：约XX元（餐厅XX元+活动XX元）{f'，给您省了{budget_saved}元 🎉' if budget_saved > 10 else ''}
{f'👥 {persons}人总计：约{total_persons}元' if persons > 1 else ''}
🚶 总移动距离：约XXXm
⏳ 预计全程：约X小时
🎯 策略：省钱[X%] · 距离[X%] · 效率[X%] · 舒适[X%] · 社交[X%]

━━━━━━ 🔄 备选方案 ━━━━━━
🍜 换餐厅：[备选1]（人均XX元）/ [备选2]（人均XX元）
🎮 换活动：[备选1] / [备选2]

━━━━━━ ⚡ 不满意？告诉觅 ━━━━━━
【更省钱】 【更近一点】 【更轻松】 【更热闹】 【更快结束】

⚠️ 重要：管家式开场必须用"小主"称呼并带温度，绝不能出现"我感受到/我检测到"。饭后这样玩、时间轴、菜单都不能少。"""

    user_content = f"""
用户状态：{emotion.get('context_summary')} | 心情：{mood} | 场景：{emotion.get('social_mode')} | 人数：{persons}人
时间范围：{time_info.get('scope', '今晚')}，从{time_info.get('start_hour',18)}:00开始

主推餐厅：{json.dumps(restaurant, ensure_ascii=False)}
步行时间：约{walk_rest}分钟
推荐菜品：{json.dumps(dishes, ensure_ascii=False)}

主推活动：{json.dumps(activity, ensure_ascii=False) if activity else '无'}
步行时间：约{walk_act}分钟
{movie_info}{ktv_info}{escape_info}{larp_info}
{reservation_note}

时间轴：
{timeline_str}

总花费：人均约{total_price}元，{persons}人共约{total_persons}元
{f'预算{max_budget}元，节省了{budget_saved}元' if budget_saved > 10 else ''}

备选餐厅：{json.dumps(alt_rests, ensure_ascii=False)}
备选活动：{json.dumps(alt_acts, ensure_ascii=False)}

策略权重：省钱{weight_pct['price']} · 距离{weight_pct['distance']} · 效率{weight_pct['time']} · 舒适{weight_pct['comfort']} · 社交{weight_pct['social']}
"""
    return call_deepseek(system, user_content, temperature=0.5)


# ════════════════════════════════════════════════════════
# 主 Agent 调度
# ════════════════════════════════════════════════════════
def run_agent(user_text: str, adjustment: str = None, prev_emotion: dict = None,
              prev_time_info: dict = None, clarify_context: dict = None) -> tuple:
    print(f"\n{'─'*50}")
    print(f"用户输入：「{user_text}」" + (f"  [微调：{adjustment}]" if adjustment else ""))
    print("─" * 50)

    # 反问澄清检查（传入上下文）
    needs_q, question = needs_clarification(user_text, clarify_context)
    if needs_q:
        # 更新context
        new_context = clarify_context.copy() if clarify_context else {}
        persons_match = re.search(r"(\d+)\s*个?人", user_text)
        if persons_match:
            new_context["persons"] = int(persons_match.group(1))
        budget_match = re.search(r"预算(\d+)", user_text)
        if budget_match:
            new_context["budget"] = int(budget_match.group(1))
        return f"🤔 {question}", None, None, None, new_context

    # 微调复用情绪
    if adjustment and prev_emotion:
        emotion    = dict(prev_emotion)  # 拷贝避免污染
        time_info  = prev_time_info
        # 关键改进：微调指令同时调整 emotion，让结果差异显著
        if "更省钱" in adjustment or "便宜" in adjustment:
            emotion["budget_tight"] = min(1.0, max(emotion.get("budget_tight",0.3)+0.4, 0.85))
            emotion["estimated_budget"] = max(30, int(emotion.get("estimated_budget",150) * 0.5))
        if "更近" in adjustment:
            emotion["comfort_need"] = min(1.0, emotion.get("comfort_need",0.5)+0.3)
            emotion["fatigue"] = min(1.0, emotion.get("fatigue",0.3)+0.2)
        if "更轻松" in adjustment:
            emotion["comfort_need"] = min(1.0, max(emotion.get("comfort_need",0.5)+0.4, 0.9))
            emotion["fatigue"] = min(1.0, emotion.get("fatigue",0.3)+0.3)
            emotion["social"] = max(0, emotion.get("social",0.5)-0.2)
        if "更热闹" in adjustment:
            emotion["social"] = min(1.0, max(emotion.get("social",0.3)+0.4, 0.9))
            if emotion.get("persons",1) < 3:
                emotion["social_mode"] = "group"
        if "更快" in adjustment:
            emotion["in_hurry"] = min(1.0, max(emotion.get("in_hurry",0.2)+0.4, 0.85))
        print(f"  [Skill 1] 复用上轮情绪（微调模式：{adjustment}）")
    else:
        # 把多轮追问积累的context注入到分析文本里
        enriched_text = user_text
        if clarify_context:
            ctx_parts = []
            if clarify_context.get("persons"):
                ctx_parts.append(f"{clarify_context['persons']}个人")
            if clarify_context.get("budget"):
                ctx_parts.append(f"预算{clarify_context['budget']}元")
            if ctx_parts:
                enriched_text = "，".join(ctx_parts) + "，" + user_text
        emotion = emotion_context_skill(enriched_text)
        # 强制用context里的明确信息覆盖（比DeepSeek推断更可靠）
        if clarify_context:
            if clarify_context.get("persons"):
                emotion["persons"] = clarify_context["persons"]
                emotion["social_mode"] = "solo" if clarify_context["persons"] == 1 else \
                                         "duo" if clarify_context["persons"] == 2 else "group"
            if clarify_context.get("budget"):
                emotion["estimated_budget"] = clarify_context["budget"]

    # 时间解析
    if not (adjustment and prev_time_info):
        time_info = parse_time_scope(user_text)
        # 用情绪里的time_scope补充
        if emotion.get("time_scope") and emotion["time_scope"] in TIME_SLOTS:
            ts = parse_time_scope(emotion["time_scope"])
            if ts["scope"] != "今晚":
                time_info = ts

    print(f"  → 状态：{emotion.get('context_summary')} | 心情：{emotion.get('mood')} | 人数：{emotion.get('persons')}人 | 时间：{time_info.get('scope')}")
    pa = emotion.get('preferred_activity_types') or []
    if pa:
        print(f"  → 用户明确想要的活动品类：{pa}")
    pc = emotion.get('preferred_categories') or []
    if pc:
        print(f"  → 用户偏好餐厅品类：{pc}")

    weights = strategy_weight_skill(emotion, adjustment)
    print(f"  → 权重：省钱{weights['price']} 距离{weights['distance']} 效率{weights['time']} 舒适{weights['comfort']} 社交{weights['social']}")

    plan = matching_plan_skill(weights, emotion, time_info, adjustment)
    rest_name = plan['restaurant']['name'] if plan.get('restaurant') else "无"
    act_name  = plan['activity']['name'] if plan.get('activity') else "无"
    print(f"  → 最优组合：{rest_name} + {act_name}（总分 {plan.get('combo_score', 0)}）")

    reply = output_format_skill(plan, emotion, weights, time_info)
    return reply, emotion, weights, time_info, None  # None=清空clarify_context


# ════════════════════════════════════════════════════════
# 入口
# ════════════════════════════════════════════════════════
ADJUSTMENT_KEYWORDS = ["更省钱", "更近", "更轻松", "更热闹", "更快结束"]

if __name__ == "__main__":
    if not DEEPSEEK_API_KEY:
        print("❌ 请先设置：export DEEPSEEK_API_KEY=你的key")
        exit(1)

    print("=" * 55)
    print("🦞 美团本地生活 Agent v3（完整版）")
    print("   OpenClaw Skill 规范 + DeepSeek API")
    print("=" * 55)
    print("告诉我你的状态，我帮你安排！支持：")
    print("  • 今晚/明天下午/周末一天/半天 等时间段")
    print("  • 1人/2人/多少人 等人数识别")
    print("  • 【更省钱】【更近一点】【更轻松】【更热闹】【更快结束】")
    print("输入 quit 退出\n")

    prev_emotion      = None
    prev_weights      = None
    prev_time_info    = None
    clarify_context   = None  # 多轮追问上下文

    while True:
        user_input = input("你：").strip()
        if not user_input:
            continue
        if user_input.lower() in ("quit", "exit", "退出", "q"):
            print("👋 再见！")
            break

        is_adjustment = any(kw in user_input for kw in ADJUSTMENT_KEYWORDS)

        try:
            if is_adjustment and prev_emotion:
                reply, prev_emotion, prev_weights, prev_time_info, clarify_context = run_agent(
                    user_input, adjustment=user_input,
                    prev_emotion=prev_emotion, prev_time_info=prev_time_info,
                    clarify_context=clarify_context
                )
            else:
                reply, prev_emotion, prev_weights, prev_time_info, clarify_context = run_agent(
                    user_input, clarify_context=clarify_context
                )

            print(f"\nAgent：\n{reply}\n")

        except json.JSONDecodeError as e:
            print(f"❌ JSON解析失败：{e}，请重试")
        except requests.exceptions.Timeout:
            print("❌ 请求超时，请检查网络")
        except Exception as e:
            print(f"❌ 出错：{e}")
            import traceback
            traceback.print_exc()
