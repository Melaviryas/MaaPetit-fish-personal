import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useAppStore } from '@/stores/appStore';
import { loadLastPage } from '@/utils/pageMemory';
import { loadExtensions, previewFile, selectExtension, useExtensions, type Entry } from '@/modules/extensions/client';
import { emptyBlend, evaluate, materials } from '@/modules/extensions/fertilizer';

const env = vi.hoisted(() => ({ invoke: vi.fn(), desktop: true, win: true }));
vi.mock('@tauri-apps/api/core', async original => ({
  ...await original<typeof import('@tauri-apps/api/core')>(), invoke:env.invoke,
}));
vi.mock('@/utils/paths', async original => ({
  ...await original<typeof import('@/utils/paths')>(),
  isTauri:()=>env.desktop, isWindowsOS:()=>env.win,
}));

const entry:Entry = {
  manifest: {schema:1, id:'ext.fertilizer', name:'肥料配比', action:'npk-v1', version:'1.0.0',
    minHost:'0.6.2-pre.2', maxHost:'0.6.99', source:'architect9331/MaaPetit@v0.2.6-beta.8'},
  enabled:true, data:null, reason:'',
};

beforeEach(() => {
  env.desktop = env.win = true;
  env.invoke.mockReset();
  useExtensions.setState({revision:'', items:[], busy:false, error:'', selected:null});
});
afterEach(() => {
  vi.unstubAllGlobals();
  useAppStore.getState().setCurrentPage('main');
});

describe('extension host', () => {
  it('navigates through the real store and restores enabled desktop entries without starting a task', async () => {
    const navigate = useAppStore.getState().setCurrentPage;
    navigate('extensions');
    expect(useAppStore.getState().currentPage).toBe('extensions');
    env.invoke.mockResolvedValueOnce({revision:'one', items:[entry]});
    loadExtensions();
    await vi.waitFor(() => expect(useExtensions.getState().items).toEqual([entry]));
    expect(selectExtension('ext.fertilizer')).toBe(true);
    navigate('extensionTool');
    expect(useAppStore.getState().currentPage).toBe('extensionTool');
    expect(env.invoke).toHaveBeenCalledExactlyOnceWith('personal_release',
      {request:{op:'extensions',action:{type:'list'}}});
    env.invoke.mockResolvedValueOnce({revision:'two',items:[{...entry,enabled:false}]});
    await useExtensions.getState().submit({type:'enable',id:'ext.fertilizer',enabled:false,revision:'one'});
    expect(useExtensions.getState().selected).toBeNull();
    expect(selectExtension('ext.fertilizer')).toBe(false);
  });

  it('never exposes an extension route in web or other operating systems', async () => {
    const removed = vi.fn();
    env.desktop = false;
    vi.stubGlobal('sessionStorage',{getItem:()=>'extensionTool', removeItem:removed});
    expect(loadLastPage()).toBeNull();
    expect(removed).toHaveBeenCalled();
    for (const page of ['extensions', 'extensionTool'] as const) {
      useAppStore.getState().setCurrentPage(page);
      expect(useAppStore.getState().currentPage).toBe('main');
    }
    loadExtensions();
    await expect(useExtensions.getState().submit({type:'list'})).rejects.toThrow('Windows');
    env.desktop = true;
    env.win = false;
    useAppStore.getState().setCurrentPage('extensions');
    expect(useAppStore.getState().currentPage).toBe('main');
    expect(env.invoke).not.toHaveBeenCalled();
  });

  it('sends selected bytes once for preview, never paths, and only confirms with token', async () => {
    await expect(previewFile(new File(['xx'],'patch.py'))).rejects.toThrow('ZIP');
    await expect(previewFile(new File([new Uint8Array(16385)],'large.zip'))).rejects.toThrow('ZIP');
    expect(env.invoke).not.toHaveBeenCalled();
    env.invoke.mockResolvedValueOnce({manifest:entry.manifest, token:'reviewed'});
    const p = await previewFile(new File([new Uint8Array([80,75])],'example.zip'));
    expect(env.invoke).toHaveBeenCalledExactlyOnceWith('personal_release',
      {request:{op:'extensions', action:{type:'preview',archive:[80,75]}}});
    env.invoke.mockResolvedValueOnce({revision:'next',items:[entry]});
    await useExtensions.getState().submit({type:'install',token:p.token});
    expect(env.invoke).toHaveBeenLastCalledWith('personal_release',
      {request:{op:'extensions', action:{type:'install',token:'reviewed'}}});
  });

  it('fails closed on corrupt storage and prevents concurrent duplicate changes', async () => {
    useExtensions.setState({items:[entry],selected:entry.manifest.id});
    env.invoke.mockRejectedValueOnce('bad registry');
    const first = useExtensions.getState().submit({type:'list'});
    await expect(useExtensions.getState().submit({type:'list'})).rejects.toThrow('请等待');
    await expect(first).rejects.toEqual('bad registry');
    expect(useExtensions.getState()).toMatchObject({items:[],selected:null,revision:'',busy:false});
  });
});

describe('beta.8 fertilizer calculation',()=>{
  function blend(level:number, index:number, count:number) {
    const input = emptyBlend();
    input.counts[index] = count;
    return evaluate({...input,level});
  }

  it('uses the exact level threshold and bag caps',()=>{
    expect(materials).toHaveLength(10);
    expect(evaluate(emptyBlend())).toMatchObject({bags:0,minutes:0});
    expect(blend(2,16,7)).toMatchObject({score:7,bags:2,minutes:160});
    expect(blend(3,16,7)).toMatchObject({score:7,bags:10,minutes:160});
    expect(blend(1,19,4)).toMatchObject({bags:15,minutes:240});
    expect(blend(12,19,4)).toMatchObject({bags:75,minutes:1200});
  });
  it('applies superior before faster when both thresholds are reached',()=>{
    const result = blend(4,0,2);
    expect(result).toMatchObject({nitrogen:10,phosphorus:10,potassium:10, superior:true,faster:false});
    expect(result.probabilities[1]).toBeCloseTo(0.375);
    const input = emptyBlend();
    input.counts[4] = 4;
    input.counts[32] = 3;
    expect(evaluate(input)).toMatchObject({nitrogen:0,potassium:2,phosphorus:6,superior:false,faster:true});
    expect(blend(4,0,1).probabilities).toEqual([0.5,0.25,0.25]);
  });
});
