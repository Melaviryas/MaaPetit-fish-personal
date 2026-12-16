from __future__ import annotations

import unittest
from types import SimpleNamespace

from maapetit.agent.action import coastal_fishing as cf


class CoastalSprintFishHelperTests(unittest.TestCase):
    def test_smart_patrol_brakes_for_fish_or_pier(self) -> None:
        on_straight = dict(walking=True, err_x=0., ocean_ratio=.50,
                           ahead_corridor_ratio=0., has_fish_candidate=False,
                           fish_confirm_streak=0, pier_seen_ticks=0, turn_in_place=False,
                           stall_ticks=0, currently_sprinting=False, straight_patrol_ticks=9)
        self.assertTrue(cf._should_patrol_sprint(**on_straight))
        for hazard in ({"has_fish_candidate": True}, {"pier_seen_ticks": 3}, {"stall_ticks": 4}):
            self.assertFalse(cf._should_patrol_sprint(**(on_straight | hazard)))

    def test_sprint_sync_recovers_after_game_cancels_sprint(self) -> None:
        class _Adapter:
            def __init__(self) -> None:
                self.bindings = {"sprint": SimpleNamespace(kind="key", code=0xA0)}
                self.presses: list[int] = []

            def foreground(self) -> bool:
                return True

            def _down(self, binding) -> None:
                self.presses.append(int(binding.code))

            def _up(self, binding) -> None:
                return None

            def release(self) -> None:
                return None

            def release_key(self, code: int) -> None:
                return None

        adapter = _Adapter()
        runtime = SimpleNamespace(stopped=False, log=lambda *_a, **_kw: None)
        syncer = cf._PatrolSprintSync(runtime, adapter)

        def sprinting(_frame: object) -> bool:
            return False

        frames = [object() for _ in range(5)]
        self.assertTrue(
            syncer.sync(
                frames[0], 1.0, want=True, is_sprinting_fn=sprinting, sleep_fn=lambda _s: None
            )
        )
        # 游戏侧自动取消疾跑后，前两帧先观察，第三帧强制重同步。
        self.assertFalse(
            syncer.sync(
                frames[1], 4.0, want=True, is_sprinting_fn=sprinting, sleep_fn=lambda _s: None
            )
        )
        self.assertFalse(
            syncer.sync(
                frames[2], 4.1, want=True, is_sprinting_fn=sprinting, sleep_fn=lambda _s: None
            )
        )
        self.assertTrue(
            syncer.sync(
                frames[3], 5.0, want=True, is_sprinting_fn=sprinting, sleep_fn=lambda _s: None
            )
        )
        self.assertEqual(len(adapter.presses), 2)


if __name__ == "__main__":
    unittest.main()
