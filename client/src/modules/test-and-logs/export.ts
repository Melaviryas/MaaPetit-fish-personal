import {toast} from 'sonner';
import {strToU8,zipSync} from 'fflate';
import {host} from './host';
import type {Run,Stream} from './session';

export function fileStamp(date:Date){
  return [date.getFullYear(),date.getMonth()+1,date.getDate(),'_',date.getHours(),date.getMinutes(),date.getSeconds()]
    .map(x=>typeof x==='string'?x:String(x).padStart(2,'0')).join('');
}
export const logFilename=(stream:Stream,stamp:string)=>stream+'_'+stamp+'.txt';
export const encodeLog=(rows:string[])=>strToU8('\uFEFF'+rows.join('\r\n'));
export async function diagnosticZip(source:Run,stamp=fileStamp(new Date())){
  // Snapshot one selection before the first asynchronous read. A different
  // task may start or the user may switch tabs while the dialog is open.
  const run={...source,log:[...source.log],debug:[...source.debug],settings:structuredClone(source.settings),images:source.images.filter(name=>name.startsWith(source.session+'-')&&/^[a-f0-9]{32}-[0-3]\.jpg$/.test(name))};
  // The live profile needs the directory, not a shareable diagnostic ZIP.
  delete run.settings.radiant_screenshot_dir;
  const included:string[]=[];
  const files:Record<string,Uint8Array>={
    [logFilename('log',stamp)]:encodeLog(run.log),
    [logFilename('debug',stamp)]:encodeLog(run.debug),
    'config.json':strToU8(JSON.stringify(run.settings,null,2)),
    'environment.json':strToU8(JSON.stringify({
      version:host().version(),session:run.session,scheme:run.name,start:new Date(run.start),end:run.end?new Date(run.end):null,
      platform:navigator.platform,display:[screen.width,screen.height],scale:devicePixelRatio
    },null,2))
  };
  if(run.images.length){
    for(const name of run.images){
      try{files['screenshots/'+name]=await host().image(name);included.push(name)}
      catch{toast.warning('有截图无法读取，已保留其余诊断信息')}
    }
  }
  files['run.json']=strToU8(JSON.stringify({
    session:run.session,test:run.settings.test_mode||null,scheme:run.name,start:new Date(run.start),
    outcome:run.outcome||(run.end?'未收到本轮结束信息':'运行中快照'),
    reason:run.finish||'暂无结束信息',images:included,missing:run.images.filter(i=>!included.includes(i)),
    final:run.final&&included.includes(run.final)?run.final:'本轮最终图未取得或不可用'
  },null,2));
  return zipSync(files,{level:3});
}
