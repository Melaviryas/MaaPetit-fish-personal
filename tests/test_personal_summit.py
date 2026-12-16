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


def test_isolated_marker_and_noise():
    blank = np.zeros_like(road())
    for y in (235,335):
        for x in (590,690):
            cv2.line(blank,(x-46,y),(x+46,y),(255,255,255),12)
            cv2.line(blank,(x,y),(x,y+25),(255,255,255),12)
    blank[345:380,672:705] = 0
    marker = summit_plan(blank)
    assert marker.at_dead_end and not marker.found
    guard=SummitGuard()
    lost=LineContour2DPlan(False,False)
    actions=[guard.observe(f,i/10,False,0) for i,f in enumerate([marker,lost,marker,lost,marker])]
    assert actions == ['hold','hold','hold','hold','turn']
    for y in (235,335):
        for x in (590,690):
            cv2.line(blank,(x,y-30),(x,y),(255,255,255),12)
    assert not summit_plan(blank).at_dead_end


def test_review_direction_and_cooldown():
    from maapetit.agent.navigation.summit import BankReview
    review=BankReview()
    for x,other in [(300,915),(915,300)]:
        review.start(x,10,.4,3)
        assert review.ready == 10.4 and review.remaining == 3
        assert review.accepts(other) and not review.accepts(x)
        review.finish(11)
        assert not review.side and review.blocked_until == 12.5


def test_end_approach_uses_two_rows_and_guarded_phases():
    from maapetit.agent.navigation.summit import EndApproach
    approach = EndApproach(350,280,110)
    for n,(distance,expected) in enumerate(((360,"road"),(318,"warn"),(260,"walk"),(145,"walk"),(95,"end"))):
        frame = np.zeros_like(road())
        for x in (590,690):
            for y in (362-distance,450-distance):
                cv2.line(frame,(x-46,y),(x+46,y),(255,255,255),11)
                cv2.line(frame,(x,y),(x,y+35),(255,255,255),11)
            cv2.line(frame,(x,450-distance),(x,610),(255,255,255),11)
        info = {}
        plan = summit_plan(frame,turn_px=110,observation=info)
        assert abs(info["end_px"]-distance)<2
        assert plan.at_dead_end == (expected=="end")
        assert approach.observe(info["end_px"],n*.12,plan.found)==expected
    gap=EndApproach()
    assert gap.observe(None,0,False)=="road"
    assert gap.observe(230,1,False)=="wait"
    assert gap.observe(230,2.5,False)=="lost"


def test_no_approach_on_cross_path_or_neighbouring_row():
    from types import SimpleNamespace
    from maapetit.agent.navigation.summit import safe_bank
    water=np.zeros((720,1280),np.uint8)
    water[130:330,790:]=255
    water[410:670,790:]=255
    assert safe_bank(SimpleNamespace(cx=930,cy=530),water)
    assert not safe_bank(SimpleNamespace(cx=910,cy=270),water)
    assert not safe_bank(SimpleNamespace(cx=930,cy=530),water,margin=50)
    water[420:500,:]=0
    assert not safe_bank(SimpleNamespace(cx=930,cy=530),water)


def test_reverse_requires_post_pitch_lock_and_honours_retry_limit():
    from maapetit.agent.navigation.summit import reverse_lock
    from types import SimpleNamespace
    runtime=SimpleNamespace(controller=None,stopped=False,capture=road,sleep=lambda _:None)
    turns=[];fixes=[];traces=[];samples=[]
    def camera(ctrl,dx,dy):
        turns.append(dx)
    def pitch(*args,**kwargs):
        fixes.append(len(turns))
    def planner(img):
        if sum(turns)<3000:
            return LineContour2DPlan(False,True)
        return summit_plan(img)
    assert reverse_lock(runtime,None,camera,planner,pitch,traces.append,samples)
    assert len(fixes)==1 and len(traces)==4 and len(samples)==4
    assert abs(sum(turns)/17.2 - 180) < 8
    turns.clear()
    assert not reverse_lock(runtime,None,camera,lambda _:LineContour2DPlan(False,True),
                            pitch,traces.append,samples,retries=0)
    assert len(turns)==33


