import type {OptionValue} from '@/types/interface';
export type Value = number | string | boolean;
export type Values = Record<string,Value>;
export const modes:Record<string,string> = {
  fishing_coastal:'海岸巡逻', fishing_inland_lake:'鱼塘巡逻',
  fishing_bazaar_bridge:'星空街市绕桥', fishing_summit:'直线折返', fishing_ring:'环岛（实验）'
};
export const foldRoute = (mode:string) => mode==='fishing_summit'||mode==='fishing_summit_right';
export const routePresets = [
 {key:'route-double-right',name:'直线折返-双线右侧', line_count:'double'},
 {key:'route-single-right',name:'直线折返-单线右侧', line_count:'single'},
] as const;
export const isFish = (name:string) => Object.prototype.hasOwnProperty.call(modes,name);
export type Field = [string,string,Value, (number|Record<string,string>)?, number?, number?];
export const limits:[string,string,number,string,boolean][] = [
 ['amount','计划钓获条数',100,'无限',true],['minutes','最长执行时间（分钟）',60,'无限',true],
 ['idle','长时间无鱼获停止（分钟）',10,'关闭',false],['notice','间隔通知（分钟）',30,'关闭',true]
];
export const common:Values = {retry_navigation:true,restart_limit:1,sunrise:"07:00",sunset:"16:00",target_quality:'all',cast_strategy:'center_recheck',speed:'smart',auto_aim:true,verify:true,
  auto_eat:true,record_harvest:true,auto_radiant_screenshot:false,auto_claim_footprints:false};
