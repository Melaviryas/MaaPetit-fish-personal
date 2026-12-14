import numpy as np
import cv2
from maapetit.agent.navigation.summit import summit_plan, SummitGuard
from maapetit.agent.navigation.line_contour import LineContour2DPlan
from maapetit.agent.fishing_stop import parse_fishing_stop_policy, FishingStopController


def road():
    frame = np.zeros((720,1280,3), np.uint8)
    for x in [610,710]:
        cv2.line(frame,(x,120),(x,610),(245,245,245),14)
    return frame


def test_pair_and_marker():
    frame = road()
    assert abs(summit_plan(frame).seed_xy[0]-660)<2
    assert not summit_plan(frame).at_dead_end
    single = frame.copy()
    single[:,665:]=0
    assert not summit_plan(single).found
    for y in (235,335):
        cv2.line(frame,(560,y),(760,y),(245,245,245),14)
    assert not summit_plan(frame).at_dead_end
    frame[:225]=0
    frame[290:325]=0
    assert summit_plan(frame).at_dead_end
    frame[225:250]=0
    assert not summit_plan(frame).at_dead_end


def test_stairs_and_relock():
    guard = SummitGuard()
    lost,found,end = (LineContour2DPlan(*flags) for flags in [(False,False),(True,False),(True,True)])
    assert guard.observe(lost,0,True,6)=='straight'
    assert [guard.observe(found,i/10,True,6) for i in range(1,4)]==['hold','hold','track']
    assert [guard.observe(end,i,False,0) for i in range(1,4)]==['hold','hold','turn']
    assert guard.observe(end,3.1,True,5)!='turn'
    assert guard.observe(lost,6.1,True,5)=='stop'
    for i in range(12):
        guard.observe(found,7+i/10,True,5)
    assert not guard.locked


def test_stall_guard():
    g=SummitGuard(corrections=1)
    plan=LineContour2DPlan(True,False)
    assert [g.observe(plan,t,True,0) for t in (0,2,3,5)]==['track','correct','track','stop']


def test_unlimited_spot():
    t=[0.]
    policy=parse_fishing_stop_policy({'fish_personal':True,'no_catch_stop_minutes':1},mode='spot')
    assert not policy.uses_legacy_cast_cap
    ctrl=FishingStopController(policy,now_fn=lambda:t[0])
    ctrl.start()
    t[0]=50
    ctrl.note_catch()
    t[0]=90
    assert ctrl.check(1) is None
    t[0]=111
    assert ctrl.check(1)


def test_repeated_end_does_not_walk_past_marker():
    guard = SummitGuard(locked=True)
    marker=LineContour2DPlan(True,True)
    assert guard.observe(marker,1,False,0)=='hold'
    assert guard.observe(marker,4,False,0)=='stop'
    for i in range(20):
        guard.observe(LineContour2DPlan(True,False),5+i,True,0)
    assert guard.locked
