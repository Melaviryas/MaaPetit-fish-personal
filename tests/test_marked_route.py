import cv2
import numpy as np

from maapetit.agent.navigation.marked_route import MarkedStation, RouteSign, in_fish_band, marked_view, route_mask


def scene(lines=2, station=(), bars=(), start=110):
    bgr = np.zeros((720, 1280, 3),np.uint8)
    bgr[:]=(65,100,120)
    for x in ([600,680] if lines==2 else [640]):
        cv2.line(bgr,(x,start),(x,704),(245,245,245),12)
    for y in (*station,*bars):
        cv2.line(bgr,(565,y),(715,y),(245,245,245),10)
    return bgr


def test_plus_is_station_on_both_route_kinds_and_scales():
    for n in (1,2):
        for w,h in ((1280,720),(2560,1440),(1920,1200)):
            center,lane,sign = marked_view(route_mask(cv2.resize(scene(n,station=(410,)),(w,h))),n,True)
            assert center.found and lane.found and sign is not None
            assert sign.kind == "station"
            assert abs(sign.y-410)<3
            assert (lane.seed_xy[0] > center.seed_xy[0]+30) == (n==2)


def test_double_bars_must_be_detached():
    _,_,sign = marked_view(route_mask(scene(bars=(347,399),start=419)))
    assert sign is not None and sign.kind=="end"
    _,_,sign = marked_view(route_mask(scene(station=(347,399))))
    assert sign is not None and sign.kind=="station"
    _,_,sign = marked_view(route_mask(scene(bars=(399,),start=419)))
    assert sign is not None and sign.kind=="unknown"


def test_station_trigger_rearmed_only_after_clear_and_side_order():
    s=MarkedStation()
    s.arrive(10,1,False)
    assert s.ready==11 and s.side==-1
    s.next_side(12,False)
    assert s.side==1
    s.next_side(14,False)
    assert s.side==0
    for _ in range(12):
        s.observe_clear(RouteSign("station",430))
    assert s.suppress
    for _ in range(4):
        s.observe_clear(None)
    assert not s.suppress
    s.arrive(20,1,True)
    assert s.side==1 and s.count==2


def test_search_band_is_fractional():
    for height in (720,1080,1200,1440,2160):
        assert not in_fish_band(height*.20,height)
        assert in_fish_band(height*.21,height)
        assert in_fish_band(height*.73,height)
        assert not in_fish_band(height*.74,height)


def test_neighboring_station_in_frame_does_not_keep_previous_station_locked():
    for lines in (1,2):
        s=MarkedStation()
        s.arrive(0,1,True)
        s.next_side(1,True)
        for y in range(430,510,10):
            _,_,sign = marked_view(route_mask(scene(lines,station=(y,y-280))),lines,True)
            s.observe_clear(sign)
            if y<=460:
                assert s.suppress
        assert not s.suppress
        _,_,next_sign = marked_view(route_mask(scene(lines,station=(430,))),lines,True)
        assert next_sign == RouteSign("station",430.)
        s.arrive(2,1,True)
        assert s.count==2


def test_return_first_station_can_rearm_while_already_visible():
    s=MarkedStation(suppress=True)
    for y in (140,160,180,200):
        s.observe_clear(RouteSign("station",y))
    assert not s.suppress


