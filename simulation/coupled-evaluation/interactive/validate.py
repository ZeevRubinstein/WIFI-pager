"""Exercise the local console's real controls and independently inspect evidence.

Uses only loopback HTTP, the existing application, circuit and local backend.
No fabricated page-delivery events or substitute firmware are supplied.
"""
import argparse
import hashlib
import json
from pathlib import Path
import socket
import sqlite3
import time
import urllib.error
import urllib.request

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
ACTIVE=HERE.parent/'actual-board/active-loads'
BASE='http://127.0.0.1:18793'
checks=[]


def request(path,data=None,origin=BASE,header=True):
    headers={'Content-Type':'application/json','Origin':origin}
    if header:headers['X-Pager-Simulation']='1'
    req=urllib.request.Request(BASE+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
    with urllib.request.urlopen(req,timeout=45) as r:return json.load(r)


def wait(label,predicate,timeout=150):
    start=time.monotonic();last_progress=0
    while time.monotonic()-start<timeout:
        s=request('/state')
        if s.get('error'):raise AssertionError(s['error'])
        if predicate(s):
            checks.append({'check':label,'passed':True,'simulated_s':s.get('sample',{}).get('simulated_s')})
            print(label,'PASS',s.get('sample',{}).get('simulated_s'),flush=True)
            return s
        if time.monotonic()-last_progress>15:
            print('waiting',label,s.get('label'),s.get('sample',{}).get('simulated_s'),flush=True);last_progress=time.monotonic()
        time.sleep(.5)
    raise TimeoutError(label)


def reject(label,path,data,code,**kwargs):
    try:request(path,data,**kwargs)
    except urllib.error.HTTPError as e:assert e.code==code,(label,e.code,e.read())
    else:raise AssertionError(label+' was accepted')
    checks.append({'check':label,'passed':True})


def match(s,index):
    return any(x['pageId']==s['page']['id'] and x['index']==index for x in s.get('sample',{}).get('frame_matches',[]))


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--observe',action='store_true');ap.add_argument('--stop',action='store_true');a=ap.parse_args()
    if a.observe:
        s=request('/state');print(json.dumps({k:s.get(k) for k in ['running','starting','label','error','apiConfirmed','session','page','frameMatched']},indent=2));print(json.dumps({k:s.get('sample',{}).get(k) for k in ['simulated_s','wall_s','VBAT','VBUS_RAW','+3V3','u4a_supply_v','battery_conversions','vbus_conversions','frame_matches']},indent=2));return
    if a.stop:print(request('/stop',{}));return
    result={};tag=None
    try:
        request('/stop',{})
        reject('cross-origin start rejected','/start',{},403,origin='https://example.invalid')
        reject('missing control header rejected','/start',{},403,header=False)
        tag=request('/start',{})['session'];print('SESSION',tag,flush=True)
        reject('second simultaneous session rejected','/start',{},400)
        wait('actual firmware authenticated over HTTPS',lambda s:s.get('running') and s.get('apiConfirmed'))
        s=request('/state');assert not s['sample']['attached']
        reject('invalid key rejected','/key',{'key':'invalid'},400)
        page=request('/send-page',{'title':'Interactive circuit acceptance','body':'Real firmware and real backend.\nבדיקת מעגל ובקר','choices':['Received','Need help']})
        first=wait('complete message framebuffer matches backend',lambda s:s.get('frameMatched'))
        assert first['sample']['battery_conversions']>0 and first['sample']['vbus_conversions']>0
        request('/usb',{'attached':True})
        wait('USB attach raises VBUS and U4 supply',lambda s:s['sample']['attached'] and s['sample']['VBUS_RAW']>4 and s['sample']['u4a_supply_v']>4)
        request('/key',{'key':'next'})
        wait('Next selects actual first reply frame',lambda s:match(s,1))
        request('/key',{'key':'prev'})
        wait('Previous returns actual message frame',lambda s:match(s,0))
        request('/usb',{'attached':False})
        wait('USB removal drops U4 supply while MCU continues',lambda s:not s['sample']['attached'] and s['sample']['u4a_supply_v']<.1 and s['sample']['+3V3']>3)
        request('/key',{'key':'next'})
        choice=wait('battery-only reply frame rendered',lambda s:match(s,1))
        request('/key',{'key':'ok'})
        s=wait('confirmation step remains unanswered',lambda s:s['page']['status']=='pending' and match(s,1) and s['sample']['frame_sha256']!=choice['sample']['frame_sha256'])
        before=s['sample']['frame_sha256']
        request('/key',{'key':'back'})
        wait('Back cancels confirmation without replying',lambda s:s['page']['status']=='pending' and match(s,1) and s['sample']['frame_sha256']!=before)
        request('/usb',{'attached':True})
        wait('USB replug restores U4 supply',lambda s:s['sample']['attached'] and s['sample']['u4a_supply_v']>4)
        request('/key',{'key':'ok'})
        # Wait enough simulated time for the actual release debounce and render.
        at=request('/state')['sample']['simulated_s']
        wait('confirmation settles',lambda s:s['sample']['simulated_s']>=at+.2)
        request('/key',{'key':'ok'})
        final=wait('confirmed actual firmware reply persisted',lambda s:s.get('page',{}).get('status')=='answered')
        assert final['page']['reply']=='Received'
        with sqlite3.connect(f'file:{ACTIVE/"private"/(tag+".sqlite")}?mode=ro',uri=True) as db:
            saved=db.execute('SELECT answer FROM pages WHERE id=?',(page['id'],)).fetchone()
        assert saved and saved[0] is not None
        checks.append({'check':'reply independently present in real SQLite database','passed':True,'answer':saved[0]})
        result={'passed':True,'session':tag,'pageId':page['id'],'final_simulated_s':final['sample']['simulated_s'],'reply':final['page']['reply']}
        (HERE/'validation-final-state.json').write_text(json.dumps(final,indent=2)+'\n')
    except Exception as e:
        result={'passed':False,'session':tag,'error':str(e)}
        raise
    finally:
        try:
            request('/stop',{})
            s=request('/state');assert not s['running'] and not s['starting']
            checks.append({'check':'Stop ends the session','passed':True})
            if tag:
                receipt=json.loads((ACTIVE/'private'/tag/'cleanup.json').read_text())
                assert receipt['inputs_unchanged'] and all(x['returncode'] is not None for x in receipt['children'])
                with socket.socket() as sock:
                    sock.settimeout(2);assert sock.connect_ex(('127.0.0.1',18443))!=0
                checks.append({'check':'owned children terminal, backend port closed, runtime inputs unchanged','passed':True})
                result['cleanup']=receipt
        except Exception as e:result['cleanup_error']=str(e);result['passed']=False
        result['checks']=checks
        (HERE/'validation.json').write_text(json.dumps(result,indent=2)+'\n')
        print(json.dumps(result,indent=2),flush=True)


if __name__=='__main__':main()
