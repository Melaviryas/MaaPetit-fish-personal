from __future__ import annotations
import tempfile
import contextlib
from pathlib import Path
from unittest.mock import patch
from .test_inland_lake_fishing import (
    _DummyFishingVision, _DummyCoastalVision, _DummyFoodVision, _DummyDialogueDetector, _DummyNetworkGuard, FishingSessionTracker,
)
from maapetit.agent.action.personal_route import run_inland_lake_fishing


class InlandLakeFishingLoopTests:
    def _run_world(
        self,
        world: _VirtualTileWorld,
        *,
        params: dict[str, object],
        fish_detector_fn,
        aim_side_effect,
        reel_side_effect=None,
        on_camera: Callable[[int], None] | None = None,
    ):
        def _rot_cam(_ctrl, dx: int, dy: int = 0, **_kw):
            del dy
            if dx != 0:
                if on_camera is not None:
                    on_camera(int(dx))
                world.camera_yaw_deg += float(dx) / 17.2
            return True

        with tempfile.TemporaryDirectory() as tmpdir:
            tracker = FishingSessionTracker("inland_lake", record_harvest=True, root=Path(tmpdir), min_flush_interval_s=999.0)
            stack = contextlib.ExitStack()
            with stack:
                stack.enter_context(patch("maapetit.agent.navigation.controller.relative_camera", side_effect=_rot_cam))
                stack.enter_context(patch("maapetit.agent.action.personal_route.relative_camera", side_effect=_rot_cam))
                stack.enter_context(patch("maapetit.agent.action.personal_route.ensure_fishing_rod_equipped", return_value=True))
                stack.enter_context(patch("maapetit.agent.action.personal_route.aim_and_cast_reticle", side_effect=aim_side_effect))
                if reel_side_effect is not None:
                    stack.enter_context(
                        patch("maapetit.agent.action.personal_route.finish_cast_and_reel", side_effect=reel_side_effect)
                    )
                return run_inland_lake_fishing(
                    world,
                    world,
                    dict(params),
                    fishing_vision=_DummyFishingVision(),
                    coastal_vision=_DummyCoastalVision(),
                    food_vision=_DummyFoodVision(),
                    dialogue_detector=_DummyDialogueDetector(),
                    network_guard=_DummyNetworkGuard(),
                    fish_detector_fn=fish_detector_fn,
                    stats_tracker=tracker,
                )
