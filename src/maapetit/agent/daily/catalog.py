"""Fishing and resident-assist dialogue guards and game UI recognition labels."""
from __future__ import annotations

from collections.abc import Sequence
import re
from typing import Any, Literal


# Character name spellings used to reject ambiguous automated dialogue.
RESIDENT_NAME_ALIASES: dict[str, tuple[str, ...]] = {
    "萨飞里": ("萨菲里",),
    "绵朵莉": ("棉朵莉",),
    "缇卡": ("媞卡",),
    "热贝尔": ("热贝儿",),
}


def resident_name_candidates(name: str) -> tuple[str, ...]:
    """Return deduplicated resident name candidates (input first) with bidirectional OCR aliases."""
    stripped = str(name or "").strip()
    if not stripped:
        return ()
    ordered: list[str] = [stripped]

    def _add(candidate: str) -> None:
        if candidate and candidate not in ordered:
            ordered.append(candidate)

    for canonical, aliases in RESIDENT_NAME_ALIASES.items():
        if stripped == canonical or stripped in aliases:
            _add(canonical)
            for alias in aliases:
                _add(alias)
    return tuple(ordered)


# 对话气泡左上肩部说话人名牌胶囊 ROI（1280x720 基准，y=488..540 位于气泡正文 y=535 上沿之上）。
DIALOGUE_SPEAKER_ROI: tuple[int, int, int, int] = (330, 488, 250, 52)
_CJK_SPEAKER_RE = re.compile(r"^[\u4e00-\u9fff]{2,5}$")
_SPEAKER_SENTENCE_PUNCT = frozenset("。！？!?，,、；;…")
_NON_SPEAKER_LABELS = frozenset({
    "请输入", "取消", "确认", "确定", "跳过", "继续", "对话", "提示", "自动", "历史", "关闭", "返回",
})
KNOWN_RESIDENT_NAMES: tuple[str, ...] = tuple(dict.fromkeys((
    "蛮蛮", "绵朵莉", "热贝尔", "伊佐奇", "云果", "多杰朗", "萨飞里", "纳蕾娜", "哈佩诺", "缇卡", "鹤玉",
    "幻雪", "巴彦", "艾莎莎尼", "莫白", "格连", "墨尔斯", "西薇", "阿莱", "谷多曼",
    *RESIDENT_NAME_ALIASES.keys(),
    *(alias for aliases in RESIDENT_NAME_ALIASES.values() for alias in aliases),
)))

# 常驻自动对话的保护名单：匹配后交给用户手动处理。
DEFAULT_DIALOGUE_CHOICE_BLACKLIST: tuple[str, ...] = (
    # 友邻（邻居）一级入口与日常互动菜单（覆盖解包全部随机句式变体）
    "有事找你",
    "有点事找你",
    "找你有点事",
    "聊一聊",
    "闲聊",
    "聊天",
    "和你聊聊",
    "陪我聊聊",
    "找你聊聊",
    "聊点什么",
    "送礼",
    "赠礼",
    "送礼物",
    "送份礼物",
    "赠送礼物",
    "送你礼物",
    "礼物送你",
    "礼物请收下",
    "聚餐",
    "一起去玩",
    "陪我逛一逛",
    "玩游戏吧",
    "玩小游戏",
    "查看指南",
    "开始游戏",
    "友邻服饰",
    "友邻衣橱",
    "推荐穿搭",
    "推荐新衣服",
    "推荐你一套新衣服",
    "换装",
    "搬家",
    "搬迁计划",
    "确认搬迁",
    "定居",
    "邀请入住",
    "一起散步",
    "邀你同行",
    "合影",
    # 友邻邀约控制与专属交互
    "原地等我",
    "跟紧我",
    "自由活动",
    "先玩到这",
    "下次再一起玩",
    "下次一起玩",
    "退出邀约",
    "进入邀约",
    "占卜一下",
    "兑换玩偶",
    "换个玩偶",
    "探险整备",
    "探险计划",
    "出去探险",
    "这次的探险",
    "斗虫",
    "听你唱歌",
    "海边唱歌",
    "交通问答",
    "猜个石",
    "猜猜石",
    "过两招",
    "切磋",
    "咏春",
    "买帽子",
    "继续除草",
    "先不除草",
    "暂停种植",
    "继续种植",
    "今天我生日",
    "今天你生日",
    "星订单",
    "牵星日的拥抱",
    "去看流星雨",
    # 友邻议价与买卖确认
    "再便宜",
    "便宜点",
    "便宜一点",
    "便宜一些",
    "谈钱吧",
    "不想参加竞价",
    # 功能 NPC / 商店 / 万象馆 / 航行传送菜单
    "星海旅行",
    "星海航行",
    "去星海",
    "去星空街市",
    "星空街市",
    "返回星球",
    "拜访好友",
    "送我回家",
    "晚点再出发",
    "逛街",
    "商店",
    "购买",
    "买点什么",
    "我想买点",
    "买东西",
    "出售",
    "卖东西",
    "卖闲置",
    "高价收购",
    "菜价",
    "今日菜市",
    "碎钱铺",
    "捐赠",
    "时光手簿",
    "生态建议",
    "万象礼券",
    "缔结挚友",
    "开石",
    "扩建",
    "改造",
    "兑换",
    # 友邻与功能菜单常见退回/收尾/二次确认项
    "没什么事",
    "没事了",
    "现在没事了",
    "暂时没事",
    "有其他的事",
    "还有其他事",
    "下次再说",
    "下次再来",
    "下次聊",
    "晚点再聊",
    "我想好再找你",
    "先不了",
    "先不玩",
    "再见",
    "回见",
    "我随便逛逛",
    "我再想想",
    "让我再想想",
    # 进食确认对话，避免自动对话误点继续食用浪费食物
    "继续食用",
    "确定食用",
    "确认食用",
)