def test_stations_and_ring():
    from maapetit.agent.navigation.stations import Stations, facing_keys, ring_plan
    wm=np.zeros((720,1280),np.uint8)
    wm[300:620,:515]=wm[300:620,765:]=255
    route=Stations(True)
    assert route.arrived(wm,None,0,3)
    route.begin()
    assert route.side==-1
    route.empty=3
    assert not route.advance(3) and route.side==1
    route.empty=3
    assert route.advance(3) and route.stage=="B"
    frame=np.zeros_like(road())
    cv2.line(frame,(640,430),(640,690),(255,255,255),12)
    info={}
    assert ring_plan(frame,observation=info).found and "corner" not in info
    cv2.line(frame,(640,430),(980,430),(255,255,255),12)
    assert ring_plan(frame,observation=info).found and abs(info["corner"]-20)<3
    assert [route.arrived(wm,info["corner"],0,3) for _ in range(3)]==[False,False,True]
    route.begin()
    route.attempts=2
    assert route.advance(3) and route.stage=="C"
    assert route.arrived(wm,None,0,3)
    assert facing_keys("WSA/WSD",1)==("forward","backward","right")
    assert facing_keys("SWA/SWD",-1)==("backward","forward","left")
    assert facing_keys("SA/SD",-1)==("backward","left")


def test_exit_progress_needs_real_motion_and_survives_stair_gap():
    g=SummitGuard(locked=True)
    plan=summit_plan(road())
    for i in range(4):
        g.observe(plan,i*.1,True,12)
    g.observe(LineContour2DPlan(False,False),.5,True,120)
    for i in range(3):
        g.observe(plan,.6+i*.1,False,0)
    assert g.clear==4 and g.locked
    for i in range(4):
        g.observe(plan,1+i*.1,True,12)
    assert not g.locked


def test_next_row_without_accurate_ground_motion():
    from maapetit.agent.navigation.stations import Stations
    s=Stations(False)
    assert s.straight_arrival(440)
    s.begin()
    s.side=1
    s.empty=3
    assert s.advance(3) and s.stage=="B"
    for pos in (455,483,519,None,334,390):
        assert not s.straight_arrival(pos)
    assert s.straight_arrival(438)
    s=Stations(False,served=True,last_center=450)
    for pos in (455,None,453,460,440):
        assert not s.straight_arrival(pos)


def test_gap_extension_has_a_deadline_even_with_motion():
    g=SummitGuard(gap_limit=3.)
    lost=LineContour2DPlan(False,False)
    for now in range(8):
        assert g.observe(lost,now,True,15,15)=="straight"
    assert g.observe(lost,8,True,16,16)=="stop"
    g=SummitGuard()
    assert g.observe(lost,0,True,32)=="straight"
    assert g.observe(lost,3.1,True,32)=="stop"


def test_navigation_restart_budget_and_stable_reset():
    from maapetit.agent.navigation.stations import RestartBudget
    assert not RestartBudget(0).request()
    b=RestartBudget(2)
    assert b.request() and b.request() and not b.request()
    for _ in range(6):
        assert not b.observe(True,0)
    assert not b.request()
    assert [b.observe(True,12) for _ in range(4)]==[False]*3+[True]
    assert b.request()


def test_forward_progress_rejects_lateral_movement():
    from maapetit.agent.navigation.summit import forward_progress
    f=np.random.default_rng(8).integers(0,220,(720,1280,3),dtype=np.uint8)
    assert forward_progress(f,f)==0
    assert forward_progress(f,np.roll(f,8,axis=1))==0
    assert abs(forward_progress(f,np.roll(f,12,axis=0))-12)<2