for(const [key,,v,,off] of limits){common[key]=v;common[key+'Off']=off}
// These five choices define a behavioral variant, never a renamed task.
// Missing fields on a newly created card resolve to the same factory choices.
export function usesPondBase(mode:string, raw:Values={}){
 return mode==='fishing_summit' && (raw.line_count??'single')==='single' &&
   (raw.fish_side??'both')==='both' && (raw.station_sign??'none')==='none' &&
   (raw.end_sign??'none')==='none' && (raw.detection??'distance')==='distance';
}
export function fields(mode:string,advanced:boolean,raw:Values={}):Field[]{
 const base=usesPondBase(mode,raw);
 const spot=mode==='fishing_spot',sea=mode==='fishing_coastal',ring=mode==='fishing_ring',right=mode==='fishing_summit_right',summit=ring||right||mode==='fishing_summit',pond=summit||mode==='fishing_inland_lake',marked=foldRoute(mode);
 const result:Field[]=[];
 if(advanced){
   result.push(['bite_timeout','等待咬钩超时（秒）',pond?20:18,8,40],['reel_timeout','收竿超时（秒）',45,15,60]);
   if(pond)result.push(['confidence','普通鱼影置信度（%）',summit&&!base?30:35,10,90],['candidate','最大鱼影候选距离（px）',560,50,1200],['normal','常规抛竿距离（px）',marked&&!base?380:355,50,900],
    ['side','侧方抛竿距离（px）',marked&&!base?430:395,50,900],['lower','下方抛竿距离（px）',520,50,900],
    ['max_shore','最大靠岸位移（px）',220,10,400],['max_offset','最大偏离白线距离（px）',290,50,450]);
   if(base)result.push(
    ['pond_confirm_delay','停车后复核间隔（秒）',.12,.05,.8,.01],['pond_match_px','复核匹配半径（px）',95,20,150],
    ['pond_lost_frames','丢线搜索上限（帧）',12,3,16],['pond_end_frames','终点确认（帧，0 跟随模型）',0,0,9],
    ['stair_up','木梯上行单段上限（秒）',4,1,10,.1],['stair_down','木梯下行单段上限（秒）',5,1,10,.1],
    ['stair_total','木梯连续通行总上限（秒）',14,3,24,.1],['stall','未确认前进时停止（秒）',1.5,.3,6,.1],
    ['stair_progress','平台最小前进量（px）',60,30,200],['frames','归线连续确认（帧）',3,2,8]);
   else if(summit)result.push(['bank_margin' ,'距横向小路最小间隔（px）',30,10,90],['center_px','居中容差（px）',32,15,55],['heading','方向容差（°）',8,3,18],
    ['warn_px','终点预判距离（px）',400,130,440],['slow_px','切换步行距离（px）',330,90,385],['turn_px','掉头距离（px）',180,35,220],['lock_frames','转身后确认帧数',4,2,8],['turn_retry','转身纠偏次数',2,0,3],
    ['gap','最大断线直行（秒）',marked?4:3,.2,12,.1],...(marked?[['gap_extension','有位移时最多延长（秒）',2,0,5,.1] as Field]:[]),['frames','路线与标记确认帧数',3,2,10],
    ['stall','无位移判定（秒）',1.5,.3,6,.1],['retries','卡住纠偏次数',2,0,5],
    ['settle','回中稳定时间（秒）',.4,.1,2,.1],['scans','每侧无鱼复查次数',3,marked?3:1,6]);
 }else if(spot)result.push(['cast_hold','固定蓄力时长（秒）',.35,.08,1.5,.01],['skip_empty','无鱼影时等待，不盲抛',false],['takeover','接管手动抛竿',true]);
 else if(sea)result.push(['auto_recover','寻岸失败或无鱼获超时自动复位',false],['recoveries','连续复位次数',1,1,10],
  ['pier_bypass_mode','绕码头方案','contour_2d',{contour_2d:'2D 轮廓绕行','3dof':'三自由度绕行'}],
  ['allow_start_map_return','启动时允许通过地图返回海岸',false],['coast_offset_px','海岸偏移（px）',45,-40,260]);
 else if(pond){
   if(marked)result.push(
    ['line_count','白线数量',right?'double':'single',{single:'单白线',double:'双白线'}],
    ['fish_side','钓鱼侧',right?'right':'both',{both:'两侧',right:'仅右侧'}],
    ['station_sign','定点标记','none',{none:'无',plus:'＋'}],
    ['end_sign','终点标记','none',{none:'无',equals:'＝'}],
    ['detection','检测方案','distance',{distance:'距离检测',box:'方框检测（测试）'}]);
   if(!summit)result.push(['route_end_mode','白线终点动作','turnaround',{turnaround:'掉头往返',stop:'到达终点停止'}]);
   if(ring)result.push(
     ['direction_combo','左右转向短按','WA/WD',{'WA/WD':'WA / WD','WSA/WSD':'WSA / WSD','SA/SD':'SA / SD','SWA/SWD':'SWA / SWD'}],
     ['station_wait','到站停留（秒）',1,.3,4,.1],['tap_ms','转向与归正短按（毫秒）',65,30,160,5]);
   if(base)result.push(['wood_stairs','木梯通行',true]);
   if(marked&&!base)result.push(['station_wait','到站稳定时间（秒）',1,.3,4,.1]);
   if(summit&&!ring)result.push(['route_end_mode','终点动作','turnaround',{turnaround:'掉头往返',stop:'到达终点停止'}]);
   if(!ring)result.push(['approach_shore','主动靠岸',!summit||base]);
   if(!summit||base)result.push(['align_camera','自动调整镜头',true]);
 }else result.push(['avoid_competition','避免与其他玩家抢鱼',true]);

 if(summit&&!advanced)result.push(['line_model','路线分割模型','v7',{v7:'v7',v6:'v6',v4:'v4'}]);
 if(ring) return result.filter(([k])=>!['warn_px','slow_px','turn_px','turn_retry','max_offset','max_shore'].includes(k)).map((f):Field=>f[0]==='frames'?[f[0],'单线与转角确认帧数',3,2,10]:f);
 return result;
}
export function clean(fields:Field[],raw:Values={}):Values{
 const out:Values={};
 for(const [key,,v,range,max,step] of fields){
  const x=raw?.[key];
  const ok=typeof x===typeof v && (typeof x==='number'?Number.isFinite(x)&&x>=Number(range)&&x<=Number(max)&&(step||Number.isInteger(x)):
    typeof x==='string'?typeof range==='object'?Object.hasOwnProperty.call(range,x):/^([01]\d|2[0-3]):[0-5]\d$/.test(x):true);
  out[key]=ok?x:v;
 }
 return out;
}
export function specific(mode:string,raw:Values={}){
 const route=clean(fields(mode,false,raw),raw);
 const valid=clean([...fields(mode,false,route),...fields(mode,true,route)],raw);
 // Reject 1: even a user-adjusted endpoint needs consecutive votes.
 if(valid.pond_end_frames===1)valid.pond_end_frames=0;
 return valid;
}

// Keep profile-specific overrides when changing any of the five switches.
// Only factory values migrate to the other variant's factory defaults.
export function changeRoute(mode:string, before:Values, name:string, value:Value):Values {
 const next={...before,[name]:value};
 if(usesPondBase(mode,before)!==usesPondBase(mode,next)){
   const original=specific(mode,{line_count:before.line_count, fish_side:before.fish_side,
     station_sign:before.station_sign,end_sign:before.end_sign,detection:before.detection});
   for(const k of ['normal','side','confidence','approach_shore']){
     if(before[k]===original[k])delete next[k];
   }
 }
 return next;
}
export function hourLabel(hour:number) {
  return String(hour).padStart(2,'0')+':00';
}

