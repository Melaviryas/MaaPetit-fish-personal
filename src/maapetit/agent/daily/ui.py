"""Reusable UI state guards, phone navigation, and reward-claim helpers."""
from __future__ import annotations

from typing import Sequence

from maapetit.agent.img_types import Frame
from .catalog import PHONE_APPS
from .runtime import FULL_ROI, OCRHit, Runtime

EXIT_DIALOG_KEYWORDS = ("退出游戏", "返回登录", "确定退出", "离开游戏")
CANCEL_KEYWORDS = ("取消", "继续游戏", "返回")
POPUP_DISMISS_KEYWORDS = (
    "点击任意处领取奖励",
    "点击任意位置领取奖励",
    "点击任意区域领取奖励",
    "点击空白处领取奖励",
    "点击屏幕领取奖励",
    "点击任意处领取",
    "点击任意位置领取",
    "点击任意区域领取",
    "点击空白处领取",
    "点击屏幕领取",
    "点击空白处继续",
    "点击任意位置继续",
    "点击任意处继续",
    "点击任意区域继续",
    "点击屏幕继续",
    "点击继续",
    "我知道了",
    "知道了",
    "确定",
    "确认",
    "跳过",
    "关闭",
)
REWARD_CLAIM_KEYWORDS = (
    "一键领取",
    "全部领取",
    "立即领取",
    "免费领取",
    "领取奖励",
    "领取",
    "签到",
)
SAFE_EMPTY_POINT = (640, 680)


class GameUI:
    def __init__(self, runtime: Runtime):
        self.runtime = runtime

    def is_main_hud(self, frame: Frame | None = None) -> bool:
        image = self.runtime.capture() if frame is None else frame
        detail = self.runtime.context.run_recognition("MaaPetit_MainDetected", image)
        return bool(detail and detail.hit)

    def is_phone_open(self, frame: Frame | None = None) -> bool:
        hits = self.runtime.ocr(frame=frame)
        matched_apps = set()
        for app_id, labels in PHONE_APPS.items():
            for hit in hits:
                if any(label in hit.text for label in labels):
                    matched_apps.add(app_id)
                    break
        # Phone desktop shows multiple App labels simultaneously.
        return len(matched_apps) >= 3

    def _dismiss_exit_dialog(self, hits: Sequence[OCRHit]) -> bool:
        joined = "".join(hit.text for hit in hits)
        if any(kw in joined for kw in ("重新连接", "网络异常", "网络波动", "请重新登录")):
            return False
        if any(any(kw in hit.text for kw in EXIT_DIALOG_KEYWORDS) for hit in hits):
            for kw in CANCEL_KEYWORDS:
                for hit in hits:
                    if kw in hit.text:
                        self.runtime.click_box(hit.box, post_delay=0.5)
                        return True
            self.runtime.press_key("menu", post_delay=0.5)
            return True
        return False

    def dismiss_popups(self, *, max_attempts: int = 5, allow_claim: bool = False) -> int:
        """Dismiss modal popups / reward confirmation overlays without exiting the game."""
        dismissed = 0
        keywords = (
            ("领取", *POPUP_DISMISS_KEYWORDS) if allow_claim else POPUP_DISMISS_KEYWORDS
        )
        for _ in range(max_attempts):
            if self.runtime.stopped:
                break
            frame = self.runtime.capture()
            hits = self.runtime.ocr(frame=frame)
            if self._dismiss_exit_dialog(hits):
                dismissed += 1
                continue
            clicked = False
            for kw in keywords:
                for hit in hits:
                    if kw in hit.text:
                        # Avoid clicking makeup sign-in or destructive buttons.
                        if any(danger in hit.text for danger in ("补签", "购买", "充值", "支付", "续费", "退出")):
                            continue
                        if kw in (
                            "点击任意处领取奖励",
                            "点击任意位置领取奖励",
                            "点击任意区域领取奖励",
                            "点击空白处领取奖励",
                            "点击屏幕领取奖励",
                            "点击任意处领取",
                            "点击任意位置领取",
                            "点击任意区域领取",
                            "点击空白处领取",
                            "点击屏幕领取",
                            "点击空白处继续",
                            "点击任意位置继续",
                            "点击任意处继续",
                            "点击任意区域继续",
                            "点击屏幕继续",
                            "点击继续",
                        ):
                            self.runtime.click(*SAFE_EMPTY_POINT, post_delay=0.55)
                        else:
                            self.runtime.click_box(hit.box, post_delay=0.55)
                        dismissed += 1
                        clicked = True
                        break
                if clicked:
                    break
            if not clicked:
                break
        return dismissed

    def ensure_main_hud(self, *, max_escapes: int = 6) -> bool:
        """Attempt to return safely to the overworld main HUD."""
        if self.is_main_hud():
            return True
        self.dismiss_popups(max_attempts=3, allow_claim=False)
        for _ in range(max_escapes):
            if self.runtime.stopped:
                return False
            frame = self.runtime.capture()
            if self.is_main_hud(frame=frame):
                return True
            hits = self.runtime.ocr(frame=frame)
            if self._dismiss_exit_dialog(hits):
                continue
            self.runtime.press_key("menu", post_delay=0.65)
            frame_after = self.runtime.capture()
            hits_after = self.runtime.ocr(frame=frame_after)
            if self._dismiss_exit_dialog(hits_after):
                # Esc opened the exit confirmation dialog: we are already on main HUD.
                return self.is_main_hud()
            if self.is_main_hud(frame=frame_after):
                return True
        return self.is_main_hud()
