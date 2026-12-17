import {test,expect,vi} from 'vitest';
import {importMissingRoutePresets,params,save,specific} from '../src/utils/fishPersonal';
import {buildTabConfigExportText,importTabConfigFromText} from '../src/utils/tabExportImport';
import {generateTaskPipelineOverride} from '../src/utils/pipelineOverride';
import {readFileSync} from 'node:fs';
const data=new Map<string,string>();
vi.stubGlobal('localStorage',{getItem:(k:string)=>data.get(k),setItem:(k:string,v:string)=>data.set(k,v)});
const mode='fishing_summit';
const task={id:'first',taskName:mode,optionValues:{},enabled:true,expanded:false};
test('shared settings and isolated distances still reach the legacy right-only route',()=>{
 save('first',{candidate:640,fish_side:'right'});
 save('second',{fish_side:'right'});
 save('common',{amount:73,amountOff:false,minutes:120,minutesOff:false,cast_strategy:'flick_cast'});
 const config=JSON.parse(readFileSync('../tasks/Fishing.json','utf8'));
 const pi={...config,name:'MaaPetit',controller:[],resource:[]};
 const pipeline=JSON.parse(generateTaskPipelineOverride(task,pi));
 expect(pipeline.at(-1).MaaPetit_PersonalRoute.custom_action_param).toMatchObject({
   summit:true,candidate:640,custom_target_catches:73,custom_max_duration_minutes:120,cast_strategy:'flick_cast',no_catch_stop_minutes:10
 });
 expect(params(mode,'second')).toMatchObject({candidate:560,custom_target_catches:73});
 expect(specific(mode,{candidate:-1}).candidate).toBe(560);
});
test('v2 round trip does not leak common settings',async()=>{
 save("first",{candidate:640});
 const line=await buildTabConfigExportText({id:'a',name:'测试',selectedTasks:[task],isRunning:false},'MaaPetit');
 expect(line).toContain('tab-sharing/v2/');
 const res=await importTabConfigFromText('MaaPetit',line);
 expect(res.payload.personal?.candidate).toBe(640);
 expect(res.payload.personal).not.toHaveProperty('amount');
});

test('shared sunrise and sunset are whole hours and take precedence over old scheme values',async()=>{
 const {sunHours,validSun}=await import('../src/utils/fishPersonal');
 expect(validSun(5,23)).toBe(true);
 expect(validSun(5,10)).toBe(false);
 expect(validSun(4,16)).toBe(false);
 expect(validSun(6.5,23)).toBe(false);
 expect(sunHours({sunrise:'06:40',sunset:'23:00'})).toEqual({sunrise:'06:00',sunset:'23:00'});
 save('common',{sunrise:'05:00',sunset:'23:00'});
 save('legacy',{sunrise:'07:00',sunset:'16:00',station_sign:'plus'});
 expect(params(mode,'legacy')).toMatchObject({sunrise:'05:00',sunset:'23:00',station_mode:true});
 expect(params('fishing_inland_lake','other')).toMatchObject({sunrise:'05:00',sunset:'23:00'});
 expect(specific(mode,{sunrise:'15:00'})).not.toHaveProperty('sunrise');
});

test('run history, paused time, catch events and direct sales',async()=>{
 vi.stubGlobal('window',{setTimeout,clearTimeout});
 const api=await import('../src/services/fishingRun');
 const now=vi.spyOn(Date,'now').mockReturnValue(10000);
 api.beginRun('a','直线折返',mode,'a');
 const send=(kind:string,text:string)=>api.receiveAgentLine('a','MP041 '+JSON.stringify({session:'a'.repeat(32),kind,text}));
 send('start','开始');
 send('debug','双线');
 send('catch','草鱼');
 send('catch','');
 now.mockReturnValue(13000);
 api.pauseRun(true);
 now.mockReturnValue(17000);
 api.pauseRun(false);
 now.mockReturnValue(20000);
 api.endRun('a');
 const run=api.useRuns.getState().runs[0];
 expect(run.count).toBe(2);
 expect(run.priced).toBe(1);
 expect(run.revenue).toBeGreaterThan(0);
 expect(api.duration(run)).toBe('00:00:06');
 expect(run.debug.some(l=>l.includes('双线'))).toBe(true);
 api.beginRun('b','鱼塘','fishing_inland_lake','b');
 send('catch','草鱼');
 expect(api.useRuns.getState().runs.map(r=>r.count)).toEqual([0,2]);
 now.mockRestore();
});

test('overlay is opt-in; never close or change mode if manually opened',async()=>{
 const {firstRunOverlay}=await import('../src/utils/fishPersonal');
 const app={fishingOverlay:{enabled:false},setFishingOverlay:vi.fn()};
 firstRunOverlay(app);
 expect(app.setFishingOverlay).not.toHaveBeenCalled();
 save('hud',{autoStart:true});
 firstRunOverlay(app);
 app.fishingOverlay.enabled=true;
 firstRunOverlay(app);
 save('hud',{autoStart:false});
 firstRunOverlay(app);
 expect(app.setFishingOverlay).toHaveBeenCalledExactlyOnceWith({enabled:true});
});
test('preview is a distinct terminal pipeline without fishing actions',()=>{
 const pipe=JSON.parse(readFileSync('../resource/pipeline/common.json','utf8'));
 expect(pipe.MaaPetit_PondPreview.custom_action).toBe('maapetit.pond_preview');
 expect(pipe.MaaPetit_PondPreview.next).toBeUndefined();
 expect(pipe.MaaPetit_InlandLakeFishing.custom_action).toBe('maapetit.inland_lake_fishing');
});

