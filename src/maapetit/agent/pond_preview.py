"""Local, opt-in pond inspection. Has no movement, rod or input adapter."""
from __future__ import annotations

import base64
from typing import Any
import json
import time
import cv2
import numpy as np

from maapetit.agent import personal
from maapetit.agent.diagnostics import ROOT, diagnostic_image
from maapetit.agent.file_io import read_json
from maapetit.agent.game_view import parse_game_frame
from maapetit.agent.inland_ai import get_inland_segmenter
from maapetit.agent.inland_fishing_vision import (
    detect_inland_fish_shadows, filter_castable_inland_fishes, pond_decision, route_rejection,
)
from maapetit.agent.navigation.pond_stairs import is_pond_route, pond_options, stair_evidence
from maapetit.agent.navigation.marked_route import requested_sign, marked_view, route_mask
from maapetit.agent.navigation.line_contour import plan_white_line_contour_2d
from maapetit.agent.navigation.summit import lane_heading, summit_plan, bank_geometry

FOLDER = ROOT / "debug" / "fish-personal"


def request():
    data = read_json(FOLDER / "preview.json")
    if (isinstance(data, dict) and isinstance(data.get("stamp"), (int, float))
            and abs(time.time()*1000-data["stamp"]) < 6000 and isinstance(data.get("options"), dict)
            and isinstance(data.get("key"), str) and 0 < len(data["key"]) <= 64):
        return data
    return None


def geometry():
    turn = personal.number("turn_px",180,35,220)
    slow = max(turn+15,personal.number("slow_px",330,90,385))
    return dict(warn=max(slow,personal.number("warn_px",400,130,440)),slow=slow,turn=turn,
                shore=personal.number("max_shore",220),offset=personal.number("max_offset",290),
                margin=personal.number("bank_margin",30,10,90),confidence=personal.number("confidence",30,10,90))


