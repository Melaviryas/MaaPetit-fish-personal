import {test,vi,expect} from 'vitest';
const m=new Map<string,string>();
vi.stubGlobal('localStorage',{getItem:(k:string)=>m.get(k)||null,setItem:(k:string,v:string)=>m.set(k,v)});
vi.stubGlobal('window',{setTimeout,clearTimeout});
test('log controls never disable catches or reset totals',async()=>{
 const api=await import('../src/services/fishingRun');
 const p=await import('../src/utils/fishPersonal');
 p.save("diagnostics",{log:false,debug:false,saveLog:false,saveDebug:false});
 api.beginRun('x','模拟','fishing_summit','x');
 const send=(kind:string,text:string)=>api.receiveAgentLine('x','MP041 '+JSON.stringify({session:'a'.repeat(32),kind,text}));
 send('start','开始');send('debug','测试');send('catch','草鱼');send('catch','');
 api.appendRunLog('x','停用');api.clearStream(0,'log');api.clearStream(0,'debug');send('catch','草鱼');
 api.endRun('x');
 const run=api.useRuns.getState().runs[0];
 expect(run.log).toHaveLength(0);expect(run.debug).toHaveLength(0);expect(run.count).toBe(3);expect(run.priced).toBe(2);expect(run.revenue).toBeGreaterThan(0);
 expect(JSON.parse(m.get(api.overlayKey)!)).toMatchObject({count:3,priced:2,revenue:run.revenue});
});
