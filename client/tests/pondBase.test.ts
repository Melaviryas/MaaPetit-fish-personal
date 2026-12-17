import {readFileSync} from 'node:fs';
import {beforeEach,expect,it,vi} from 'vitest';
import {changeRoute,fields,pondOptionPage,pondSeeds,prepareFishRun,save,specific,usesPondBase} from '@/utils/fishPersonal';
import {effectiveFishOverrides,generateTaskPipelineOverride} from '@/utils/pipelineOverride';
import {initializeAllOptionValues} from '@/stores/helpers';
import type {OptionValue} from '@/types/interface';

const storage=new Map<string,string>();
vi.stubGlobal('localStorage',{getItem:(k:string)=>storage.get(k),setItem:(k:string,v:string)=>storage.set(k,v)});
const pi={...JSON.parse(readFileSync('../tasks/Fishing.json','utf8')),name:'MaaPetit',controller:[],resource:[]};
const mode='fishing_summit';
const pond=pi.task.find((item:{name:string})=>item.name==='fishing_inland_lake');
const task=(taskName=mode,optionValues:Record<string,OptionValue>={})=>({id:taskName,taskName,enabled:true,expanded:false,optionValues});
beforeEach(()=>storage.clear());

it('native defaults are isolated from legacy common settings and unmodified after tests',()=>{
 save('common',{idle:26,auto_eat:false,cast_strategy:'flick_cast',speed:'walk'});
 const normal=JSON.parse(generateTaskPipelineOverride(task(pond.name),pi)).at(-1)[pond.entry].custom_action_param;
 const snapshot=effectiveFishOverrides(task(),pi);
 expect(snapshot).toMatchObject(normal);
 expect(snapshot).toMatchObject({no_catch_stop_minutes:5,normal:355,side:395,lower:520,confidence:35,approach_shore:true,align_camera:true,wood_stairs:true,auto_eat:true,enable_sprint:true});
 expect(snapshot).not.toHaveProperty('station_wait');
 expect(prepareFishRun(mode,mode,'route',snapshot)).toMatchObject({record_harvest:false,patrol_only:true,no_catch_stop_minutes:0});
 expect(effectiveFishOverrides(task(),pi)).toEqual(snapshot);
 expect(prepareFishRun(mode,mode,undefined,snapshot)).toMatchObject({mode,record_harvest:true});
});

it('resolves all beta.8 options through one task node for the scheduler, live run and calibration UI',()=>{
 const groups=pond.option.map(pondOptionPage);
 expect(groups).toHaveLength(14);
 expect([0,1,2].map(k=>groups.filter((v:number)=>v===k).length)).toEqual([10,3,1]);
 const named=initializeAllOptionValues(pond.option,pi.option,{});
 const input=(values:Record<string,string>)=>({type:'input' as const,values});
 const select=(caseName:string)=>({type:'select' as const,caseName});
 const toggle=(value:boolean)=>({type:'switch' as const,value});
 Object.assign(named,{
   InlandLakeFishing_CustomStop:toggle(true),InlandLakeFishing_CustomStopLimits:input({target_catches:'79',max_duration_minutes:'34'}),
   InlandLakeFishing_NoCatchStop:input({minutes:'0'}),InlandLakeFishing_CastStrategy:select('independent_reticle'),
   InlandLakeFishing_LineModel:select('v4'),InlandLakeFishing_RouteEndMode:select('stop'),
   InlandLakeFishing_EnableSprint:toggle(false),InlandLakeFishing_SunHours:input({sunrise:'06:00',sunset:'18:00'}),
   InlandLakeFishing_AutoEat:toggle(false),InlandLakeFishing_RecordHarvest:toggle(false),
   InlandLakeFishing_AutoRadiantScreenshot:toggle(true),InlandLakeFishing_RadiantScreenshotMaskUid:toggle(false),
   InlandLakeFishing_RadiantScreenshotDir:input({directory:'config/my-shots'}),
   InlandLakeFishing_AutoClaimFootprints:toggle(true),InlandLakeFishing_AutoClaimFootprintsMode:select('scheduled'),
   InlandLakeFishing_AutoClaimFootprintsTime:input({time:'06:40'}),
 });
 save(mode,{wood_stairs:false,normal:389,approach_shore:false,pond_lost_frames:9});
 const row=task(mode,named),config=JSON.parse(generateTaskPipelineOverride(row,pi));
 expect(config).toHaveLength(1);
 expect(config[0]).not.toHaveProperty(pond.entry);
 const snapshot=effectiveFishOverrides(row,pi);
 expect(config[0].MaaPetit_PersonalRoute.custom_action_param).toEqual(snapshot);
 expect(snapshot).toMatchObject({wood_stairs:false,normal:389,approach_shore:false,pond_lost_frames:9,
  custom_stop:true,custom_target_catches:79,custom_max_duration_minutes:34,no_catch_stop_minutes:0,
  cast_strategy:'independent_reticle',line_model:'v4',route_end_mode:'stop',enable_sprint:false,
  sunrise:'06:00',sunset:'18:00',auto_eat:false,record_harvest:false,auto_radiant_screenshot:true,
  radiant_screenshot_mask_uid:false,radiant_screenshot_dir:'config/my-shots',auto_claim_footprints:true,
  auto_claim_footprints_mode:'scheduled',auto_claim_footprints_time:'06:40'});
 expect(prepareFishRun(mode,mode,'route',snapshot)).toMatchObject({route_end_mode:'stop',line_model:'v4',enable_sprint:false});
});

it('no other preset enables the pond guard; retained legacy values are respected',()=>{
 const old={normal:380,side:430,approach_shore:false,confidence:30,line_model:'v6',no_catch_stop_minutes:10};
 const restored=specific(mode,old);
 expect(restored).toMatchObject({normal:380,side:430,approach_shore:false,confidence:30,wood_stairs:true});
 expect(pondSeeds(old)).toMatchObject({InlandLakeFishing_LineModel:{caseName:'v6'},InlandLakeFishing_NoCatchStop:{values:{minutes:'10'}}});
 const base=specific(mode);
 expect(fields(mode,false,base).find(([name])=>name==='wood_stairs')?.[2]).toBe(true);
 for(const [key,value] of Object.entries({line_count:'double',fish_side:'right',station_sign:'plus',end_sign:'equals',detection:'box'})){
   const other=specific(mode,changeRoute(mode,base,key,value));
   expect(usesPondBase(mode,other)).toBe(false);
   expect(other).toMatchObject({normal:380,side:430,confidence:30,approach_shore:false});
   expect(other).not.toHaveProperty('wood_stairs');
   expect(specific(mode,changeRoute(mode,other,key,base[key]))).toEqual(base);
 }
 for(const name of ['fishing_ring','fishing_inland_lake','fishing_coastal','fishing_summit_right'])expect(usesPondBase(name,base)).toBe(false);
});
