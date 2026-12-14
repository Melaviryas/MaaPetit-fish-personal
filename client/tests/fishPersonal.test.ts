import {test,expect,vi} from 'vitest';
import {params,save,specific} from '../src/utils/fishPersonal';
import {buildTabConfigExportText,importTabConfigFromText} from '../src/utils/tabExportImport';
import {generateTaskPipelineOverride} from '../src/utils/pipelineOverride';
import {readFileSync} from 'node:fs';
const data=new Map<string,string>();
vi.stubGlobal('localStorage',{getItem:(k:string)=>data.get(k),setItem:(k:string,v:string)=>data.set(k,v)});
const mode='fishing_summit';
const task={id:'first',taskName:mode,optionValues:{},enabled:true,expanded:false};
test('shared settings and isolated distances reach the agent',()=>{
 save('first',{candidate:640});
 save('common',{amount:73,amountOff:false,minutes:120,minutesOff:false,cast_strategy:'flick_cast'});
 const config=JSON.parse(readFileSync('../tasks/Fishing.json','utf8'));
 const pi={...config,name:'MaaPetit',controller:[],resource:[]};
 const pipeline=JSON.parse(generateTaskPipelineOverride(task,pi));
 expect(pipeline.at(-1).MaaPetit_InlandLakeFishing.custom_action_param).toMatchObject({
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
