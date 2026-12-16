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