def observation(frame, plan, water, seen, accepted, approach, phase, marker=None):
    opts = personal.options()
    image, _ = diagnostic_image(frame)
    ok, jpeg = cv2.imencode(".jpg", cv2.resize(image, (896, 504)), [cv2.IMWRITE_JPEG_QUALITY, 80])
    if not ok:
        raise ValueError("无法编码预览")
    fish: list[dict[str,Any]] = []
    for f in seen[:24]:
        status, reason = pond_decision(f, water, accepted, approach)
        fish.append(dict(box=list(map(int, f.box)), x=round(f.cx), y=round(f.cy),
                         distance=round(f.dist_to_player), score=round(f.peak_contrast),
                         state=status, reason=reason, gold=bool(f.is_gold)))
    edges = []
    if water is not None:
        h, w = water.shape[:2]
        for line in cv2.findContours(water, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            if cv2.contourArea(line) > w*h*.005:
                edges.append([[round(x*1280/w), round(y*720/h)]
                              for x,y in cv2.approxPolyDP(line,w*.004,True).reshape(-1,2)])
    pts = [plan.seed_xy, plan.target_xy, plan.preview_xy] if plan.found else []
    heading = lane_heading(plan) if plan.found and personal.options().get("summit") else plan.bearing_deg
    params = geometry()
    banks = [bank_geometry(water,side) for side in (-1,1)]
    target = next((f for state in ("ready","approach") for a in accepted for f in fish
                   if f['state']==state and f['x']==round(a.cx) and f['y']==round(a.cy)),None)
    if opts.get("marked_route"):
        for item in fish:
            prefix = ("识别后拒绝 · " if item["state"]=="skip" else
                      "本帧选中 · " if item is target else "合格未选中 · ")
            item["reason"] = prefix+item["reason"]
    stand = None
    aim = None
    if target:
        side = 1 if target["x"]>640 else -1
        geo = banks[int(side>0)]
        shift = min(params["shore"],params["offset"],max(0,geo[2]-78)) if geo and target["state"]=="approach" else 0
        stand = [round(640+side*shift),450]
        aim = [target["x"],target["y"]]
    return dict(phase=phase,pondBase=is_pond_route(opts),fishBand=[151,526] if opts.get("marked_route") and opts.get("detection")=="box" else None,
                sign=opts.get("_route_sign"),signY=opts.get("_route_sign_y"),banks=banks,params=params,stand=stand,aim=aim,
                distance=personal.options().get("_end_px"), image=base64.b64encode(jpeg).decode("ascii"), fish=fish, edges=edges,
                road=[[round(x),round(y)] for x,y in pts], offset=round(plan.dist_to_line_px) if pts else None,
                heading=round(float(heading),1) if pts else None, end=bool(plan.at_dead_end),
                marker=marker is not None,
                ranges=[personal.number(k,d) for k,d in (("candidate",560),("normal",355),("side",395),("lower",520))])


def publish(key, data):
    # A single replace keeps pixels and geometry together without waiting on a reader.
    temporary = FOLDER / "view.tmp"
    try:
        temporary.write_text(json.dumps(dict(data, key=key, stamp=time.time()*1000),
                                        ensure_ascii=False, allow_nan=False),encoding="utf8")
        temporary.replace(FOLDER / "view.json")
    finally:
        temporary.unlink(missing_ok=True)


def patrol_frame(*args):
    opts = personal.options()
    if not opts or time.monotonic() < opts.get("_preview_next",0):
        return
    opts["_preview_next"] = time.monotonic()+.28
    try:
        req = request()
        if req and req.get("live"):
            publish(req["key"], observation(*args))
    except Exception as error:
        if not opts.get("_preview_error"):
            opts["_preview_error"] = True
            personal.trace(f"预览写入失败：{type(error).__name__}")


def inspect_frame(frame, options):
    variant = is_pond_route(options)
    if variant:
        options = pond_options(options)
        options.setdefault("confidence", 35)
    allowed = ("mode","detection","station_sign","end_sign","marked_route","line_count","fish_side","station_mode","ring","candidate", "normal", "side", "lower", "summit", "target_quality", "approach_shore",
               "warn_px","turn_px","slow_px","max_shore","max_offset","bank_margin","confidence")
    token = personal._options.set({k:options[k] for k in allowed if k in options})
    try:
        net = get_inland_segmenter(str(options.get("line_model","v7")))
        seg = net.segment(frame) if net is not None else None
        water = seg.water_mask if seg is not None and seg.water_px >= 2000 else None
        details = {}
        if options.get("ring"):
            from maapetit.agent.navigation.stations import ring_plan
            plan = ring_plan(frame,seg.white_line_mask if seg is not None else None,observation=details)
        elif options.get("marked_route"):
            center,plan,sign = marked_view(route_mask(frame,seg.white_line_mask if seg is not None else None),
                2 if options.get("line_count")=="double" else 1,options.get("fish_side")!="both")
            sign = requested_sign(sign,options.get("station_sign")=="plus",options.get("end_sign")=="equals")
            personal.options()["_route_axis"] = center.seed_xy[0] if center.found else 640
            personal.options()["_route_sign"] = sign.kind if sign else ""
            personal.options()["_route_sign_y"] = sign.y if sign else None
            details["marker"] = sign
        elif options.get("summit"):
            plan = summit_plan(frame, seg.white_line_mask if seg is not None else None, observation=details,turn_px=geometry()["turn"])
            personal.options()["_end_px"] = details.get("end_px")
        else:
            mask = seg.white_line_mask if seg is not None and seg.white_line_px >= 600 else None
            plan = plan_white_line_contour_2d(frame,seg_white_line_mask=mask,
                fuse_cv_white_line=options.get("line_model") == "v4" if variant else False)
        seen = detect_inland_fish_shadows(frame, conf_fish=geometry()["confidence"]/100,water_mask=water, use_inland_seg=water is None)
        accepted = filter_castable_inland_fishes(seen,target_quality=options.get("target_quality","all"))
        if options.get("marked_route"):
            accepted = [f for f in accepted if center.found and not route_rejection(
                f,water,center.seed_xy[0],int(options.get("fish_side")=="right"))]
        phase = "只读调参"
        if variant:
            signal = stair_evidence(frame) if options.get("wood_stairs", True) else ""
            phase += " · 鱼塘巡逻" + (f" · 木梯{signal}候选（未通行）" if signal else "")
        return observation(frame,plan,water,seen,accepted,options.get("approach_shore",not options.get("marked_route")),
                           phase,details.get("marker"))
    finally:
        personal._options.reset(token)


def inspect_loop(runtime) -> bool:
    """Capture only. Avoid bringing the game to the foreground during parameter editing."""
    raw_cache = None
    last_options = None
    was_frozen = False
    key = None
    misses = 0
    while not runtime.stopped:
        req = request()
        if not req:
            misses += 1
            if misses > 3:
                break
            runtime.sleep(.12)
            continue
        if req.get("live") or (key and key != req["key"]):
            break
        key = req["key"]
        misses = 0
        if req.get("freeze") and raw_cache is not None:
            if was_frozen and req["options"] == last_options:
                runtime.sleep(.15)
                continue
        else:
            job = runtime.controller.post_screencap()
            job.wait()
            if runtime.stopped:
                break
            viewport, raw = parse_game_frame(runtime.controller.cached_image if job.succeeded else None,
                                             runtime.display_profile)
            raw_cache = viewport.normalize(raw).copy()
        data = inspect_frame(raw_cache,req["options"])
        last_options = req["options"]
        was_frozen = data["frozen"] = bool(req.get("freeze"))
        try:
            publish(key, data)
        except PermissionError:
            pass
        runtime.sleep(.22)
    return True


def annotate_failure(frame, options):
    """Re-evaluate the failure frame even with the desktop preview closed."""
    v = inspect_frame(frame,options)
    image = frame[:,:,:3].copy()
    g = v["params"]
    def label(text,x,y,color=(255,255,255)):
        for width,c in ((4,(14,20,30)),(1,color)):
            cv2.putText(image,text,(x,y),cv2.FONT_HERSHEY_SIMPLEX,.55,c,width,cv2.LINE_AA)
    for edge in v["edges"]:
        cv2.polylines(image,[np.array(edge,np.int32)],True,(255,176,50),2)
    for i,(radius,minimum) in enumerate(zip(v["ranges"],[115,255,275,430])):
        c = [(255,219,30),(35,208,255),(25,145,255),(171,85,255)][i]
        cv2.circle(image[minimum:],(640,450-minimum),round(radius),c,2)
    for side,bank in zip((-1,1),[] if v.get("pondBase") else v["banks"]):
        if bank:
            top,bot,edge = bank
            cv2.line(image,(640,450),(640+side*edge,450),(40,240,110),3)
            for y in (top,bot,round(top+g["margin"]),round(bot-g["margin"])):
                cv2.line(image,(640,y),(640+side*590,y),(60,55,230),2)
        else:
            label("NO BANK",135 if side<0 else 1040,490,(80,75,255))
    limit = round(g["shore"])
    cv2.line(image,(640-limit,460),(640+limit,460),(255,240,180),2)
    for x in [640-g["offset"],640+g["offset"]]:
        cv2.line(image,(round(x),110),(round(x),680),(237,130,230),1)
    for key in (() if is_pond_route(options) else ("warn","slow","turn")):
        y=450-round(g[key])
        cv2.line(image,(485,y),(795,y),(50,150,255),2)
        label(key+" "+str(int(g[key])),800,y)
    if v["road"]:
        cv2.polylines(image,[np.array(v["road"],np.int32)],False,(255,255,255),4)
    cv2.drawMarker(image,(640,450),(0,255,255),markerSize=28,thickness=3)
    if v["stand"]:
        cv2.circle(image,tuple(v["stand"]),14,(255,0,255),3)
        cv2.arrowedLine(image,tuple(v["stand"]),tuple(v["aim"]),(255,0,255),2)
    for f in v["fish"]:
        x,y,w,h=f["box"]
        c = {"skip":(80,75,255),"ready":(60,245,100),"approach":(20,200,255)}[f["state"]]
        cv2.rectangle(image,(x,y),(x+w,y+h),c,3)
        label(f"{f['state']} {f['distance']}px {f['score']}%",min(1050,x),max(90,y-5),c)
    if v.get("fishBand"):
        top,bottom = v["fishBand"]
        cv2.rectangle(image,(2,top),(image.shape[1]-2,min(image.shape[0]-1,bottom)),(55,200,255),3)
    if v["signY"] is not None:
        y = round(v["signY"])
        cv2.line(image,(450,y),(830,y),(90,245,105),3)
        label(f"Mark: {v['sign']}",875,y)
    if v.get("pondBase"):
        label(f"Pond   lane {v['offset']}px   yaw {v['heading']}deg   stairs {'on' if options.get('wood_stairs',True) else 'off'}",18,28)
        label(f"Search / cast {v['ranges']}   confidence={g['confidence']}%",18,54)
    else:
        label(f"Road {v['offset']}px  yaw {v['heading']}deg   T={v['end']} distance={v['distance']}px   bank={g['shore']}  limit={g['offset']}",18,28)
        label(f"Search / cast {v['ranges']}   confidence={g['confidence']}%   clearance={g['margin']}px",18,54)
    return image


def _scene_fish(frame, mode):
    from maapetit.agent.coastal_vision import CoastalAdaptiveTracker, detect_fish_shadows
    from maapetit.agent.bazaar_fishing_vision import (
        detect_bazaar_canal_fish, segment_bazaar_canal, is_bazaar_canal_water,
    )
    if mode in ("fishing_bazaar_bridge","fishing_spot"):
        canal = segment_bazaar_canal(frame)
        if mode=="fishing_bazaar_bridge" or is_bazaar_canal_water(frame,water_mask=canal):
            return "街市河道", detect_bazaar_canal_fish(frame,water_mask=canal)
    return "海岸" if mode=="fishing_coastal" else "定点", detect_fish_shadows(frame,tracker=CoastalAdaptiveTracker())


def annotate_run_frame(frame, opts):
    mode = opts.get("mode")
    if mode not in ("fishing_spot","fishing_coastal","fishing_bazaar_bridge"):
        return annotate_failure(frame,opts)
    image = frame[:,:,:3].copy()
    _, fishes = _scene_fish(frame,mode)
    for fish in fishes:
        x,y,w,h = map(int,fish.box)
        cv2.rectangle(image,(x,y),(x+w,y+h),(50,222,200),3)
        cv2.putText(image,f"{fish.dist_to_player:.0f}px",(x,max(22,y-5)),
                    cv2.FONT_HERSHEY_SIMPLEX,.6,(50,222,200),2,cv2.LINE_AA)
    cv2.putText(image,f"{mode}   fish: {len(fishes)}",(20,35),
                cv2.FONT_HERSHEY_SIMPLEX,.7,(255,255,255),2,cv2.LINE_AA)
    return image


def inspect_scheme(runtime, options) -> bool:
    """A bounded read-only test. No input adapter, counters or statistics."""
    mode = options.get("mode")
    runtime.log("开始只读检测：不移动、不抛竿、不写入渔获。")
    index = 0
    live = options.get("live_inspect") is True
    while live or index < 3:
        if runtime.stopped:
            return False
        if hasattr(runtime, 'controller'):
            # Read the capture channel directly: never call foreground activation or input adapters.
            job = runtime.controller.post_screencap()
            job.wait()
            viewport, raw = parse_game_frame(runtime.controller.cached_image if job.succeeded else None,
                                             runtime.display_profile)
            frame = viewport.normalize(raw)
            personal.remember_game_frame(frame)
        else:
            frame = runtime.capture()
        if frame is None:
            runtime.log("测试失败：本轮未取得有效游戏画面。")
            return False
        if mode in ("fishing_spot","fishing_coastal","fishing_bazaar_bridge"):
            scene,fish = _scene_fish(frame,mode)
            info = f"{scene} · 识别鱼影 {len(fish)} 个"
        else:
            view = inspect_frame(frame,options)
            info = view.get("phase", "只读调参") + " · " + (f"白线偏移 {view['offset']}px" if view["road"] else "未识别白线")
            info += " · "+("；".join(f"{f['distance']}px {f['reason']}" for f in view["fish"]) or "未发现鱼影")
        index += 1
        personal.trace(f"只读检测 {index} · "+info)
        if live:
            import base64
            from maapetit.agent.diagnostics import diagnostic_image
            image, _ = diagnostic_image(annotate_run_frame(frame,options), full_frame=True)
            ok, jpg = cv2.imencode(".jpg",cv2.resize(image,(768,432)),[cv2.IMWRITE_JPEG_QUALITY,75])
            if ok:
                FOLDER.mkdir(parents=True, exist_ok=True)
                publish(options["_session"], {"image":base64.b64encode(jpg).decode("ascii")})
            time.sleep(.25)
        elif index < 3:
            time.sleep(.18)
    runtime.log("只读测试完成，识别结果见本轮调试日志。")
    return True
