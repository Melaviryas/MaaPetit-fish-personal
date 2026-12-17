"""Navigation-only entry points. No fallback to a fishing action if unavailable."""
from typing import Any
from maapetit.agent import personal
from maapetit.agent.daily.runtime import Runtime
from maapetit.agent.task_control import task_time


def route_only(context, argv, options: dict[str, Any]) -> bool:
    if options.get("test_mode") != "route":
        return False
    mode = options.get("mode")
    if mode == "fishing_coastal":
        # Never let a malformed request silently enter the casting loop.
        from maapetit.agent.action.coastal_fishing import CoastalFishingAction
        if options.get("patrol_only") is not True or options.get("pier_shuttle_test"):
            return False
        return bool(CoastalFishingAction().run_native(context, argv))
    if mode == "fishing_bazaar_bridge":
        return bridge_route(Runtime(context))
    if mode == "fishing_inland_lake":
        return pond_route(Runtime(context),options)
    return False


def bridge_route(runtime: Runtime) -> bool:
    from maapetit.agent.action import bazaar_bridge_fishing as m
    adapter = runtime._foreground_input()
    localizer = m.BazaarBridgeLocalizer()
    action = m.BazaarBridgeFishingAction()
    if not localizer.ready:
        runtime.log("测试失败：未载入星空街市桥梁定位图集")
        return False
    m.pitch_to_top_down(runtime, adapter, m._BAZAAR_MODE_CONFIG, steps=7, dy_step=200)
    pose = action._acquire_initial_pose(runtime, adapter, localizer)
    if pose is None:
        runtime.log("测试失败：未能定位拱桥起点")
        return False
    first = 0 if pose.y < 0 else 1
    for bank in (first, 1-first):
        plan = m._BANK_PLANS[bank]
        for spot in plan["spots"]:
            if runtime.stopped:
                return False
            pose = action._navigate_to_spot(runtime,adapter,localizer,pose,spot_x=spot["x"],
                spot_y=spot["y"],approach_y=plan["approach_y"],bank_yaw=plan["yaw"],approach_x=spot.get("approach_x"))
            if pose is None:
                runtime.log(f"测试失败：前往 {spot['label']} 时丢失拱桥定位")
                return False
            runtime.log(f"仅巡逻：抵达 {spot['label']}")
        if runtime.stopped:
            return False
        pose = action._cross_bridge_to_opposite_bank(runtime,adapter,localizer,pose,approach_y=plan["approach_y"],
            entrance_xy=plan["entrance"],exit_xy=plan["cross_exit"],bank_yaw=plan["yaw"],opposite_yaw=plan["opposite_yaw"])
        if pose is None:
            runtime.log("测试失败：过桥后未恢复拱桥定位")
            return False
    runtime.log("完成两岸四点与两次过桥，仅巡逻结束")
    return True


def pond_route(runtime: Runtime, options: dict[str,Any]) -> bool:
    from maapetit.agent.action import inland_lake_fishing as m
    from maapetit.agent.navigation.pond_stairs import PondStairs, end_frames, is_pond_route
    adapter = runtime._foreground_input()
    model = m.normalize_inland_line_model(options.get("line_model"))
    net, active, _ = m._resolve_inland_segmenter(model, inland_segmenter=None,
        fish_detector_fn=None, runtime=runtime)
    rise, sunset, _ = m.parse_sun_hours(options.get("sunrise"),options.get("sunset"))
    align = bool(options.get("align_camera",True))
    turn = options.get("route_end_mode") != "stop"
    def plan(frame):
        seg = net.segment(frame) if net is not None else None
        mask = seg.white_line_mask if seg is not None and seg.white_line_px >= 600 else None
        return m.plan_white_line_contour_2d(frame,seg_white_line_mask=mask,
            preferred_side_sign=patrol.preferred_side_sign,fuse_cv_white_line=active=="v4")
    patrol = m._ContinuousLinePatrol(plan_fn=plan, camera_move_fn=m.relative_camera,
        sunrise_h=rise, sunset_h=sunset,dead_end_confirm_ticks=end_frames(active, m.DEAD_END_CONFIRM_TICKS))
    stairs = PondStairs.for_run(options)
    if is_pond_route(options):
        runtime.log(f"仅巡逻 · 直线折返使用鱼塘白线规划，木梯通行{'开' if stairs else '关'}，不找鱼、不抛竿。")
    turns = 0
    try:
        ok, reason, _, _ = patrol.startup(runtime,adapter,align_camera=align)
        if not ok:
            runtime.log(f"测试失败：无法建立起点白线（{reason}）")
            return False
        while not runtime.stopped:
            patrol.refresh_lighting()
            frame = runtime.capture()
            if frame is None:
                runtime.log("仅巡逻停止：未取得有效画面。")
                return False
            view = plan(frame)
            if stairs is not None:
                action = stairs.step(runtime, adapter, patrol, frame, view, task_time.monotonic())
                if action == "stop":
                    return False
                if action != "pass":
                    continue
            status,_ = patrol.step(runtime,adapter,frame,view,now=task_time.monotonic(),
                align_camera=align,loop_at_end=turn,has_fish_candidate=False,enable_sprint=bool(options.get("enable_sprint",True)))
            personal.trace(f"仅巡逻 · {status} · 偏移 {view.dist_to_line_px:.0f}px",periodic=True)
            if status == "turned_around":
                turns += 1
                if turns < 2:
                    runtime.log("白线终点掉头，开始返程")
                    continue
            if status in ("turned_around","route_end"):
                runtime.log("完成鱼塘白线路线")
                return True
            if status not in ("moved","pivoted"):
                runtime.log("测试失败："+{"line_lost":"丢失白线","corner_needs_camera":"弯道需要自动调整镜头"}.get(status,status))
                return False
        return False
    finally:
        patrol.close(adapter)