def crossing_frame(y, width, occlusion=""):
    """Synthetic road with the right-hand guide under the player's feet."""
    frame = np.zeros((720,1280,3),np.uint8)
    for x in (560,640):
        low,high = {"":(25,705), "short":(442,705), "split":(25,315),
                    "hidden":(0,0)}[occlusion]
        if high:
            cv2.line(frame,(x,low),(x,high),(245,245,245),10)
    if y:
        top = int(y)-4
        bottom = top+8+(y!=int(y))
        frame[top:bottom+1,600-width//2:600-width//2+width]=245
    return frame


def test_crossing_latched_before_sight_of_both_rails_is_lost():
    from maapetit.agent.navigation.marked_route import StationApproach
    for sequence in (
        [(244.5,162,""), (279.5,168,"short"), (353,102,"hidden"), (435.5,128,"split")],
        [(128.5,143,""), (168.5,149,"short"), (228,160,"hidden"),
         (293,170,"hidden"), (366,108,"hidden"), (449,134,"split")],
    ):
        approach = StationApproach()
        for i,(y,width,occ) in enumerate(sequence):
            mask = route_mask(crossing_frame(y,width,occ))
            center,follow,sign = marked_view(mask,2,True)
            assert (sign.kind if sign else None)=={"":"station","short":"unknown","hidden":None,"split":None}[occ]
            tracked = approach.observe(mask,center,follow,sign,i*.25,False)
            assert tracked == RouteSign("station",y) and not approach.waiting
            if occ=="split":
                recovered = approach.reacquire(mask,2,True)
                assert recovered and abs(recovered[1].seed_xy[0]-640)<1
        assert approach.hits==len(sequence)


def test_crossing_cannot_be_fabricated_by_a_stair_gap_raw_bar_or_old_frame():
    from maapetit.agent.navigation.marked_route import StationApproach
    def inspect(track, img, now):
        mask=route_mask(img)
        return track.observe(mask,*marked_view(mask,2,True),now,False)
    empty=crossing_frame(0,0,"hidden")
    track=StationApproach()
    assert inspect(track,crossing_frame(0,0),0.) is None
    assert inspect(track,empty,.2) is None and not track.hits
    assert inspect(track,crossing_frame(435,140,"hidden"),.3)==RouteSign("unknown",435.)
    assert track.waiting and not track.crossing
    assert inspect(track,empty,.5).kind=="unknown"
    for stale,shift,y in ((1.5,0,415),(.2,170,415),(.2,0,130)):
        t=StationApproach()
        inspect(t,crossing_frame(340,159),0.)
        failed=inspect(t,np.roll(crossing_frame(y,130,"hidden"),shift,axis=1),stale)
        assert failed.kind=="unknown" and t.waiting
        end=inspect(t,scene(bars=(347,399),start=419),stale+.15)
        assert end.kind=="end" and not t.hits


def test_real_patrol_loop_brakes_twice_without_stair_bypass_or_duplicate():
    from unittest.mock import patch
    from maapetit.agent import personal
    from maapetit.agent.action import inland_lake_fishing as ilf
    from .test_inland_lake_fishing import InlandLakeFishingLoopTests
    from .test_tree_chopping import _VirtualTileWorld
    frames = [crossing_frame(*values) for values in (
        (0,0,""), (244.5,162,""), (279.5,168,"short"), (353,102,"hidden"), (435.5,128,"split"),
        (128.5,143,""), (168.5,149,"short"), (228,160,"hidden"), (293,170,"hidden"),
        (366,108,"hidden"), (449,134,"split"), (0,0,""),
    )]
    def forbidden(*args,**kw):
        raise AssertionError("route test must not cast")
    for mode in ("route",None):
        world=_VirtualTileWorld({(0,y):"path" for y in range(-16,12)},route_style="line")
        i = calls = 0
        scans = []
        def capture():
            nonlocal i,calls
            calls += 1
            assert calls<85, world.logs
            if ord("W") in world._active_key_codes:
                i = min(i+1,len(frames)-1)
            return frames[i].copy()
        def fish(_frame):
            assert ord("W") not in world._active_key_codes
            scans.append(i)
            return []
        options: dict[str,object]=dict(summit=True,marked_route=True,line_count="double",fish_side="right",
                     test_mode=mode,enable_sprint=False,max_grid_steps=7,failure_images=False,
                     auto_eat=False)
        token=personal._options.set(options)
        try:
            with patch.object(world,"capture",side_effect=capture), \
                 patch.object(ilf.task_time,"monotonic",side_effect=lambda:100.+calls*.25), \
                 patch.object(ilf,"_dismiss_known_pond_popup",return_value=False), \
                 patch.object(ilf,"_guard_patrol_frame",side_effect=lambda rt,ad,p,f,**kw:("ok",f)):
                result=InlandLakeFishingLoopTests()._run_world(world,params=options,
                    fish_detector_fn=forbidden if mode else fish,aim_side_effect=forbidden)
            assert result.succeeded and result.casts==0, world.logs
            assert len([msg for msg in world.logs if "＋ 第" in msg])==2,world.logs
            assert not any("过梯" in msg for msg in world.logs)
            assert scans==([] if mode else [4]*3+[10]*3), scans
        finally:
            personal._options.reset(token)


def test_processed_bar_stays_suppressed_during_occlusion_and_parallel_bars_require_review():
    from maapetit.agent.navigation.marked_route import StationApproach
    approach = StationApproach()
    mask = route_mask(crossing_frame(355,160))
    approach.observe(mask,*marked_view(mask,2,True),0.,False)
    ambiguous = route_mask(crossing_frame(427,135,"hidden"))
    ambiguous[372:382,530:670]=255
    sign=approach.observe(ambiguous,*marked_view(ambiguous,2,True),.2,False)
    assert sign and sign.kind=="unknown" and approach.waiting
    mask=route_mask(crossing_frame(427,135,"hidden"))
    assert approach.observe(mask,*marked_view(mask,2,True),.33,False)==RouteSign("station",427.)
    approach.finish()
    station=MarkedStation(suppress=True)
    for i in range(8):
        sign=approach.observe(mask,*marked_view(mask,2,True),1.+.15*i,station.suppress)
        station.observe_clear(sign)
        assert station.suppress and not approach.hits


def test_stale_track_relocks_only_on_real_crossing_and_same_road():
    from maapetit.agent.navigation.marked_route import StationApproach
    for y, shift, occ, accepted in ((315,0,"",True),(315,0,"hidden",False),(315,65,"",False),(140,0,"",False)):
        track = StationApproach()
        mask = route_mask(crossing_frame(244,160))
        track.observe(mask,*marked_view(mask,2,True),0.,False)
        mask = route_mask(np.roll(crossing_frame(y,160,occ),shift,axis=1))
        sign = track.observe(mask,*marked_view(mask,2,True),.85,False)
        assert sign and (sign.kind == "station") == accepted
        assert track.waiting != accepted
