"""Per-run settings. Context isolation keeps the resident helper and old tasks independent."""
import json
from uuid import uuid4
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
            if enabled():
                settings["_session"] = uuid4().hex
                event("start", "已载入钓鱼参数")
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

def event(kind, text, **data):
    opts = options()
    if not opts.get("_session") or (kind == "debug" and not opts.get("fish_debug", True)):
        return
    payload = dict(session=opts["_session"], kind=kind, text=text, **data)
    try:
        print("MP041 " + json.dumps(payload, ensure_ascii=True), flush=True)
    except (OSError, ValueError):
        pass


def caught(name):
    event("catch", name or "")


def trace(text, *, periodic=False):
    from maapetit.agent.task_control import task_time
    if not enabled():
        return
    opts = options()
    now = task_time.monotonic()
    if periodic and not opts.get("trace_frames"):
        if now - opts.get("_last_trace", -100) < 1:
            return
        opts["_last_trace"] = now
    event("debug", text)


def capture_failure(frames, reason):
    from maapetit.agent.diagnostics import save_image, ROOT
    opts = options()
    if not opts.get("failure_images", True) or not opts.get("_session"):
        return
    try:
        for index, sample in enumerate(frames[-4:]):
            frame, plan = sample[:2]
            phase = sample[2] if len(sample)>2 else ""
            if frame is None:
                continue
            if opts.get("annotate_images",True):
                from maapetit.agent.pond_preview import annotate_failure
                try:
                    frame = annotate_failure(frame,opts)
                    if phase:
                        import cv2
                        from datetime import datetime
                        label = ("BEFORE","FIRST FAILURE","RECHECK","RESULT")[index]
                        cv2.rectangle(frame,(12,frame.shape[0]-48),(660,frame.shape[0]-12),(25,25,25),-1)
                        cv2.putText(frame,f"{index+1}/4 {label} {datetime.now():%H:%M:%S}",
                            (22,frame.shape[0]-23),cv2.FONT_HERSHEY_SIMPLEX,.66,(255,255,255),2)
                except Exception as exc:
                    trace(f"标注失败，保留遮挡原图：{type(exc).__name__}")
            filename = f"{opts['_session']}-{index}.jpg"
            save_image(ROOT / "debug" / "fish-personal" / filename, frame, full_frame=True)
            event("image", (phase+"：" if phase else "")+reason, file=filename)
    except (OSError, ValueError) as exc:
        trace(f"截图保存失败：{type(exc).__name__}")
