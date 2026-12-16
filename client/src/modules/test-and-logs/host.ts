import type { Summary } from './session';

export type Values = Record<string, string|number|boolean>;
export type TestMode = 'inspect'|'route';
export type Scheme = { id:string; name:string; inspect:boolean; route:boolean; reason?:string; routeHint?:string };
export interface Host {
  version(): string;
  read(): Values;
  save(settings: Values): void;
  snapshot(mode:string, id:string): Values;
  price?(name:string): number|undefined;
  display?(run:Summary): void;
  image(name:string): Promise<Uint8Array>;
  remove(names:string[]): Promise<void>;
  frame(session:string): Promise<string|undefined>;
  download(filename:string,bytes:Uint8Array): Promise<void>;
  open?: ()=>Promise<void>;
}
let adapter:Host|undefined;
export function attach(value:Host) { adapter=value; }
export function host():Host {
  if(!adapter) throw Error('测试与日志：宿主适配器尚未接入');
  return adapter;
}