export function validSun(rise:number, set:number) {
  return Number.isInteger(rise) && Number.isInteger(set) &&
    rise >= 5 && set <= 23 && set-rise >= 6 && set-rise <= 18;
}

export function sunHours(raw:Values) {
  const rise=Number(String(raw.sunrise).split(':')[0]);
  const set=Number(String(raw.sunset).split(':')[0]);
  return validSun(rise,set) ? {sunrise:hourLabel(rise),sunset:hourLabel(set)} :
    {sunrise:'07:00',sunset:'16:00'};
}

const prefix='fish-personal.4:';
export function read(id:string):Values{
 try{return JSON.parse(localStorage.getItem(prefix+id)||'{}')||{}}catch{return {}}
}
export function save(id:string,data:Values){localStorage.setItem(prefix+id,JSON.stringify(data))}
export function importMissingRoutePresets(hasInstance:(id:string)=>boolean, add:(name:string, values:Values)=>string|undefined){
 for(const preset of routePresets){
   const stored=read('builtin:'+preset.key).instanceId;
   if(typeof stored==='string' && hasInstance(stored))continue;
   const id=add(preset.name,{line_count:preset.line_count,fish_side:'right'});
   if(id)save('builtin:'+preset.key,{instanceId:id});
 }
}
export function shared():Values{
 const raw=read('common');
 const result={...common};
 for(const k of Object.keys(common))if(typeof raw[k]===typeof common[k])result[k]=raw[k];
 const count=Number(result.restart_limit);
 result.restart_limit=Number.isInteger(count)&&count>=1&&count<=5?count:1;
 return {...result,...sunHours(result)};
}
export function params(mode:string,id:string){
 const g=shared(),s=specific(mode,read(id)),spot=mode==='fishing_spot';
 const base=usesPondBase(mode,s);
 const cap=g.amountOff?0:g.amount,time=g.minutesOff?0:g.minutes;
 const fixed=spot&&(!g.auto_aim||g.cast_strategy==='fixed');
 const debug=read('diagnostics');
 return {...s,...sunHours(g),retry_navigation:g.retry_navigation,restart_limit:g.restart_limit,fish_debug:debug.debug!==false,trace_frames:!!debug.frames,
   failure_images:debug.images!==false,annotate_images:debug.annotate!==false,fish_personal:true,marked_route:foldRoute(mode),summit:['fishing_summit','fishing_summit_right','fishing_ring'].includes(mode),right_lane:mode==='fishing_summit_right',ring:mode==='fishing_ring',station_mode:mode==='fishing_ring'||(foldRoute(mode)&&s.station_sign==='plus'),
   custom_stop:Boolean(cap||time),custom_target_catches:cap,custom_max_duration_minutes:time,max_catches:cap,
   no_catch_stop_minutes:g.idleOff?0:g.idle,notice_minutes:g.noticeOff?0:g.notice,
   auto_eat:g.auto_eat,record_harvest:g.record_harvest,auto_radiant_screenshot:g.auto_radiant_screenshot,
   auto_claim_footprints:g.auto_claim_footprints,auto_aim:!fixed,verify:g.verify,
   target_quality:g.target_quality,cast_strategy:g.cast_strategy==='fixed'?'center_recheck':g.cast_strategy,
   enable_sprint:g.speed!=='walk',always_sprint:g.speed==='fast',
   ...(base?{sunrise:'07:00',sunset:'16:00',max_catches:0,custom_stop:false,
    custom_target_catches:0,custom_max_duration_minutes:0,no_catch_stop_minutes:5,notice_minutes:0,
    auto_eat:true,record_harvest:true,auto_radiant_screenshot:false,auto_claim_footprints:false,
    target_quality:'all',cast_strategy:'center_recheck',enable_sprint:true,always_sprint:false}:{}),
 };
}

