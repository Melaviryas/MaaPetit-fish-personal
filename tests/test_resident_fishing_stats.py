"""Regression checks for the retained fish-only resident catch recorder."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from maapetit.agent.harvest_vision import ResidentHarvestWatcher

@dataclass
class _FakeHit:
    text: str
    score: float
    box: tuple[int, int, int, int]


class _FakeOcrRuntime:
    capture_vertical_scale = 1.0

    def __init__(self, responses: list[list[_FakeHit]] | None = None) -> None:
        self._responses = list(responses or [])
        self.calls: list[tuple[int, int, int, int]] = []

    def set_next(self, hits: list[_FakeHit]) -> None:
        self._responses.append(hits)

    def capture(self) -> np.ndarray:
        return _make_blank_frame()

    def ocr(self, *, roi, frame=None):
        del frame
        self.calls.append(tuple(int(v) for v in roi))
        if self._responses:
            return self._responses.pop(0)
        return []


def _make_toast_frame(
    badge_bgr: tuple[int, int, int] = (200, 120, 190),
    *,
    text_variant: int = 0,
    upper_row: bool = False,
) -> np.ndarray:
    """Synthesize a 1280x720 frame that passes `score_catch_toast_frame` + `classify_catch_toast_rarity`."""
    frame = np.full((720, 1280, 3), 180, dtype=np.uint8)
    # Dark translucent pill behind toast text (x=66..260, y=388..434).
    frame[388:434, 66:260] = (35, 35, 35)
    # Distinct crisp white glyph patterns anchored at x=72 (matching real left-aligned game toasts).
    glyph_spans = (
        (72, 160),
        (72, 118),
        (72, 194),
        (72, 142),
    )
    x_start, x_end = glyph_spans[text_variant % len(glyph_spans)]
    row_step = 2 if (text_variant % 2 == 0) else 3
    for row in range(400, 422, row_step):
        frame[row, x_start:x_end] = (248, 248, 248)
    if upper_row:
        frame[334:378, 66:260] = (35, 35, 35)
        for row in range(346, 368, 2):
            frame[row, 74:172] = (248, 248, 248)
    # Circular rarity badge at (43, 411) radius 21 with sharp high-contrast inner sprite edges.
    cv2.circle(frame, (43, 411), 20, badge_bgr, -1)
    cv2.circle(frame, (43, 411), 20, (250, 250, 250), 2)
    cv2.circle(frame, (43, 411), 10, (20, 20, 20), 2)
    cv2.line(frame, (35, 405), (51, 417), (255, 255, 255), 2)
    cv2.line(frame, (51, 405), (35, 417), (255, 255, 255), 2)
    return frame


def _make_blank_frame() -> np.ndarray:
    return np.full((720, 1280, 3), 120, dtype=np.uint8)


class TestResidentFishingRegression(unittest.TestCase):
    def test_assist_fishing_suppression_avoids_double_count(self) -> None:
        watcher = ResidentHarvestWatcher()
        fish1_img = _make_toast_frame(text_variant=0)
        fish2_img = _make_toast_frame(text_variant=1)
        rt = _FakeOcrRuntime()

        watcher.suppress_fish("蓝唐王鱼", 20.0)
        rt.set_next([_FakeHit("蓝唐王鱼 x1", 0.96, (70, 398, 120, 26))])
        self.assertEqual(watcher.observe_toast(rt, fish1_img, 20.5), [])

        # Manual fishing of another fish (not suppressed) records normally.
        rt.set_next([_FakeHit("小丑鱼 x1", 0.96, (70, 398, 120, 26))])
        obs = watcher.observe_toast(rt, fish2_img, 21.0)
        self.assertEqual([(o.kind, o.name) for o in obs], [("fish", "小丑鱼")])



    def test_assist_fishing_catch_flushes_after_reel_is_counted_in_memory(self) -> None:
        from unittest.mock import patch

        from maapetit.agent.fishing_stats import FishingSessionTracker, stats_path
        from maapetit.agent.resident_harvest import ResidentHarvestCoordinator

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            coord = ResidentHarvestCoordinator(harvest_stats_on=False, root=root)
            tracker = FishingSessionTracker("assist", root=root)
            coord.fishing_tracker = tracker
            coord.session_reels = 1
            tracker.record_catch("蓝唐王鱼", casts=1)

            with patch.object(tracker, "flush", wraps=tracker.flush) as flush:
                coord.record_assist_fishing_reel(used_background=False)
                flush.assert_not_called()
                coord.record_assist_fishing_catch(
                    _FakeOcrRuntime(),
                    probe_frame=None,
                    caught_name="金鱼",
                    rarity=None,
                    is_radiant=False,
                    is_new=False,
                    red_events=0,
                    used_background=False,
                    now=1.0,
                )
                flush.assert_called_once_with(force=True)

            doc = json.loads(stats_path(root).read_text(encoding="utf-8"))
            session = doc["days"][tracker.day_key]["sessions"][0]
            self.assertEqual(session["casts"], 2)
            self.assertEqual(session["catches"], 2)

    def test_assist_fishing_progress_is_flushed_without_another_catch(self) -> None:
        from maapetit.agent.fishing_stats import FishingSessionTracker, stats_path
        from maapetit.agent.resident_harvest import ResidentHarvestCoordinator

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            coord = ResidentHarvestCoordinator(harvest_stats_on=False, root=root)
            tracker = FishingSessionTracker("assist", root=root)
            coord.fishing_tracker = tracker
            coord.session_reels = 1
            tracker.record_catch("蓝唐王鱼", casts=1)

            coord.record_assist_fishing_reel(used_background=True)
            doc = json.loads(stats_path(root).read_text(encoding="utf-8"))
            session = doc["days"][tracker.day_key]["sessions"][0]
            self.assertEqual(session["casts"], 1)

            coord.record_assist_fishing_uncaught_reel(
                _FakeOcrRuntime(),
                probe_frame=None,
                used_background=True,
                timed_out=True,
            )
            doc = json.loads(stats_path(root).read_text(encoding="utf-8"))
            session = doc["days"][tracker.day_key]["sessions"][0]
            self.assertEqual(session["casts"], 2)
            self.assertEqual(session["timeouts"], 1)

    def test_uncaught_reel_rolls_over_account_and_day_with_current_cast(self) -> None:
        from unittest.mock import patch

        from maapetit.agent.fishing_stats import FishingSessionTracker, stats_path
        from maapetit.agent.resident_harvest import ResidentHarvestCoordinator

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_key = "CN:100000001"
            new_key = "CN:200000002"
            coord = ResidentHarvestCoordinator(harvest_stats_on=False, root=root)
            tracker = FishingSessionTracker("assist", root=root, account_key=old_key)
            coord.fishing_tracker = tracker
            coord.last_known_account_key = old_key
            coord.session_reels = 1
            tracker.record_catch("蓝唐王鱼", casts=1)

            coord.record_assist_fishing_reel(used_background=False)
            with (
                patch("maapetit.agent.resident_harvest.server_day_key", return_value="2099-01-02"),
                patch.object(coord, "resolve_account_key", return_value=new_key),
            ):
                coord.record_assist_fishing_uncaught_reel(
                    _FakeOcrRuntime(),
                    probe_frame=_make_blank_frame(),
                    used_background=False,
                    timed_out=True,
                )

            old_doc = json.loads(stats_path(root, old_key).read_text(encoding="utf-8"))
            old_sessions = old_doc["days"][tracker.day_key]["sessions"]
            self.assertEqual(len(old_sessions), 1)
            self.assertEqual(old_sessions[0]["casts"], 1)

            current_tracker = coord.fishing_tracker
            self.assertIsNotNone(current_tracker)
            assert current_tracker is not None
            new_doc = json.loads(stats_path(root, new_key).read_text(encoding="utf-8"))
            new_sessions = new_doc["days"][current_tracker.day_key]["sessions"]
            self.assertEqual(len(new_sessions), 1)
            self.assertEqual(new_sessions[0]["casts"], 1)
            self.assertEqual(new_sessions[0]["timeouts"], 1)
