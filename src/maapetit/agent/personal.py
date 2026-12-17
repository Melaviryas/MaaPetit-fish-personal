"""Per-run settings. Context isolation keeps the resident helper and old tasks independent."""
import json
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
import re
from uuid import uuid4
from contextvars import ContextVar
from functools import wraps
from math import isfinite
from typing import Callable, Any, cast

from maapetit.agent.client_config import parse_custom_param

_options: ContextVar[dict[str,Any]] = ContextVar("personal_fishing", default={})


@dataclass
class RunEvidence:
    # Keep only successful, normalized game captures from this action. The
    # finalizer must not ask for a new screencap once focus/stop has changed.
    frames: deque[tuple[Any,str]] = field(default_factory=lambda: deque(maxlen=4))
    stopped: bool = False
    protective_stop: bool = False
    reason: str = ""
    last_message: str = ""
    deadline: float = 0
    expired: bool = False


_evidence: ContextVar[RunEvidence | None] = ContextVar("personal_run_evidence", default=None)


def remember_game_frame(frame) -> None:
    record = _evidence.get()
    if record is not None and options().get("failure_images",True) and frame is not None and frame.size:
        record.frames.append((frame, datetime.now().strftime("%H:%M:%S.%f")[:-3]))


def remember_message(text: str, stopped: bool) -> None:
    record = _evidence.get()
    if record is not None:
        event('message',text)
        record.stopped |= stopped
        record.last_message = text
        if re.search(r"失败|丢失|未识别|异常|缺少|无法|超时|保护停|无位移", text):
            record.reason = text


def personal_run[F: Callable[..., Any]](fn: F) -> F:
    @wraps(fn)
    def scoped(self, context, argv):
        settings = dict(parse_custom_param(argv.custom_action_param))
        token = _options.set(settings if settings.get("fish_personal") else {})
        record = RunEvidence() if enabled() else None
        guard = _evidence.set(record)
        completed = False
        try:
            if record is not None:
                if settings.get("test_mode"):
                    record.deadline = time.monotonic() + 600
                key = settings.get("run_id")
                settings["_session"] = key if isinstance(key,str) and re.fullmatch(r"[a-f0-9]{32}",key) else uuid4().hex
                if settings.get("scheduled") and not key and not settings.get("test_mode"):
                    snapshot = {k: v for k, v in settings.items() if not k.startswith("_")
                                and not re.search("path|folder|directory|_dir$|token|secret|password", k, re.I)
                                and isinstance(v, (str, int, float, bool))}
                    event("start", "定时任务：已载入钓鱼参数", scheduled=snapshot)
                else:
                    event("start", "已载入钓鱼参数")
            result = fn(self, context, argv)
            completed = bool(result)
            if record is not None and test_expired():
                return False
            return result
        except Exception as exc:
            if record is not None:
                from maapetit.agent.task_control import TaskStopped
                if isinstance(exc,TaskStopped):
                    if str(exc).startswith("任务已停止："):
                        record.protective_stop = True
                        record.reason = str(exc)
                    else:
                        record.stopped = True
                if not record.reason:
                    record.reason = f"操作异常：{type(exc).__name__}"
            raise
        finally:
            try:
                if record is not None:
                    # A screenshot validation failure stops the tasker. Some
                    # fishing loops catch NavigationError and return normally,
                    # so the outer wrapper may not see the original TaskStopped.
                    from maapetit.agent.task_control import active_session
                    session = active_session()
                    frame_failure = session.frame_failure if session is not None else None
                    if frame_failure:
                        record.protective_stop = True
                        record.reason = frame_failure
                    if record.expired:
                        record.protective_stop = True
                        record.reason = "测试到达 10 分钟上限，已停止并释放按键"
                    if record.protective_stop:
                        record.stopped = False
                        completed = False
                    else:
                        record.stopped |= bool(getattr(getattr(context,"tasker",None),"stopping",False))
                    if settings.get("test_mode") == "route" and session is not None:
                        session.release_inputs()
                    _finish_evidence(record,completed)
            except Exception as exc:
                # Never replace TaskStopped or turn a successful task into an
                # error because the local diagnostic directory was unavailable.
                event("finish",f"截图不可用：{type(exc).__name__}",images=[],missing=True)
            finally:
                _evidence.reset(guard)
                _options.reset(token)
    return cast(F,scoped)


def test_expired() -> bool:
    record = _evidence.get()
    if record is None or not record.deadline:
        return False
    if time.monotonic() >= record.deadline:
        record.expired = True
    return record.expired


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
    if periodic and not opts.get("trace_frames"):
        now = time.monotonic() if opts.get('test_mode') == 'inspect' else task_time.monotonic()
        if now - opts.get("_last_trace", -100) < 1:
            return
        opts["_last_trace"] = now
    event("debug", text)


def capture_failure(frames, reason):
    """Record the cause; flush one consistent set when the action has ended."""
    record = _evidence.get()
    if record is not None:
        record.reason = str(reason)
        trace("诊断节点："+record.reason)


def _finish_evidence(record: RunEvidence, completed: bool):
    from maapetit.agent.diagnostics import save_image, ROOT
    import cv2
    opts = options()
    failed = not (completed or record.stopped)
    reason = ("手动停止" if record.stopped else
              (record.reason or record.last_message or "保护停止，未返回详细原因") if failed
              else record.last_message or "正常完成")
    enabled_images = bool(opts.get("failure_images",True))
    # Do not duplicate a missing "before" frame to fill a four-slot display.
    shots = list(record.frames)[-4 if failed else -1:]
    files = []
    final = ""
    for i, (raw, captured_at) in enumerate(shots,start=4-len(shots)):
        label = ("BEFORE","CHECK 1","CHECK 2","FINAL")[i]
        image = raw.copy()
        if opts.get("annotate_images",True):
            try:
                from maapetit.agent.pond_preview import annotate_run_frame
                image = annotate_run_frame(raw,opts)
            except Exception as exc:
                event("debug",f"视觉标注不可用，保留轮次与时间：{type(exc).__name__}")
            cv2.rectangle(image,(10,652),(775,698),(20,20,20),-1)
            status = "STOP" if record.stopped else "FAIL" if failed else "DONE"
            text = f"{i+1}/4 {label}" if failed else label
            cv2.putText(image,f"{text}   {status}   {captured_at}   {opts['_session'][:10]}",
                        (22,682),cv2.FONT_HERSHEY_SIMPLEX,.69,(255,255,255),2,cv2.LINE_AA)
        name = f"{opts['_session']}-{i}.jpg"
        try:
            save_image(ROOT / "debug" / "fish-personal" / name, image, full_frame=True)
        except (ValueError,OSError,cv2.error) as exc:
            event("debug",f"第 {i+1} 张保存失败：{type(exc).__name__}")
            continue
        files.append(name)
        if i==3:
            final=name
        event("image", ("最终游戏帧" if i==3 else f"停止前第 {3-i} 帧")+" · "+captured_at,file=name)
    expected = (4 if failed else 1) if enabled_images else 0
    note = ("截图已关闭" if not enabled_images else "未取得本轮最终游戏画面" if not final
            else f"留图 {len(files)}/{expected} 张"+("，缺少可用前帧" if len(files)<expected else ""))
    event("finish",reason+"；"+note,images=files,final=final,missing=len(files)<expected,
          outcome="stopped" if record.stopped else "failed" if failed else "completed")
