import { readFileSync } from 'node:fs';
import { beforeEach, expect, it, vi } from 'vitest';
import { initializeAllOptionValues } from '@/stores/helpers';
import { generateTaskPipelineOverride } from '@/utils/pipelineOverride';
import { isFish, nativeOptionPage, prepareFishRun, retainedOverrides, save } from '@/utils/fishPersonal';

const spec = JSON.parse(readFileSync(new URL('../../tasks/Fishing.json', import.meta.url), 'utf8'));
const pi = {...spec, name:'MaaPetit', controller:[], resource:[]};
const plans = pi.task.filter((t:{name:string}) => isFish(t.name));
const storage = new Map<string,string>();
vi.stubGlobal('localStorage',{getItem:(k:string)=>storage.get(k),setItem:(k:string,v:string)=>storage.set(k,v)});
beforeEach(() => storage.clear());

function payload(index:number, custom:Record<string,unknown> = {}){
  const def=plans[index];
  const optionValues={...initializeAllOptionValues(def.option ?? [], pi.option, {}),...custom};
  const task={id:'first',taskName:def.name,enabled:true,optionValues};
  const overrides=JSON.parse(generateTaskPipelineOverride(task,pi));
  return overrides.at(-1)[def.entry].custom_action_param;
}

it('exposes five schemes, three actions, and all nested beta.8 controls across the personal tabs',()=>{
  expect(plans).toHaveLength(5);
  expect(pi.task.filter((t:{name:string})=>!isFish(t.name)).map((t:{name:string})=>t.name))
    .toEqual(['cast_aim_calibration_coastal','cast_aim_calibration_pond','clear_cast_aim_cache']);
  const count=(names:string[]):number=>names.reduce((sum,key)=>{
    const option=pi.option[key]; expect(option).toBeDefined();
    const children=option.cases?.flatMap((c:{option?:string[]})=>c.option ?? []) ?? [];
    return sum+1+count(children);
  },0);
  expect(plans.slice(0,3).map((t:{option:string[]})=>count(t.option))).toEqual([19,4,20]);
  expect(nativeOptionPage('InlandLakeFishing_NoCatchStop')).toBe(0);
  expect(nativeOptionPage('InlandLakeFishing_RouteEndMode')).toBe(1);
  expect(nativeOptionPage('InlandLakeFishing_LineModel')).toBe(2);
});

it('retains stock stop/model choices and real personal tuning in the effective PI overrides',()=>{
  save('common',{idleOff:false,idle:33});
  expect(payload(0)).toMatchObject({no_catch_stop_minutes:5});
  expect(payload(2)).toMatchObject({no_catch_stop_minutes:5,confidence:35,line_model:'v7',route_end_mode:'turnaround'});
  const next=payload(2,{
    InlandLakeFishing_LineModel:{type:'select',caseName:'v4'},
    InlandLakeFishing_RouteEndMode:{type:'select',caseName:'stop'},
    InlandLakeFishing_SunHours:{type:'input',values:{sunrise:'06:00',sunset:'18:00'}},
  });
  expect(next).toMatchObject({line_model:'v4',route_end_mode:'stop',sunrise:'06:00',sunset:'18:00'});
  const route=prepareFishRun('fishing_inland_lake','first','route');
  expect({...next,...route}).toMatchObject({route_end_mode:'stop',patrol_only:true,record_harvest:false});
  save('first',{fish_side:'right',line_count:'single',candidate:612});
  expect(payload(3)).toMatchObject({summit:true,marked_route:true,ring:false,fish_side:'right',candidate:612});
  expect(payload(4)).toMatchObject({summit:true,marked_route:false,ring:true});
});

it('limits tests to the two safe commands and separates every submitted session',()=>{
  const ids=new Set();
  for(const {name} of plans){
    for(const test of ['inspect','route']){
      const snapshot=prepareFishRun(name,'first',test);
      expect(snapshot).toMatchObject({record_harvest:false,patrol_only:test==='route',live_inspect:test==='inspect',
        custom_max_duration_minutes:10,auto_eat:false,auto_radiant_screenshot:false,auto_claim_footprints:false});
      expect(snapshot.run_id).toMatch(/^[0-9a-f]{32}$/);
      ids.add(snapshot.run_id);
    }
    expect(prepareFishRun(name,'first').test_mode).toBeUndefined();
    expect(()=>prepareFishRun(name,'first','shore')).toThrow();
  }
  expect(ids.size).toBe(10);
  const keys={MaaPetit_GameKeys:{custom_action_param:{move:'W'}}};
  const task={MaaPetit_PersonalRoute:{custom_action_param:{summit:true}}};
  expect(retainedOverrides([keys,task,{...keys,...task}],'MaaPetit_PersonalRoute')).toEqual([keys,keys]);
});