def _compact_resident_text(text: str) -> str:
    return "".join(str(text or "").split())


def resident_name_matches_text(text: str, candidate: str) -> bool:
    """Match an OCR label against a resident name candidate (exact substring or >=3-char edge slice)."""
    compact = _compact_resident_text(text)
    target = _compact_resident_text(candidate)
    if not compact or not target:
        return False
    if target.casefold() in compact.casefold():
        return True
    if len(target) >= 3:
        return target[:2] in compact or target[-2:] in compact
    return False


def dialogue_speaker_roi(
    runtime: Any = None,
    *,
    vertical_scale: float | None = None,
    horizontal_scale: float | None = None,
) -> tuple[int, int, int, int]:
    """Return the speaker nameplate ROI adapted to non-16:9 vertical/horizontal capture scales."""
    raw_v = getattr(runtime, "capture_vertical_scale", 1.0) if vertical_scale is None else vertical_scale
    raw_h = getattr(runtime, "capture_horizontal_scale", 1.0) if horizontal_scale is None else horizontal_scale
    try:
        v_scale = max(0.5, min(1.5, float(raw_v)))
    except (TypeError, ValueError):
        v_scale = 1.0
    try:
        h_scale = min(1.0, max(0.4, float(raw_h)))
    except (TypeError, ValueError):
        h_scale = 1.0

    x, y, w, h = DIALOGUE_SPEAKER_ROI
    # 16:9 基准下保持精确常量，避免不必要的坐标抖动。
    if abs(v_scale - 1.0) >= 1e-4:
        pad = 4
        y0 = max(0, min(719, round(720 + (y - 720) * v_scale) - pad))
        y1 = max(y0 + 1, min(720, round(720 + (y + h - 720) * v_scale) + pad))
        y, h = y0, y1 - y0
    if h_scale < 0.999:
        centre = 640.0
        left = max(0, min(1279, round(centre + (x - centre) * h_scale)))
        right = max(left + 1, min(1280, round(centre + (x + w - centre) * h_scale)))
        x, w = left, right - left
    return (x, y, w, h)


def check_dialogue_speaker(
    runtime: Any,
    frame: Any,
    candidates: Sequence[str],
    *,
    roi: tuple[int, int, int, int] | None = None,
) -> tuple[Literal["match", "other", "unknown"], str]:
    """校验已开对话气泡左上肩部名牌：明确识别为非目标友邻返回 `other`，OCR 为空/无名牌返回 `unknown`。"""
    ocr_fn = getattr(runtime, "ocr", None)
    if not callable(ocr_fn) or not candidates:
        return ("unknown", "")
    speaker_roi = DIALOGUE_SPEAKER_ROI if roi is None and runtime is None else (roi or dialogue_speaker_roi(runtime))
    hits = ocr_fn(roi=speaker_roi, frame=frame)
    texts = [str(getattr(h, "text", "")).strip() for h in (hits or ()) if str(getattr(h, "text", "")).strip()]
    if not texts:
        return ("unknown", "")
    for text in texts:
        for cand in candidates:
            if resident_name_matches_text(text, cand):
                return ("match", text)
    target_set = {_compact_resident_text(c) for c in candidates if _compact_resident_text(c)}
    for text in texts:
        compact = _compact_resident_text(text)
        for known in KNOWN_RESIDENT_NAMES:
            if known not in target_set and known in compact:
                return ("other", known)
    for text in texts:
        compact = _compact_resident_text(text)
        if any(ch in _SPEAKER_SENTENCE_PUNCT for ch in compact):
            continue
        cleaned = compact.strip("[]【】()（）·:：-—「」『』")
        if cleaned not in _NON_SPEAKER_LABELS and _CJK_SPEAKER_RE.match(cleaned):
            return ("other", cleaned)
    return ("unknown", "")

# Passive phone-state cues for fishing; only footprints, map, and unstuck are used.
PHONE_APPS: dict[str, tuple[str, ...]] = {
    "lemi_footprints": ("络米足迹", "每日足迹"),
    "map": ("地图",),
    "friend_social": ("友呼",),
    "memo": ("备忘录",),
    "camera": ("相机",),
    "unstuck": ("脱离",),
}
