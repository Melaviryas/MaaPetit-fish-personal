import { afterEach, describe, expect, it, vi } from 'vitest';
import { CURRENT_VERSION, offer, readPrefs, restorePreferences, snapshotPreferences, UPDATE_PREFS,
  usePersonalUpdate, type Release } from '@/services/personalReleases';
import { quietPersonalBuild, formatIntegritySummary, type IntegrityReport } from '@/stores/integrityStore';

const invoke = vi.hoisted(() => vi.fn());
vi.mock('@tauri-apps/api/core', () => ({invoke}));
vi.mock('@/utils/paths', async original => ({...await original<typeof import('@/utils/paths')>(),isTauri:()=>true,isWindowsOS:()=>true}));

function storage() {
  const map = new Map<string,string>();
  vi.stubGlobal('localStorage', {
    get length(){return map.size;},
    key:(i:number)=>[...map.keys()][i],
    getItem:(k:string)=>map.get(k)??null,
    setItem:(k:string,v:string)=>map.set(k,v),
  });
  usePersonalUpdate.setState({prefs:readPrefs(),started:false,checking:false,notice:null,error:'',migrationError:''});
}

const candidate = (version:string, preview:boolean):Release => ({
  version, newer:true, preview, notes:'', token:version, folder:'folder', package:null,
});
const catalog = {current:CURRENT_VERSION,stable:candidate('0.7.0',false),preview:candidate('0.7.1-pre.1',true)};

afterEach(()=>{vi.unstubAllGlobals();invoke.mockReset()});

describe('personal release notices',()=>{
  it('only checks metadata once by default and never installs from a notice', async()=>{
    storage();
    invoke.mockResolvedValue(catalog);
    await Promise.all([usePersonalUpdate.getState().check(true),usePersonalUpdate.getState().check(true)]);
    expect(invoke).toHaveBeenCalledExactlyOnceWith('personal_release',{request:{op:'check'}});
    expect(usePersonalUpdate.getState().notice).toEqual(catalog.stable);
    usePersonalUpdate.getState().closeNotice(true);
    expect(readPrefs().dismissed).toEqual(['0.7.0']);
    expect(offer(catalog,readPrefs())).toBeNull();
    usePersonalUpdate.getState().put({preview:true});
    expect(offer(catalog,readPrefs())).toEqual(catalog.preview);
  });
  it('mute survives a restart without disabling checks; manual checks do not pop up', async()=>{
    storage();
    usePersonalUpdate.getState().put({quiet:true});
    invoke.mockResolvedValue(catalog);
    expect(readPrefs()).toMatchObject({quiet:true,check:true});
    await usePersonalUpdate.getState().check(true);
    expect(invoke).toHaveBeenCalledOnce();
    expect(usePersonalUpdate.getState().notice).toBeNull();
    usePersonalUpdate.getState().put({check:false,quiet:false});
    usePersonalUpdate.setState({started:false});
    await usePersonalUpdate.getState().check(true);
    expect(invoke).toHaveBeenCalledOnce();
    await usePersonalUpdate.getState().check(false);
    expect(invoke).toHaveBeenCalledTimes(2);
    expect(usePersonalUpdate.getState().notice).toBeNull();
  });
  it('only carries scoped UI settings and never overwrites later local edits', async()=>{
    storage();
    localStorage.setItem('personal.cooking.1','{"limit":"10"}');
    localStorage.setItem('session-token','secret');
    invoke.mockResolvedValue({[UPDATE_PREFS]:'{"quiet":true}', 'fish-personal.4:route':'{}',
      'personal.cooking.1':'{}', 'foreign':'never'});
    await restorePreferences();
    await restorePreferences();
    expect(invoke).toHaveBeenCalledOnce();
    expect(snapshotPreferences()).toEqual({[UPDATE_PREFS]:'{"quiet":true}',
      'personal.cooking.1':'{"limit":"10"}','fish-personal.4:route':'{}'});
    expect(readPrefs().quiet).toBe(true);
    expect(localStorage.getItem('foreign')).toBeNull();
  });
  it('keeps a migration error visible after automatic metadata refresh', async()=>{
    storage();
    invoke.mockRejectedValueOnce(new Error('corrupt'));
    await restorePreferences();
    invoke.mockResolvedValue(catalog);
    await usePersonalUpdate.getState().check(true);
    expect(usePersonalUpdate.getState().migrationError).toContain('无法读取迁移设置');
  });
  it('suppresses only expected missing upstream signature without masking real differences',()=>{
    const report:IntegrityReport = {status:'unofficial_build',reason:'signature_missing',mode:'full',
      checkedAt:'',manifestVersion:null,manifestCommit:null,missingCount:0,extraCount:0,modifiedCount:0,
      missingFiles:[],modifiedFiles:[],extraFiles:[]};
    expect(quietPersonalBuild(report)).toBe(true);
    expect(formatIntegritySummary(report)).toContain('signature_missing');
    expect(quietPersonalBuild({...report,reason:'signature_invalid'})).toBe(false);
    expect(quietPersonalBuild({...report,reason:'manifest_missing'})).toBe(false);
    expect(quietPersonalBuild({...report,status:'official_modified'})).toBe(false);
    expect(quietPersonalBuild({...report,modifiedCount:1})).toBe(false);
    expect(quietPersonalBuild({...report,extraFiles:['abc']})).toBe(false);
  });
});
