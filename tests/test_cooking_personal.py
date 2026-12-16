from contextlib import nullcontext
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from maapetit.agent.action import cooking as cook


@pytest.mark.parametrize("value", ["", " ", 0, -1, 1.2, False, True, None, "5", 2147483648])
def test_custom_rounds_rejected(value):
    with pytest.raises(ValueError):
        cook.checked_rounds(value, True)


@pytest.mark.parametrize("value", [0, 5, 10, 15, 20, 50, 2147483647])
def test_rounds_reach_loop(value):
    args = SimpleNamespace(custom_action_param=json.dumps(dict(max_rounds=value, custom_rounds=value > 20)))
    with patch.object(cook, "CookingRuntime"), patch.object(cook, "run_auto_cook_loop") as loop:
        loop.return_value = cook.AutoCookResult(True, value, "max_rounds_reached", 0, 0)
        cook.AutoCookAction.run.__wrapped__(cook.AutoCookAction(), None, args)
        assert loop.call_args.kwargs["max_rounds"] == value


@pytest.mark.parametrize("failure", [cook.FocusLost(), cook.TaskStopped("停止")])
def test_focus_and_stop_abort_before_input(failure):
    args = SimpleNamespace(custom_action_param='{"max_rounds":0}')
    session = Mock()
    session.continuous_foreground.return_value = nullcontext()
    with patch.object(cook, "active_session", return_value=session), patch.object(cook, "CookingRuntime") as runtime:
        rt = runtime.return_value
        rt.stopped = False
        rt.capture.side_effect = failure
        try:
            assert not cook.AutoCookAction.run.__wrapped__(cook.AutoCookAction(), None, args)
        except cook.TaskStopped:
            assert isinstance(failure, cook.TaskStopped)
        session.continuous_foreground.assert_called_once()
        rt.click.assert_not_called()
        rt.press_key.assert_not_called()
        rt.report.assert_called_once()
