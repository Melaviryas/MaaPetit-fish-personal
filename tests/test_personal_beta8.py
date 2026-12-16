"""Check the isolated task surface without a window or an input adapter."""
from pathlib import Path
import json

from maapetit import mcp
from maapetit.agent.action.personal_route import _active_personal_route


def test_public_fishing_surface_matches_auto_flow():
    root = Path(__file__).resolve().parents[1]
    presets = json.loads((root / "tasks/Presets.json").read_text(encoding="utf-8"))["preset"]
    exposed = [task["name"] for task in mcp.list_tasks({})]
    assert exposed == [preset["task"][0]["name"] for preset in presets] == [
        "fishing_coastal", "fishing_bazaar_bridge", "fishing_inland_lake", "fishing_summit", "fishing_ring"
    ]


def test_retired_and_ambiguous_routes_cannot_move_the_player():
    assert not _active_personal_route({})
    assert not _active_personal_route({"summit": True})
    assert not _active_personal_route({"summit": True, "right_lane": True, "marked_route": True})
    assert not _active_personal_route({"summit": True, "ring": True, "marked_route": True})
    assert _active_personal_route({"mode": "fishing_ring", "summit": True, "ring": True})
    assert _active_personal_route({"mode": "fishing_summit", "summit": True, "marked_route": True})


def test_agent_exposes_only_fishing_and_support_nodes():
    from maapetit.agent import main  # noqa: F401
    from maapetit.agent.registration import _ACTION_TYPES
    root = Path(__file__).resolve().parents[1]
    allowed = {
        "maapetit.auto_cook",
        "LogMessageAction", "PressConfiguredKeyAction", "maapetit.click_recognized",
        "maapetit.close_game", "maapetit.start_game", "maapetit.game_key",
        "maapetit.exploration", "maapetit.feature_settings",
        "maapetit.coastal_fishing", "maapetit.bazaar_bridge_fishing",
        "maapetit.inland_lake_fishing", "maapetit.personal_route",
        "maapetit.summit_test", "maapetit.pond_preview",
        "maapetit.clear_cast_aim_cache", "maapetit.cast_aim_mapping_diagnostic",
    }
    custom = set()
    for pipeline in (root / "resource" / "pipeline").glob("*.json"):
        custom.update(node["custom_action"] for node in json.loads(pipeline.read_text(encoding="utf-8")).values()
                      if node.get("action") == "Custom")
    assert custom <= allowed
    assert custom <= _ACTION_TYPES.keys()
    assist = json.loads((root / "tasks/Exploration.json").read_text(encoding="utf-8"))
    assert set(assist["option"]) == {"AssistDialogue", "AssistAutoJump", "AssistAutoSprint", "AssistAutoEat",
                                    "AssistFishing", "AssistHarvestStats", "AssistFootprints"}
