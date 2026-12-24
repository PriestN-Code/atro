"""st105 #7 驗證（不經 Electron）：用 mpv IPC 照 monitor.js 的新流程載入 iPhone aac+apac 檔：
EDL 先 aid=no → track-list 選非 apac 的最後一條 audio → set aid；外部主混音（audio-files）選 external 軌。
用法：python3 -I verify_apac_mpv.py <iPhone .MOV> <主混音 wav>；輸出 JSON：每種流程的 mpv 錯誤行數與 audio-params 有無"""
import json, os, socket, subprocess, sys, time, tempfile
F, W = sys.argv[1], sys.argv[2]
def run(load_opts, ext, post):
    sk = tempfile.mktemp(suffix='.sock'); lg = tempfile.mktemp(suffix='.log')
    p = subprocess.Popen(['mpv', '--idle=yes', '--vo=null', '--ao=null', '--input-ipc-server=' + sk, '--log-file=' + lg, '--msg-level=all=error'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        if os.path.exists(sk): break
        time.sleep(0.1)
    s = socket.socket(socket.AF_UNIX); s.connect(sk); f = s.makefile('rw')
    def cmd(*a):
        f.write(json.dumps({'command': list(a)}) + '\n'); f.flush()
        while True:
            r = json.loads(f.readline())
            if 'error' in r: return r.get('data')
    L = len(F.encode()); e = 'edl://%%%d%%%s,start=1,length=8;!new_stream;%%%d%%%s,start=1,length=8' % (L, F, L, F) if ext is None else F
    cmd('loadfile', e, 'replace', 0, load_opts); time.sleep(1.5)
    tl = cmd('get_property', 'track-list') or []; au = [x for x in tl if x['type'] == 'audio']
    if post == 'edl': ids = [x['id'] for x in au if x['codec'] != 'apple_apac']; print('set', ids, cmd('set_property', 'aid', ids[-1]), file=sys.stderr)
    if post == 'ext': ex = [x for x in au if x.get('external')]; cmd('set_property', 'aid', ex[-1]['id'])
    time.sleep(0.6); ap = cmd('get_property', 'audio-params'); aid = cmd('get_property', 'aid'); p.kill()
    errs = [l for l in open(lg, errors='replace') if '[e]' in l] if os.path.exists(lg) else []
    return {'aid': aid, 'audio_params': bool(ap), 'errors': len(errs), 'first': errs[0].strip()[:100] if errs else ''}
print(json.dumps({'edl_aid=no→選aac': run('pause=no,aid=no', None, 'edl'),
                  'edl_舊(aid=2)': run('pause=no,aid=2', None, None),
                  '外部主混音_新(aid=no→external)': run('pause=no,start=1,audio-files=%%%d%%%s,aid=no' % (len(W.encode()), W), 'x', 'ext'),
                  '外部主混音_舊(aid=2)': run('pause=no,start=1,audio-files=%%%d%%%s,aid=2' % (len(W.encode()), W), 'x', None)}, ensure_ascii=False, indent=1))