test('station options, calibration defaults and independent ring mode',()=>{
 expect(params(mode,'new')).toMatchObject({marked_route:true,line_count:'single',fish_side:'both',station_sign:'none',end_sign:'none',detection:'distance',wood_stairs:true,approach_shore:true,confidence:35,lower:520,normal:355,side:395,frames:3,ring:false});
 save('with-sign',{station_sign:'plus'});
 expect(params(mode,'with-sign')).toMatchObject({station_wait:1,approach_shore:false,lower:520,normal:380,side:430,gap:4,gap_extension:2,frames:3});
 for(const direction_combo of ['WA/WD','WSA/WSD','SA/SD','SWA/SWD']){
   save('ring',{direction_combo});
   expect(params('fishing_ring','ring')).toMatchObject({direction_combo,ring:true,summit:true,station_mode:true});
 }
 expect(params('fishing_inland_lake','old')).toMatchObject({station_mode:false,ring:false,summit:false});
});

test('shared navigation retry preserves the count when disabled and bounds invalid input',()=>{
 save('common',{});
 expect(params(mode,'a')).toMatchObject({retry_navigation:true,restart_limit:1});
 save('common',{retry_navigation:false,restart_limit:4});
 expect(params('fishing_ring','b')).toMatchObject({retry_navigation:false,restart_limit:4});
 save('common',{restart_limit:99});
 expect(params(mode,'b').restart_limit).toBe(1);
});


test('default route import is idempotent across reload and does not overwrite renames or settings',()=>{
 data.clear();
 const instances=new Map<string,string>();
 const add=vi.fn((name:string,values:Record<string,number|string|boolean>)=>{
   const id='preset-'+instances.size;
   instances.set(id,name);
   save(id,specific(mode,values));
   return id;
 });
 importMissingRoutePresets(id=>instances.has(id),add);
 instances.set('preset-0','我的双白线');
 save('preset-0',{...params(mode,'preset-0'),fish_side:'both'});
 importMissingRoutePresets(id=>instances.has(id),add);
 expect(add).toHaveBeenCalledTimes(2);
 expect([...instances.values()]).toEqual(['我的双白线','直线折返-单线右侧']);
 expect(params(mode,'preset-0')).toMatchObject({line_count:'double',fish_side:'both'});
 expect(params(mode,'preset-1')).toMatchObject({line_count:'single',fish_side:'right'});
});

test('all cards have isolated detection tests and independent signs',async()=>{
 const {modes,supportsTest,prepareFishRun}=await import('../src/utils/fishPersonal');
 for(const name of Object.keys(modes)){
  expect(supportsTest(name,'inspect')).toBe(true);
  const before=params(name,'isolated');
  expect(prepareFishRun(name,'isolated','inspect')).toMatchObject({
   test_mode:'inspect',record_harvest:false,auto_eat:false,auto_claim_footprints:false,approach_shore:false,
  });
  expect(params(name,'isolated')).toEqual(before);
 }
 expect(params('fishing_inland_lake','isolated').approach_shore).toBe(true);
 expect(supportsTest('fishing_spot','route')).toBe(false);
 expect(supportsTest('fishing_ring','route')).toBe(true);
 for(const station_sign of ['none','plus'])for(const end_sign of ['none','equals']){
  save('mix',{station_sign,end_sign,detection:'box',fish_side:'right',side:449});
  expect(params(mode,'mix')).toMatchObject({station_sign,end_sign,detection:'box',fish_side:'right',side:449,station_mode:station_sign==='plus'});
 }
});

test('same card replay cannot steal an older session or count a test catch',async()=>{
 vi.stubGlobal('window',{setTimeout,clearTimeout});
 const api=await import('../src/services/fishingRun');
 const old='1'.repeat(32),fresh='2'.repeat(32);
 const send=(session:string,kind:string,extra={})=>api.receiveAgentLine('repeat','MP041 '+JSON.stringify({
  session,kind,text:session,...extra
 }));
 api.beginRun('repeat','鱼塘','fishing_inland_lake','repeat',undefined,{run_id:old});
 send(old,'start');send(old,'catch');api.endRun('repeat');
 api.beginRun('repeat','鱼塘','fishing_inland_lake','repeat','inspect',{run_id:fresh,test_mode:'inspect'});
 send(old,'start');send(old,'image',{file:old+'-3.jpg'});
 send(fresh,'start');send(fresh,'catch');send(fresh,'image',{file:old+'-3.jpg'});
 send(fresh,'finish',{images:[old+'-3.jpg',fresh+'-3.jpg'],final:fresh+'-3.jpg'});
 const [a,b]=api.useRuns.getState().runs;
 expect(a).toMatchObject({count:0,session:fresh,images:[fresh+'-3.jpg'],final:fresh+'-3.jpg'});
 expect(b).toMatchObject({count:1,session:old,images:[old+'-3.jpg']});
 expect([...a.log,...a.debug].some(row=>row.includes(old))).toBe(false);
 api.endRun('repeat');
});