// Seed native controls on pre-0.6.3 profiles from their last *effective*
// snapshot. An explicit PI value (including false, 0 or No) always wins.
export function pondSeeds(previous:Values, saved:Record<string,OptionValue>={}){
 const options:Record<string,OptionValue>={};
 const put=(k:string,value:OptionValue)=>{options['InlandLakeFishing_'+k]=value};
 const select=(k:string,v:Value)=>{if(typeof v==='string')put(k,{type:'select',caseName:v})};
 const toggle=(k:string,v:Value)=>{if(typeof v==='boolean')put(k,{type:'switch',value:v})};
 select('RouteEndMode',previous.route_end_mode);
 select('LineModel',previous.line_model);
 select('TargetQuality',previous.target_quality);
 select('CastStrategy',previous.cast_strategy);
 toggle('EnableSprint',previous.enable_sprint);
 toggle('AutoEat',previous.auto_eat);
 toggle('RecordHarvest',previous.record_harvest);
 toggle('AutoRadiantScreenshot',previous.auto_radiant_screenshot);
 toggle('AutoClaimFootprints',previous.auto_claim_footprints);
 toggle('CustomStop',previous.custom_stop);
 if(previous.custom_stop)put('CustomStopLimits',{type:'input',values:{
   target_catches:String(previous.custom_target_catches||''),max_duration_minutes:String(previous.custom_max_duration_minutes||'')}});
 if(previous.no_catch_stop_minutes!==undefined)put('NoCatchStop',{type:'input',values:{minutes:String(previous.no_catch_stop_minutes)}});
 if(previous.sunrise&&previous.sunset)put('SunHours',{type:'input',values:{sunrise:String(previous.sunrise),sunset:String(previous.sunset)}});
 return {...options,...saved};
}
export function pondOptionPage(key:string){
 if(/_(TargetQuality|CastStrategy)$/.test(key))return 0;
 if(key.endsWith('_SunHours'))return 1;
 return nativeOptionPage(key);
}

// Preserve the beta.8 PI's defaults and nested option values. These are
// the only additional keys the personal UI owns on native actions.
export const nativeModes=new Set(['fishing_coastal','fishing_bazaar_bridge','fishing_inland_lake']);
export function nativeOptionPage(key:string){
 if(/_(MaxCatches|CustomStop|NoCatchStop|IntervalNotify|AutoEat|RecordHarvest|AutoRadiantScreenshot|AutoClaimFootprints|SunHours)$/.test(key))return 0;
 if(/_(LineModel)$/.test(key))return 2;
 return 1;
}
export function runtimeOverrides(mode:string,id:string):Values{
 const p:Values=params(mode,id);
 if(usesPondBase(mode,p)){
   // The 14 beta.8 controls are supplied by the PI resolver. Neither the
   // legacy global options nor prepareFishRun may overwrite their values.
   return {...specific(mode,p),fish_personal:true,marked_route:true,summit:true,right_lane:false,ring:false,
     station_mode:false,fish_debug:p.fish_debug,trace_frames:p.trace_frames,failure_images:p.failure_images,
     annotate_images:p.annotate_images};
 }
 if(!nativeModes.has(mode))return p;
 const keys=['fish_personal','fish_debug','trace_frames','failure_images','annotate_images','bite_timeout','reel_timeout'];
 if(mode==='fishing_coastal')keys.push('coast_offset_px','recoveries','allow_start_map_return');
 if(mode==='fishing_inland_lake')keys.push('approach_shore','align_camera','confidence','candidate','normal','side','lower','max_shore','max_offset');
 return Object.fromEntries(keys.map(k=>[k,p[k]]));
}

export function firstRunOverlay(app:{
 fishingOverlay:{enabled:boolean};
 setFishingOverlay:(patch:{enabled:boolean})=>void;
}){
 // This opt-in never closes an already visible window or changes showMode.
 if(read('hud').autoStart===true&&!app.fishingOverlay.enabled)app.setFishingOverlay({enabled:true});
}

export function supportsTest(mode:string,test:string){
 return isFish(mode)&&(test==='inspect'||test==='route');
}

// Tests and calibration retain the controller's key map and capture settings.
// Strip the fishing task itself: only their explicit helper entry may execute.
export function retainedOverrides(overrides:Record<string, unknown>[], entry:string) {
  return overrides.map(item => Object.fromEntries(Object.entries(item).filter(([key]) => key !== entry)))
    .filter(item => Object.keys(item).length);
}

// Bind one immutable settings snapshot to both the pipeline and its diagnostic
// record. The ID exists before any callbacks from an older run can arrive.
export function prepareFishRun(mode:string,id:string,test?:string,submitted?:Values):Values {
 const run_id=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
 const base={...(submitted??runtimeOverrides(mode,id)),mode,run_id};
 if(!test)return base;
 if(!supportsTest(mode,test))throw Error('当前方案不支持该测试');
 return {...base,test_mode:test,record_harvest:false,auto_radiant_screenshot:false,auto_claim_footprints:false,
  auto_eat:false,max_catches:0,custom_stop:true,custom_target_catches:0,patrol_only:test==="route",live_inspect:test==="inspect",custom_max_duration_minutes:10,
  no_catch_stop_minutes:0,...(foldRoute(mode)&&!usesPondBase(mode,base)?{route_end_mode:'turnaround'}:{}),approach_shore:false};
}
