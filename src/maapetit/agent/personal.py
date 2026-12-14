"""Per-run settings. Context isolation keeps the resident helper and old tasks independent."""
from contextvars import ContextVar
from functools import wraps
from math import isfinite
from typing import Callable, Any, cast

from maapetit.agent.client_config import parse_custom_param

_options: ContextVar[dict[str,Any]] = ContextVar("personal_fishing", default={})


def personal_run[F: Callable[..., Any]](fn: F) -> F:
    @wraps(fn)
    def scoped(self, context, argv):
        settings = parse_custom_param(argv.custom_action_param)
        token = _options.set(settings if settings.get("fish_personal") else {})
        try:
            return fn(self, context, argv)
        finally:
            _options.reset(token)
    return cast(F,scoped)


def options() -> dict[str,Any]:
    return _options.get()


def enabled() -> bool:
    return bool(_options.get())


def number(key, default, low=1, high=2000):
    raw = _options.get().get(key,default)
    return float(raw) if isinstance(raw,(float,int)) and isfinite(raw) and low<=raw<=high else default


def screenshot():
    if _options.get().get("auto_radiant_screenshot"):
        from maapetit.agent.fishing_vision import radiant_screenshot_dir
        return radiant_screenshot_dir(None)
    return None


def progress(runtime, catches):
    from maapetit.agent.task_control import task_time
    opts = _options.get()
    if not opts:
        return
    interval = number("notice_minutes",0,0,9999)*60
    now = task_time.monotonic()
    start = opts.setdefault("_personal_start",now)
    if interval and now-opts.get("_personal_last",start)>=interval:
        runtime.log(f"钓鱼进度：已运行 {int((now-start)/60)} 分钟，成功钓获 {catches} 条。")
        opts["_personal_last"] = now
