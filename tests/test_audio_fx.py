# aud1（2026-11-29）：一鍵人聲優化 audio_fx——濾鏡鏈（Python reel_audio.fx_chain＝輸出用）與 JS（tlshared AUDFX＝監視器用）逐字對拍 375 種旋鈕組合；
# 舊專案（沒有 audio_fx）濾鏡字串一字不差；reel_edit／reel_data 存檔清理；ffmpeg 真的吃得下整條鏈（沒有 ffmpeg 就略過那段）。
# 跑法：python3 -I -X utf8 tests/test_audio_fx.py（JS 對拍要 node）
import itertools, json, os, re, shutil, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_audio, reel_edit  # noqa: E402

bad = []
def ok(c, msg):
    if not c: bad.append(msg)

# aud1b：預設格依真人聲校（HP 90、低擱架 -8、亮度 9.0＋壓縮補償 -1.0＝4 kHz 合計 +11.5；FX_NR_HF／makeup 不變）
_d = reel_audio.fx_chain({'on': True})
ok('highpass=f=90:poles=2' in _d and 'lowshelf=f=200:g=-8' in _d and 'highshelf=f=4000:g=11.5' in _d, 'aud1b 預設鏈：HP90／低擱架-8／亮度 %r' % _d)
ok(reel_audio.FX_HP[2] == 90 and reel_audio.FX_LOWSH == ('-12', '-10', '-8', '-6', '-4') and reel_audio.FX_BRIGHT == (2.0, 5.5, 9.0, 12.5, 15.0), 'aud1b 表值')

# 1) 沒有 audio_fx＝沒有任何濾鏡；各種「沒開」都一樣
for x in (None, {}, {'on': False}, {'on': False, 'low': 4}, 'x', 5, {'on': 1}, {'on': 'true'}):
    ok(reel_audio.fx_chain(x) == '', 'off → 空字串 %r' % (x,))
story = [{'gain_db': -3, 'fade_in': 0.5}, {'gain_db': 0}]
f0, _ = reel_audio._voice_chain(story, [(0, 2), (2, 4)], 4 * 48000, 48000, 0, 'v')
story2 = [dict(story[0], audio_fx={'on': False, 'low': 3}), dict(story[1])]
f1, _ = reel_audio._voice_chain(story2, [(0, 2), (2, 4)], 4 * 48000, 48000, 0, 'v')
ok(f0 == f1, '關著的 audio_fx 不改變濾鏡字串（舊專案輸出不變）')
f2, cut = reel_audio._voice_chain([{'audio_fx': {'on': True}}, {}], [(0, 2), (2, 4)], 4 * 48000, 48000, 0, 'v')
ok(cut and 'highpass=f=90:poles=2' in f2.split('[sq0]')[0] and 'highpass' not in f2.split('[sq0]')[1], '只有第一段有 fx：第一段有鏈、第二段沒有 ' + f2[:300])
ok(f2.index('highpass') < f2.index('[sq0]'), 'fx 在片段淡入淡出／音量之前')
g = {'gain_db': -3}
f3, _ = reel_audio._voice_chain([dict(g, audio_fx={'on': True}), g], [(0, 2), (2, 4)], 4 * 48000, 48000, 0, 'v')
ok(f3.index('alimiter=limit=0.891251') < f3.index('volume=-3.000dB'), '使用者音量在最後一道')

# 2) 旁白：有 fx 才多一段；沒有 fx 時整條 filter 與改版前一字不差
with tempfile.TemporaryDirectory() as td:
    wav = os.path.join(td, 'v.wav')
    ff = shutil.which('ffmpeg')
    if ff:
        subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=f=220:d=3', wav], check=True)
        mk = lambda fx: reel_audio.build([], [], {'audio': {'loudnorm': False}}, 3.0, voice=[dict({'id': 'v1', 'file': wav, 'start_s': 0, 'in_s': 0, 'out_s': 3.0, 'gain_db': 0}, **({'audio_fx': fx} if fx else {}))], norm=False, probe=lambda p: 3.0)
        a, b, c = mk(None), mk({'on': False, 'low': 1}), mk({'on': True})
        ok(a and a['filter'] == b['filter'], '旁白關著＝濾鏡字串不變')
        ok(c and 'highpass=f=90:poles=2' in c['filter'] and 'afade=t=in' in c['filter'] and c['filter'].index('highpass') < c['filter'].index('afade'), '旁白開著：鏈在淡入之前')

# 2b) refui：片段／旁白帶匹配（關著人聲優化也作用）→ 輸出濾鏡串有 firequalizer／equalizer，且＝fx_chain 同一串（監視器 JS 鏈與它對拍過）；沒有 match＝一字不變
_mk = {'k': 'ref', 'curve': [[63, 3.0], [630, -2.5], [8000, 4.0]], 'amt': 70}
fm, _ = reel_audio._voice_chain([{'audio_fx': {'on': False, 'match': _mk}}, {'audio_fx': {'match': {'k': 'mic', 'mic': 'sm58_sm7b'}}}], [(0, 2), (2, 4)], 4 * 48000, 48000, 0, 'v')
ok(reel_audio.fx_chain({'match': _mk}) in fm and reel_audio.fx_chain({'match': {'k': 'mic', 'mic': 'sm58_sm7b'}}) in fm and 'gain_entry' in fm and 'entry(630,-1.8)' in fm, '輸出濾鏡串帶 match（人聲優化關著也作用；強度 70％＝630 Hz -2.5→-1.8）')
ok(fm.index('firequalizer') < fm.index('[sq0]') and 'highpass' not in fm, '匹配在片段淡入淡出／音量之前、沒開人聲優化＝沒有 highpass')
ok(reel_audio.fx_lag({'match': _mk}) == reel_audio.MT_LAG and reel_audio.fx_lag({'match': {'k': 'mic', 'mic': 'sm58_sm7b'}}) == 0, 'fx_lag：ref 晚 MT_LAG、mic（鐘形）不晚')

# 3) JS 對拍：375 組逐字相同（還有 clean／store 行為）
node = shutil.which('node')
def runjs(prog, arg):
    """node 跑一段程式（寫成暫存檔、參數走 stdin：AUDFX 區塊太長，Windows 命令列放不下）；程式裡用 ARG 讀參數。"""
    with tempfile.TemporaryDirectory() as td_:
        fp = os.path.join(td_, 'p.js'); open(fp, 'w', encoding='utf-8').write("const ARG = require('fs').readFileSync(0, 'utf8');\n" + prog)
        return subprocess.run([node, fp], input=arg, capture_output=True, text=True, encoding='utf-8')
if node:
    js = open(os.path.join(ROOT, 'desktop', 'tlshared.js'), encoding='utf-8').read()
    m = re.search(r'const AUDFX = \(\(\) => \{.*?\n  \}\)\(\);\n', js, re.S)
    ok(bool(m), '找得到 AUDFX 區塊')
    if m:
        CL = [{'on': True, 'low': 2.5}, {'on': True, 'low': 3.5}, {'on': 1}] + [{'on': True, 'low': v} for v in (None, '', ' ', [], [1], {}, '3', 'abc', True, False, 0, 4.4, -1)]   # 髒值：JS／Python 正規化要一致（null／""／[] 兩邊都丟）
        combos = [dict(zip(('low', 'bright', 'dyn', 'nr'), c), on=True) for c in itertools.product(range(5), range(5), range(5), range(3))]
        prog = m.group(0) + '\nconst C = JSON.parse(ARG); process.stdout.write(JSON.stringify({chains: C.c.map(x => AUDFX.chain(x)), store: [{on:true},{on:false},{on:false,low:3},{on:true,bright:3},{on:true,low:9,nr:-4},{on:true,dyn:1.5},{on:true,dyn:2.5}].map(x => AUDFX.store(x)), clean: C.cl.map(x => AUDFX.clean(x))}));'
        r = runjs(prog, json.dumps({'c': combos, 'cl': CL}))
        ok(r.returncode == 0, 'node 跑得動：' + (r.stderr or '')[-300:])
        if r.returncode == 0:
            J = json.loads(r.stdout); n = 0
            for x, jc in zip(combos, J['chains']):
                pc = reel_audio.fx_chain(x); n += 1
                ok(pc == jc, 'JS／Python 不同 %r\n py=%s\n js=%s' % (x, pc, jc))
            ok(n == 375, '375 組')
            ps = [reel_audio.fx_store(x) for x in ({'on': True}, {'on': False}, {'on': False, 'low': 3}, {'on': True, 'bright': 3}, {'on': True, 'low': 9, 'nr': -4}, {'on': True, 'dyn': 1.5}, {'on': True, 'dyn': 2.5})]
            ok(ps == J['store'], 'store 兩邊一致 py=%r js=%r' % (ps, J['store']))
            pcl = [reel_audio.fx_clean(x) for x in CL]
            ok(pcl == J['clean'], 'clean 兩邊一致（四捨五入 .5 取偶數）py=%r js=%r' % (pcl, J['clean']))

# 4) 存檔清理：reel_edit._clean_r7
w = []
s = {'audio_fx': {'on': True, 'low': 4, 'bright': 3, 'dyn': 9, 'nr': 'x', 'zzz': 1}}; reel_edit._clean_r7(s, 's1', 3.0, w)
ok(s['audio_fx'] == {'on': True, 'low': 4, 'dyn': 4}, '旋鈕夾範圍、預設值不存、亂寫的丟掉：%r' % s.get('audio_fx'))
s = {'audio_fx': {'on': True}}; reel_edit._clean_r7(s, 's1', 3.0, w); ok(s['audio_fx'] == {'on': True}, '開著且全預設＝只存 on')
s = {'audio_fx': {'on': False, 'bright': 3}}; reel_edit._clean_r7(s, 's1', 3.0, w); ok('audio_fx' not in s, '關著又全預設＝刪欄位')
s = {'audio_fx': {'on': False, 'low': 0}}; reel_edit._clean_r7(s, 's1', 3.0, w); ok(s['audio_fx'] == {'on': False, 'low': 0}, '關著但旋鈕有動＝留著')
s = {'audio_fx': 'oops'}; reel_edit._clean_r7(s, 's1', 3.0, w); ok('audio_fx' not in s, '不是物件＝刪')
s = {'gain_db': 1.0}; reel_edit._clean_r7(s, 's1', 3.0, w); ok('audio_fx' not in s, '沒動過不寫欄位')

# 5) ffmpeg 真的吃得下：每個極端組合跑一小段，沒有錯誤、沒有削波（真峰值 ≤ -0.8 dBFS）
ff = shutil.which('ffmpeg')
if ff:
    with tempfile.TemporaryDirectory() as td:
        for x in ({'on': True}, {'on': True, 'low': 0, 'bright': 0, 'dyn': 0, 'nr': 0}, {'on': True, 'low': 4, 'bright': 4, 'dyn': 4, 'nr': 2}):
            ch = reel_audio.fx_chain(x)
            r = subprocess.run([ff, '-hide_banner', '-nostats', '-y', '-f', 'lavfi', '-i', 'sine=f=300:d=2,volume=0.9', '-af', ch + ',ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace')
            pk = re.search(r'Peak:\s+(-?[\d.]+) dBFS', (r.stderr or '').split('Summary:')[-1])
            ok(r.returncode == 0, 'ffmpeg 失敗 %r：%s' % (x, (r.stderr or '')[-200:]))
            ok(pk is not None and float(pk.group(1)) <= -0.8, '峰值超過 -0.8 dBFS %r：%s' % (x, pk.group(1) if pk else None))

# ---------- aud2 弧線 EQ（audio_fx.eq）----------
EQ_CASES = [
    {'on': True, 'eq': [{'t': 'bell', 'f': 630, 'g': -9, 'q': 4}, {'t': 'hp', 'f': 100, 'q': 0.707}]},
    {'on': False, 'eq': [{'t': 'hs', 'f': 8000.4, 'g': 3.25, 'q': 0.705}, {'t': 'ls', 'f': 150, 'g': -4.15, 'q': 0.71}]},
    {'eq': [{'t': 'lp', 'f': 99999, 'q': 50}, {'t': 'bell', 'f': -5, 'g': 40, 'q': 0}, {'t': 'zz', 'f': 1}, {'t': 'bell', 'f': 'x'}, {'t': 'bell', 'f': 1000, 'g': -2.35, 'q': 1.005, 'on': False}]},
    {'on': True, 'low': 4, 'eq': [dict(b) for b in reel_audio.EQ_DEF]},
    {'on': True, 'eq': [{'t': 'bell', 'f': 1000, 'g': 0, 'q': 1}] * 9},
    {'on': True, 'eq': 'x'}, {'on': True, 'eq': []},
]
_e = reel_audio.fx_chain({'on': True, 'eq': [{'t': 'bell', 'f': 630, 'g': -9, 'q': 4}]})
ok(_e.index('equalizer=f=630:t=q:w=4:g=-9') > _e.index('acompressor') and _e.index('equalizer=f=630') < _e.index('alimiter'), 'EQ 在壓縮之後、限幅之前 ' + _e)
ok(reel_audio.fx_chain({'eq': [{'t': 'bell', 'f': 630, 'g': -9, 'q': 4}]}) == 'equalizer=f=630:t=q:w=4:g=-9', '人聲優化關著＝EQ 單獨作用（沒有壓縮／限幅）')
ok(reel_audio.fx_chain({'on': True, 'eq': [dict(b) for b in reel_audio.EQ_DEF]}) == reel_audio.fx_chain({'on': True}), '預設 6 段（全 0 dB、高通關）＝跟沒有 EQ 一字不差')
ok(reel_audio.fx_store({'on': False, 'eq': [dict(b) for b in reel_audio.EQ_DEF]}) is None, '預設 6 段又關著＝刪欄位')
ok(reel_audio.fx_store({'on': False, 'eq': [{'t': 'bell', 'f': 630, 'g': -9, 'q': 4}]}) == {'on': False, 'eq': [{'t': 'bell', 'f': 630, 'g': -9.0, 'q': 4.0}]}, 'EQ 有動＝存（關著也存）')
f4, cut4 = reel_audio._voice_chain([{'audio_fx': {'eq': [{'t': 'bell', 'f': 630, 'g': -9, 'q': 4}]}}, {}], [(0, 2), (2, 4)], 4 * 48000, 48000, 0, 'v')
ok(cut4 and 'equalizer=f=630' in f4.split('[sq0]')[0], '只有 EQ（人聲優化關）也會切段套上 ' + f4[:200])
s = {'audio_fx': {'on': True, 'eq': [{'t': 'bell', 'f': 630, 'g': -9, 'q': 4}, {'t': 'nope'}]}}; reel_edit._clean_r7(s, 's1', 3.0, w)
ok(s['audio_fx'] == {'on': True, 'eq': [{'t': 'bell', 'f': 630, 'g': -9.0, 'q': 4.0}]}, '存檔清理 EQ：%r' % s.get('audio_fx'))
if node:
    js = open(os.path.join(ROOT, 'desktop', 'tlshared.js'), encoding='utf-8').read()
    m = re.search(r'const AUDFX = \(\(\) => \{.*?\n  \}\)\(\);\n', js, re.S)
    FR = [20 * (1000 ** (i / 119.0)) for i in range(120)]
    BANDS = [{'t': 'bell', 'f': 630, 'g': -9, 'q': 4}, {'t': 'bell', 'f': 3000, 'g': 6, 'q': 0.7}, {'t': 'ls', 'f': 150, 'g': -4, 'q': 0.71}, {'t': 'hs', 'f': 8000, 'g': 5, 'q': 0.71},
             {'t': 'hp', 'f': 90, 'q': 0.71}, {'t': 'lp', 'f': 12000, 'q': 1.2}, {'t': 'bell', 'f': 60, 'g': 12, 'q': 8}, {'t': 'hs', 'f': 15000, 'g': -12, 'q': 2}]
    prog = m.group(0) + '\nconst C = JSON.parse(ARG); process.stdout.write(JSON.stringify({chains: C.cases.map(x => AUDFX.chain(x)), named: C.cases.map(x => AUDFX.chain(x, true)), store: C.cases.map(x => AUDFX.store(x)), resp: C.bands.map(b => C.fr.map(f => AUDFX.eqDb([AUDFX.eqBand(b)], f, 48000))), sum: C.fr.map(f => AUDFX.eqDb(C.bands.map(AUDFX.eqBand), f, 48000))}));'
    r = runjs(prog, json.dumps({'cases': EQ_CASES, 'bands': BANDS, 'fr': FR}))
    ok(r.returncode == 0, 'node EQ：' + (r.stderr or '')[-300:])
    if r.returncode == 0:
        J = json.loads(r.stdout)
        for x, jc, jn, js_ in zip(EQ_CASES, J['chains'], J['named'], J['store']):
            ok(reel_audio.fx_chain(x) == jc, 'EQ 鏈 JS／Python 不同 %r\n py=%s\n js=%s' % (x, reel_audio.fx_chain(x), jc))
            ok(re.sub(r'@q\d', '', jn) == jc and (jn.count('@q') == jc.count('t=q:w=') - jc.count('equalizer=f=250')), '帶名字版本＝去掉 @qN 後相同 %s' % jn)
            ok(reel_audio.fx_store(x) == js_, 'EQ store 兩邊一致 py=%r js=%r' % (reel_audio.fx_store(x), js_))
        # 對拍：JS 算的曲線 vs ffmpeg 真的過濾（衝擊響應 FFT），每段與總和都 ≤0.2 dB（20 Hz～20 kHz、120 點）
        try:
            import numpy as np
        except Exception:
            np = None
        if np is not None and ff:
            with tempfile.TemporaryDirectory() as td:
                imp = os.path.join(td, 'imp.f32'); N = 1 << 17
                x0 = np.zeros(N, np.float32); x0[0] = 1.0; x0.tofile(imp)
                def ffresp(chain):
                    out = os.path.join(td, 'o.f32')
                    rr = subprocess.run([ff, '-v', 'error', '-y', '-f', 'f32le', '-ar', '48000', '-ac', '1', '-i', imp, '-af', 'aformat=sample_fmts=dbl,' + chain, '-f', 'f32le', '-c:a', 'pcm_f32le', out], capture_output=True, text=True)
                    if rr.returncode: return None
                    y = np.fromfile(out, np.float32).astype(np.float64)[:N]; H = np.fft.rfft(y, N); fr = np.fft.rfftfreq(N, 1 / 48000.0)
                    return np.interp(FR, fr, 20 * np.log10(np.maximum(np.abs(H), 1e-12)))
                worst = 0.0
                for b, jr in zip(BANDS, J['resp']):
                    fr_ = ffresp(reel_audio.eq_chain([reel_audio.eq_band(b)]))
                    ok(fr_ is not None, 'ffmpeg 跑 EQ 段 %r' % b)
                    if fr_ is None: continue
                    d = float(np.max(np.abs(fr_ - np.array(jr)))); worst = max(worst, d)
                    ok(d <= 0.2, 'JS 曲線 vs ffmpeg 誤差 %.3f dB > 0.2：%r' % (d, b))
                fr_ = ffresp(reel_audio.eq_chain([reel_audio.eq_band(b) for b in BANDS[:6]]))
                if fr_ is not None:
                    js6 = runjs(m.group(0) + '\nconst C=JSON.parse(ARG);process.stdout.write(JSON.stringify(C.fr.map(f=>AUDFX.eqDb(C.b.map(AUDFX.eqBand),f,48000))))', json.dumps({'fr': FR, 'b': BANDS[:6]})).stdout
                    d = float(np.max(np.abs(fr_ - np.array(json.loads(js6))))); worst = max(worst, d)
                    ok(d <= 0.2, '6 段總和 JS vs ffmpeg 誤差 %.3f dB' % d)
                print('EQ 對拍最大誤差 %.4f dB' % worst)

# 6) aud1 audfix：去噪 afftdn 固定晚 25 ms——輸出每段多取尾巴、鏈裡切掉開頭＝時間不動、接點沒洞（RMS 量法；有 ffmpeg 才跑）
import array, math
def _pcm(args):
    r = subprocess.run([ff, '-v', 'error'] + args + ['-f', 'f32le', '-ac', '1', '-'], capture_output=True)
    a = array.array('f'); a.frombytes(r.stdout); return a
def _rms(a, t0, t1, sr=48000):
    seg = a[int(t0 * sr):int(t1 * sr)]; return math.sqrt(sum(x * x for x in seg) / max(1, len(seg)))
if ff:
    SR = 48000
    for nr in (1, 2):   # 脈衝（700 Hz 音框 1.0～1.3 s）：過鏈前後起訖位置相同（容許 2 ms）
        tone = 'sine=f=700:r=%d:d=2,volume=enable=\'lt(t,1)+gt(t,1.3)\':volume=0' % SR
        ref = _pcm(['-f', 'lavfi', '-i', tone]); out = _pcm(['-f', 'lavfi', '-i', tone, '-af', reel_audio.fx_chain({'on': True, 'nr': nr, 'low': 0, 'dyn': 0}).split(',acompressor')[0]])
        on = lambda a: next(k for k, x in enumerate(a) if abs(x) > 0.02)
        ok(abs(on(out) - on(ref)) <= 96, 'afftdn nr=%d 脈衝起點位移 %d 樣本（要 ≤96）' % (nr, on(out) - on(ref)))
        off = lambda a: len(a) - next(k for k, x in enumerate(reversed(a)) if abs(x) > 0.02)
        ok(abs(off(out) - off(ref)) <= 400 and len(out) == len(ref) - 1200, 'afftdn nr=%d 脈衝終點位移 %d、長度 %d vs %d' % (nr, off(out) - off(ref), len(out), len(ref)))
    # 兩段 [0,2)[2,4) 都開 fx（預設 nr=1），餵 300 Hz 連續音：接點 ±25 ms 的 RMS 跟沒開 fx 時相同量級（修前＝0.0001）
    for story in ([{'audio_fx': {'on': True}}, {'audio_fx': {'on': True}}], [{'audio_fx': {'on': True}}, {}]):
        fc, cut = reel_audio._voice_chain(story, [(0, 2), (2, 4)], 4 * SR, SR, 0, 'v')
        a = _pcm(['-f', 'lavfi', '-i', 'sine=f=300:r=%d:d=4,volume=0.25' % SR, '-filter_complex', fc, '-map', '[v]'])
        ok(cut and len(a) == 4 * SR, '兩段輸出長度 %d' % len(a))
        r0, r1, r2, r3 = _rms(a, 0, .025), _rms(a, 1.0, 1.1), _rms(a, 1.975, 2.0), _rms(a, 2.0, 2.025)
        ok(r0 > 0.02 and r2 > 0.02 and r3 > 0.02, '接點沒洞：開頭 %.4f／1.975～2.0 %.4f／2.0～2.025 %.4f（要 >0.02）' % (r0, r2, r3))
    # 監視器（mpv 的 lavfi af，跟 desktop/reel/monitor.js 同一串鏈）：脈衝起點跟沒開去噪時一致（沒有 mpv 就略過）
    mpv = shutil.which('mpv')
    if mpv:
        with tempfile.TemporaryDirectory() as td:
            tw = os.path.join(td, 't.wav'); subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', "sine=f=700:r=48000:d=2,volume=enable='lt(t,1)+gt(t,1.3)':volume=0", tw], check=True)
            def mp(chain):
                ow = os.path.join(td, 'o.wav'); subprocess.run([mpv, '--no-config', '--no-video', '--really-quiet', '--ao=pcm', '--ao-pcm-file=' + ow, '--af=lavfi=[asetnsamples=n=48:p=0,%s]' % chain, tw], check=True)
                a = _pcm(['-i', ow]); return next(k for k, x in enumerate(a) if abs(x) > 0.02)
            c0 = reel_audio.fx_chain({'on': True, 'low': 0, 'dyn': 0}).split(',acompressor')[0]
            ok(abs(mp(c0) - mp('highpass=f=110:poles=2')) <= 96, '監視器 mpv：去噪鏈脈衝起點跟沒去噪相同（±2 ms）')
    # 旁白（build）：開頭沒有 25 ms 靜音、尾巴沒少
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, 'v.wav'); subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=f=300:r=%d:d=3,volume=0.25' % SR, wav], check=True)
        v = dict({'id': 'v1', 'file': wav, 'start_s': 0, 'in_s': 0, 'out_s': 3.0, 'gain_db': 0}, audio_fx={'on': True})
        b = reel_audio.build([], [], {'audio': {'loudnorm': False}}, 3.0, voice=[v], norm=False, probe=lambda p: 3.0)
        ok(b is not None, '旁白 build 有輸出')
        if b:
            a = _pcm(['-f', 'lavfi', '-t', '3', '-i', 'anullsrc=r=%d:cl=stereo' % SR] + b['inputs'] + ['-filter_complex', b['filter'], '-map', b['out']])
            ok(len(a) == 3 * SR and _rms(a, 0.021, 0.024) > 0.02 and _rms(a, 2.976, 2.979) > 0.02, '旁白開頭／尾巴有聲音（沒位移）：長度 %d、開頭 %.4f、尾 %.4f' % (len(a), _rms(a, 0.021, 0.024), _rms(a, 2.976, 2.979)))

# ---------- aud3：參考匹配（audio_fx.match）、訪談每人一軌＋總線、聲音輸出 ----------
# 修前紅：舊版 reel_audio 沒有 mt_*／talk_*（AttributeError 記成失敗）。合成夾具：兩人輪流講（雜訊乘音節包絡）、互相漏音 -22 dB。
def _aud3():
    import numpy as np
    R = reel_audio
    # 1) 資料清理＋濾鏡字串（舊專案不變：沒有 match＝跟以前一字不差）
    ok(R.mt_clean({'k': 'mic', 'mic': 'nope'}) is None and R.mt_clean({'k': 'ref', 'curve': []}) is None and R.mt_clean('x') is None, 'mt_clean 不合法＝None')
    m = R.mt_clean({'k': 'ref', 'curve': [[63, -1.25], [1000, 0], [800, 3], [8000, 30]], 'amt': 100})
    ok(m == {'k': 'ref', 'curve': [[63, -1.2], [1000, 0.0], [8000, 12.0]]}, 'mt_clean 正規化（遞增、夾 ±12、amt 100 不存）%r' % m)
    c = R.fx_chain({'on': True, 'match': {'k': 'mic', 'mic': 'sm58_sm7b'}})
    ok('equalizer=f=1263:t=q:w=2.47:g=2.2' in c and c.index('highshelf=f=4000') < c.index('f=1263') < c.index('alimiter'), 'R14 SM58→SM7B 在壓縮與固定補償之後、限幅之前 %s' % c)
    c = R.fx_chain({'on': True, 'match': m, 'eq': [{'t': 'bell', 'f': 500, 'g': 3, 'q': 1}]})
    ok(c.index('firequalizer') < c.index('equalizer=f=500') < c.index('alimiter') and R.MT_LAG_CUT in c and 'scale=loglog' not in c, 'R3：匹配在壓縮後、使用者 EQ 前；FIR 延遲當場切掉 %s' % c)
    ok(R.fx_lag({'on': True, 'nr': 0, 'match': m}) == R.MT_LAG and R.fx_lag({'match': m}) == R.MT_LAG and R.fx_lag({'on': True, 'nr': 0}) == 0, 'fx_lag 含匹配延遲')
    ok(R.fx_chain({'match': {'k': 'mic', 'mic': 'sm58_sm7b', 'amt': 0}}) == '', 'amt 0＝沒有濾鏡')
    ok(R.fx_store({'on': False, 'match': m}) == {'on': False, 'match': m}, '關著也記得匹配')
    ok(R.bus_clean(None) is None and R.bus_clean({'comp': 1}) is None and R.bus_clean({'on': True, 'comp': 5, 'gate': 'x'}) == {'on': True, 'comp': 2}, 'bus_clean 預設不存')
    ok(not R.bus_on({}) and not R.bus_on({'audio': {'target_lufs': -24}}) and R.bus_on({'audio': {'bus': {'on': True}}}), 'bus_on：舊專案＝關')
    ok(R.talk_master({}, '/nonexistent') == '', '沒開＝talk_master 回空（export_mp4 照舊主混音）')
    if node and m_:
        P = [{'on': True, 'match': {'k': 'mic', 'mic': 'sm58_sm7b', 'amt': 55}}, {'match': {'k': 'ref', 'curve': [[63, -1.25], [1000, 0], [8000, 3.35]], 'amt': '120', 'same': True, 'ref': '/r.wav'}},
             {'on': True, 'nr': 2, 'match': {'k': 'ref', 'curve': [[100, 0.04]]}}, {'on': True, 'match': {'k': 'zz'}}, {'on': False, 'low': 3, 'match': {'k': 'ref', 'curve': [['a', 1], [200, None], [300, 2]]}}]
        r = runjs(m_.group(0) + '\nconst C = JSON.parse(ARG); process.stdout.write(JSON.stringify(C.map(x => [AUDFX.chain(x), AUDFX.store(x)])));', json.dumps(P))
        J = json.loads(r.stdout) if r.returncode == 0 else []
        ok(len(J) == len(P) and all(j == [R.fx_chain(x), R.fx_store(x)] for x, j in zip(P, J)), 'match JS／Python 對拍 %r' % (J,))
    ff = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
    if not os.path.exists(ff): return
    td = tempfile.mkdtemp(prefix='aud3t_')
    try:
        sr, T = 48000, 48.0; n = int(sr * T); rng = np.random.default_rng(3); t = np.arange(n) / sr
        k = np.ones(int(sr * 0.06)) / int(sr * 0.06)
        syl = np.repeat(rng.random(int(T * 8) + 1) ** 2, sr // 8)[:n]; syl = np.convolve(syl, k, 'same')   # 不規則音節（週期訊號倒著放也一樣像，R10 測不出來）
        cut = np.cumsum(rng.uniform(1.5, 6.0, 40)); turn = (np.searchsorted(cut, t) % 2 == 0).astype(float)   # 不規則換人
        def voice(seed): x = np.random.default_rng(seed).standard_normal(n); return np.convolve(x, [1, 0.6, 0.2], 'same') * syl * (1 + 0.3 * np.sin(2 * np.pi * 0.11 * t + seed))
        A, B = voice(1) * turn * 0.08, voice(2) * (1 - turn) * 0.05
        def wav(name, x):
            p = os.path.join(td, name); subprocess.run([ff, '-v', 'error', '-y', '-f', 'f32le', '-ar', str(sr), '-ac', '1', '-i', '-', '-c:a', 'pcm_s24le', p], input=x.astype(np.float32).tobytes(), check=True); return p
        fa, fb = wav('a.wav', A + 0.08 * B + 1e-4 * rng.standard_normal(n)), wav('b.wav', B + 0.08 * A + 1e-4 * rng.standard_normal(n))
        proj = os.path.join(td, 'proj'); os.makedirs(proj)
        json.dump({'name': 't', 'mode': 'TALK', 'podcast': {'speakers': [{'name': 'A', 'audio': {'file': fa}}, {'name': 'B', 'audio': {'file': fb}}]}}, open(os.path.join(proj, 'project.json'), 'w'))
        import common
        # 2) R10：同集（參考＝同一段混音再加 EQ、晚 3 秒）／不同集（倒著放）
        mix = A + B
        same = wav('ref_same.wav', np.r_[np.zeros(3 * sr), mix][:n]); diff = wav('ref_diff.wav', mix[::-1].copy())
        c_ = dict(common.AM); L = lambda f: 10 * np.log10(common._am_levels(ff, {'file': f}, None, c_) + 1e-12)
        s1, s2 = R.mt_same(L(fa) * 0 + 10 * np.log10(10 ** (L(fa) / 10) + 10 ** (L(fb) / 10)), L(same)), R.mt_same(L(fa), L(diff))
        ok(s1['same'] and abs(s1['lag_s'] - 3.0) < 0.05, 'R10 同集＋時差 %r' % s1)
        ok(not s2['same'], 'R10 倒著放＝不同集 %r' % s2)
        # 3) 匹配回推：參考＝目標加已知 EQ（630 Hz -6、5 kHz 高擱架 +6）→ 曲線要找得回來；R5 低頻不高於參考
        shaped = wav('ref_eq.wav', np.zeros(1))
        subprocess.run([ff, '-v', 'error', '-y', '-i', fa, '-af', 'equalizer=f=630:t=q:w=2:g=-6,highshelf=f=5000:g=6', shaped], check=True)
        spec = common.load_spec(proj); r = R.talk_match(spec, proj, shaped, ff, progress=lambda *_: None)
        ok(r.get('ok') and r['same']['same'], '同一段＋EQ 的參考判成同集 %r' % (r.get('same'),))
        ra = (r.get('rows') or [{}])[0]; cv = dict((f, g) for f, g in (ra.get('match') or {}).get('curve', []))
        ok(cv and cv.get(630, 0) < -3 and cv.get(8000, 0) > 6, '曲線找得回 630 Hz 凹與高頻 %r' % cv)
        rp = ra.get('report') or {}
        ok(rp.get('low_over', 9) <= 0.5 and rp.get('max_abs', 99) <= 3.0, '匹配後各頻段差 ≤3 dB、低頻不高於參考（%s／%s）' % (rp.get('max_abs'), rp.get('low_over')))
        # 3b) 短片 reel_match（refui）：同一支檔的 4～40 秒片段、參考同上＝不同集做法（長期音色）；曲線與護欄同一套（mt_solve）
        rm = R.reel_match(fa, shaped, 4.0, 40.0, None, ff)
        cm = dict((f, g) for f, g in ((rm.get('match') or {}).get('curve') or []))
        ok(rm.get('ok') and rm['match']['k'] == 'ref' and rm['match'].get('same') is False and cm.get(630, 0) < -3 and cm.get(8000, 0) > 6, 'reel_match 找得回 630 Hz 凹與高頻 %r' % (rm.get('errors') or cm,))
        ok(rm['report']['low_over'] <= 0.5 and rm['report']['max_abs'] <= 3.5 and rm['frames'] >= 20, 'reel_match 各頻段差 ≤3.5 dB、低頻不高於參考（%s／%s）' % (rm['report']['max_abs'], rm['report']['low_over']))
        ok(R.fx_store({'on': True, 'match': rm['match']})['match'] == rm['match'], 'reel_match 的 match 直接存得進 audio_fx')
        rf = R.reel_match(fa, shaped, 4.0, 40.0, {'on': True}, ff)   # 人聲優化開著＝相對「現在這條鏈」量（壓縮後才比）：高通／亮度被補回來，套上後各頻段差仍小
        ok(rf.get('ok') and rf['report']['max_abs'] <= 3.5 and rf['match']['curve'] != rm['match']['curve'], 'reel_match 人聲優化開著：曲線跟著現在的鏈變（%s）' % (rf.get('errors') or rf['report']['max_abs']))
        ok(not R.reel_match(fa, '/nonexistent.wav', 0, 5, None, ff)['ok'] and not R.reel_match('/nonexistent.wav', shaped, 0, 5, None, ff)['ok'], 'reel_match 找不到檔＝ok False')

        ro = reel_edit.op_audio_match(proj, {'op': 'audio_match', 'file': fa, 'ref': shaped, 'in_s': 4, 'out_s': 40, 'fx': None})
        ok(ro.get('ok') and ro.get('op') == 'audio_match' and ro['match'] == rm['match'], 'reel_edit op audio_match 與 reel_match 同結果')
        if node and m_:                                                         # 這份曲線＋強度 70％的鏈：JS（監視器）＝Python（輸出）
            Pm = [{'on': True, 'match': rm['match']}, {'match': dict(rm['match'], amt=70)}, {'on': True, 'match': {'k': 'mic', 'mic': 'sm58_sm7b', 'amt': 80}}]
            r = runjs(m_.group(0) + '\nconst C = JSON.parse(ARG); process.stdout.write(JSON.stringify(C.map(x => [AUDFX.chain(x), AUDFX.store(x)])));', json.dumps(Pm))
            J = json.loads(r.stdout) if r.returncode == 0 else []
            ok(len(J) == 3 and all(j == [R.fx_chain(x), R.fx_store(x)] for x, j in zip(Pm, J)), '真實匹配曲線＋強度：JS／Python 鏈一致')
        # 4) 每人一軌＋總線：-14 ±0.3、真峰值 ≤ -1；gate 自動開；第二次沿用快取
        R.talk_set(proj, {'speakers': {'0': {'on': True}}, 'bus': {'on': True}})
        spec = common.load_spec(proj); st = R.talk_analyze(spec, proj, ff, progress=lambda *_: None)
        ok(st.get('ok') and st['pass']['i'] and st['pass']['tp'], '總線驗收 %r' % (st.get('final'),))
        ok(not common.am_available() or st.get('gate', {}).get('on') is True, 'R9 跨軌 gate 自動開 %r' % (st.get('gate'),))
        ok(R.talk_analyze(spec, proj, ff, progress=lambda *_: None).get('cached'), '簽章沒變＝沿用')
        ok(R.talk_master(spec, proj, ff) == st['file'] and os.path.exists(st['file']), 'bus.on＝talk_master 回處理後主檔')
        e = R.talk_export(spec, proj, '-19', 'wav', True, ff, progress=lambda *_: None)
        ok(e.get('ok') and e['report']['channels'] == 1 and abs(e['report']['final']['integrated'] + 19) <= 0.3 and len([f for f in e['files'] if '分軌' in f]) == 2, '-19 單聲道＋2 條分軌 %r' % (e.get('report', {}).get('final'),))
        ab = R.talk_ab(spec, proj, ff, progress=lambda *_: None)
        ok(ab.get('ok') and ab.get('a') and abs((ab.get('a_i') or 0) + ab.get('a_gain', 0) - (ab.get('b_i') or 0)) < 0.1, 'A/B 兩段音量拉齊 %r' % ab)
        P0 = json.load(open(os.path.join(proj, 'project.json')))
        ok(P0['podcast']['speakers'][0]['audio_fx'] == {'on': True} and 'audio_fx' not in P0['podcast']['speakers'][1] and P0['audio']['bus'] == {'on': True}, 'talk_set 只存動過的 %r' % P0)
        R.talk_set(proj, {'speakers': {'0': None}, 'bus': None}); P0 = json.load(open(os.path.join(proj, 'project.json')))
        ok('audio_fx' not in P0['podcast']['speakers'][0] and 'bus' not in P0.get('audio', {}), '清空＝刪欄位')
    finally: shutil.rmtree(td, ignore_errors=True)
m_ = re.search(r'const AUDFX = \(\(\) => \{.*?\n  \}\)\(\);\n', open(os.path.join(ROOT, 'desktop', 'tlshared.js'), encoding='utf-8').read(), re.S)
try: _aud3()
except Exception as e:
    import traceback; traceback.print_exc(); bad.append('aud3 例外：%r' % e)

# ---------- intaud2：訪談監視器即時聽處理後（audio.bus.mon）----------
# 修前紅：舊版沒有 talk_mon_graph／AUDFX.talkMon／talk_mon_env。① JS／Python 監視器圖逐字相同 ② 沒開 mon＝沒有 gate 包絡音軌（EDL 不變）
# ③ 真的用 mpv 播（EDL：兩人音軌＋gate 包絡 WAV，跟 edl_build 同樣的 !new_stream）→ 跟 talk_analyze 的主檔比 400 ms 窗 RMS：中位差 ≤0.5 dB
def _intaud2():
    import numpy as np, common
    R = reel_audio
    ok(R.bus_clean({'mon': True}) == {'mon': True} and R.bus_clean({'mon': 1}) is None, 'bus_clean 存 mon')
    T = [{'id': 3, 'env': 6, 'ch': None, 'fx': {'on': True, 'nr': 2, 'match': {'k': 'mic', 'mic': 'sm58_sm7b'}}, 'g': 10.2}, {'id': 4, 'env': None, 'ch': 1, 'fx': None, 'g': -0.004, 'mute': True},
         {'id': 5, 'env': 7, 'ch': 0, 'fx': {'eq': [{'t': 'bell', 'f': 500, 'g': 3, 'q': 1}]}, 'g': 16.3}]
    cases = [[T, 2.8, 1], [T[:1], -0.0, 0], [T[1:], 1.25, 2]]
    if node and m_:
        r = runjs(m_.group(0) + '\nconst C = JSON.parse(ARG); process.stdout.write(JSON.stringify(C.map(c => AUDFX.talkMon(c[0], c[1], c[2]))));', json.dumps(cases))
        J = json.loads(r.stdout) if r.returncode == 0 else []
        ok(len(J) == 3 and all(j == R.talk_mon_graph(*c) for c, j in zip(cases, J)), 'talkMon JS／Python 逐字相同 %r' % (r.stderr[-300:] if r.returncode else [j[:80] for j in J],))
    g = R.talk_mon_graph(T[:1], 2.8, 1)
    ok(g.endswith('pan=stereo|c0=c0|c1=c0[ao]') and 'amultiply' in g and 'aresample=192000' in g, '監視器圖＝輸出同一條總線 %s' % g[-200:])
    ff = shutil.which('ffmpeg'); mpv = shutil.which('mpv') or common.load_tools().get('mpv')
    if not ff: return
    td = tempfile.mkdtemp(prefix='intaud2t_')
    try:
        sr, Tn = 48000, 30.0; n = int(sr * Tn); rng = np.random.default_rng(5); t = np.arange(n) / sr
        syl = np.convolve(np.repeat(rng.random(int(Tn * 8) + 1) ** 2, sr // 8)[:n], np.ones(2880) / 2880, 'same')
        turn = (np.searchsorted(np.cumsum(rng.uniform(1.5, 5.0, 30)), t) % 2 == 0).astype(float)
        vo = lambda s: np.convolve(np.random.default_rng(s).standard_normal(n), [1, 0.6, 0.2], 'same') * syl
        A, B = vo(1) * turn * 0.08, vo(2) * (1 - turn) * 0.05
        def wav(name, x):
            p = os.path.join(td, name); subprocess.run([ff, '-v', 'error', '-y', '-f', 'f32le', '-ar', str(sr), '-ac', '1', '-i', '-', '-c:a', 'pcm_s24le', p], input=x.astype(np.float32).tobytes(), check=True); return p
        fa, fb = wav('a.wav', A + 0.08 * B + 1e-4 * rng.standard_normal(n)), wav('b.wav', B + 0.08 * A + 1e-4 * rng.standard_normal(n))
        proj = os.path.join(td, 'proj'); os.makedirs(proj)
        json.dump({'name': 't', 'mode': 'TALK', 'podcast': {'speakers': [{'name': 'A', 'audio': {'file': fa}}, {'name': 'B', 'audio': {'file': fb}}]}}, open(os.path.join(proj, 'project.json'), 'w'))
        R.talk_set(proj, {'speakers': {'0': {'on': True, 'nr': 2}, '1': {'on': True, 'match': {'k': 'mic', 'mic': 'sm58_sm7b'}}}, 'bus': {'on': True}})
        spec = common.load_spec(proj)
        ok(R.talk_mon_env(spec, proj, ff) == [], '沒開 mon＝沒有 gate 包絡音軌（EDL 不變）')
        st = R.talk_analyze(spec, proj, ff, progress=lambda *_: None)
        ok(st.get('ok') and (st['gate']['on'] or not common.am_available()), 'analyze＋gate 開 %r' % (st.get('gate'),))
        R.talk_set(proj, {'bus': dict(R.bus_clean(common.get_path(spec, 'audio.bus')), mon=True)}); spec = common.load_spec(proj)
        env = R.talk_mon_env(spec, proj, ff)
        ok(not common.am_available() or ([k for k, _ in env] == ['A', 'B'] and all(os.path.getsize(f) > 44 for _, f in env)), 'mon＋gate 開＝兩條包絡 WAV %r' % env)
        if not mpv or not os.path.exists(mpv) or len(env) != 2: return
        seg = lambda p: '%%%d%%%s' % (len(p.replace('\\', '/').encode('utf-8')), p.replace('\\', '/'))
        edl = os.path.join(td, 'm.edl'); open(edl, 'w', encoding='utf-8', newline='\n').write('\n'.join(['# mpv EDL v0', seg(fa), '!new_stream', seg(fb), '!new_stream', seg(env[0][1]), '!new_stream', seg(env[1][1])]) + '\n')
        tr = [{'id': 1 + i, 'env': 3 + i, 'ch': None, 'fx': r['fx'], 'g': r['gain_db']} for i, r in enumerate(st['rows'])]
        gr = R.talk_mon_graph(tr, st['bus_db'], st['comp']); ow = os.path.join(td, 'mon.wav')
        rr = subprocess.run([mpv, '--no-config', '--no-video', '--really-quiet', '--ao=pcm', '--ao-pcm-file=' + ow, '--audio-samplerate=48000', '--start=2', '--hr-seek=yes', '--lavfi-complex=' + gr, edl], capture_output=True, text=True)   # 從 2 秒 seek 進去播（＝監視器實際情況：seek 後重建圖）
        ok(rr.returncode == 0 and os.path.exists(ow), 'mpv 播得動監視器圖：' + (rr.stderr or '')[-300:])
        if rr.returncode: return
        a = np.asarray(_pcm(['-i', ow]), float); b = np.asarray(_pcm(['-i', st['file']]), float)[2 * sr:]; W = int(0.4 * sr); k = min(len(a), len(b)) // W
        ra = np.sqrt((a[:k * W].reshape(k, W) ** 2).mean(1) + 1e-12); rb = np.sqrt((b[:k * W].reshape(k, W) ** 2).mean(1) + 1e-12)
        m = (rb > 1e-3); d = np.abs(20 * np.log10(ra[m] / rb[m]))
        ok(m.sum() > 20 and np.median(d) <= 0.5, '監視器 mpv vs 輸出主檔 400 ms RMS 中位差 %.3f dB（%d 窗；要 ≤0.5）' % (float(np.median(d)) if m.any() else -1, int(m.sum())))
        print('intaud2 監視器 vs 輸出：RMS 中位差 %.3f dB、P95 %.3f dB（%d 窗）' % (float(np.median(d)), float(np.percentile(d, 95)), int(m.sum())))
    finally: shutil.rmtree(td, ignore_errors=True)
try: _intaud2()
except Exception as e:
    import traceback; traceback.print_exc(); bad.append('intaud2 例外：%r' % e)


# ---------- intaud2-2：短片監視器（desktop/reel/monitor.js）同一個 bug ----------
# 去噪／匹配 FIR 的延遲補償 atrim＋PTS-STARTPTS：mpv 每次 seek 重建圖 → 時間戳歸零，seek 卡住（無頭實測 5 秒逾時）、聲音錯位。
# 這裡直接從 monitor.js 抽出 fxGate／fxPlan／fxAf 原樣在 node 跑（一道兩支：0～30 秒去噪、30～60 秒沒有），產出的 af 字串給真 mpv 從 5 秒／35 秒 seek 進去渲染，
# 跟輸出公式（ffmpeg：去噪鏈＋atrim 從 0 開始）比：互相關時差要 0（±1 ms）。修前（HEAD 版）＝錯開約 100 ms。
def _reelmon():
    import numpy as np, common
    ff = shutil.which('ffmpeg'); mpv = shutil.which('mpv') or common.load_tools().get('mpv')
    src = open(os.path.join(ROOT, 'desktop', 'reel', 'monitor.js'), encoding='utf-8').read()
    def grab(pat):
        m = re.search(pat, src, re.S); ok(bool(m), 'monitor.js 找得到 %s' % pat[:40]); return m.group(0) if m else ''
    parts = [grab(r"  const ENV_N = [^;]*;"), grab(r"  const fxGate = [^\n]*\n"), grab(r"  function fxPlan\(.*?\n  \}\n"), grab(r"  function fxAf\(.*?\n  \}\n")]
    if not (node and m_ and all(parts) and ff): return
    nr = reel_audio.fx_chain({'on': True, 'nr': 1})
    prog = m_.group(0) + '\nconst window = { TLSHARED: { AUDFX } };\nconst f5 = v => (+v).toFixed(5);\n' + ''.join(parts) + \
        '\nconst C = JSON.parse(ARG); process.stdout.write(JSON.stringify({ two: fxAf([{ s0: 0, s1: 30, fx: C.nr }, { s0: 30, s1: 60, fx: "" }], "t"), one: fxAf([{ s0: 0, s1: 60, fx: C.nr }], "t") }));'
    r = runjs(prog, json.dumps({'nr': nr}))
    ok(r.returncode == 0, 'node 跑 monitor.js fxAf：' + (r.stderr or '')[-300:])
    if r.returncode or not mpv or not os.path.exists(mpv): return
    A = json.loads(r.stdout)
    ok('PTS-STARTPTS' not in A['one'] + A['two'], '監視器 af 不再有 PTS-STARTPTS（seek 會歸零）%s' % A['one'][-120:])
    td = tempfile.mkdtemp(prefix='reelmon_')
    try:
        w = os.path.join(td, 'p.wav'); subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'anoisesrc=c=pink:d=60:r=48000:a=0.1:s=7', '-ac', '1', w], check=True)
        rd = lambda f: np.asarray(_pcm(['-i', f]), float); sr = 48000
        refs = {'one': rd_ff(ff, w, nr, td, 'r1', 60, sr), 'two': None}
        a = rd_ff(ff, w, nr, td, 'r2', 30, sr); b = rd(w)[30 * sr:]; refs['two'] = np.r_[a[:30 * sr], b]
        for k in ('one', 'two'):
            for t0 in (5, 35):
                ow = os.path.join(td, 'o.wav'); subprocess.run([mpv, '--no-config', '--no-video', '--really-quiet', '--ao=pcm', '--ao-pcm-file=' + ow, '--start=%d' % t0, '--length=3', '--hr-seek=yes', '--af=' + A[k], w], check=True, stdin=subprocess.DEVNULL, timeout=60)
                o = rd(ow); seg = o[4800:4800 + sr]; ref = refs[k]
                lag = max((float(np.dot(seg, ref[t0 * sr + 4800 + L:t0 * sr + 4800 + L + sr])), L) for L in range(-9600, 9601, 24))[1]
                ok(len(o) >= 3 * sr - 480 and abs(lag) <= 48, '短片監視器 %s：從 %d 秒 seek 進去、跟輸出時差 %d 樣本（要 0±48）長度 %d' % (k, t0, lag, len(o)))
    finally: shutil.rmtree(td, ignore_errors=True)
def rd_ff(ff, w, chain, td, name, dur, sr):
    """輸出公式：去噪鏈（含 atrim 補償，從 0 開始）處理前 dur 秒。"""
    import numpy as np
    o = os.path.join(td, name + '.wav'); subprocess.run([ff, '-v', 'error', '-y', '-i', w, '-af', chain, '-t', str(dur), o], check=True)
    return np.asarray(_pcm(['-i', o]), float)
try: _reelmon()
except Exception as e:
    import traceback; traceback.print_exc(); bad.append('reelmon 例外：%r' % e)

# W1 閘門（2026-12-07；設計_通用聲音面板 §1.7）：舊格式 → fx_v1_to_v2 → 新鏈，跟舊鏈 fx_chain_v1 比。
# (a) 字串：全格（5×5×5×3 旋鈕 × on 三態 × EQ／匹配／去齒音／嗡聲）一字不差、延遲一樣、存成 JSON 再讀回一樣。
# (b) 聲音：同一段素材、代表性設定，ffmpeg 舊鏈 vs 新鏈相減，差值峰值 < -90 dBFS 或逐位元相同。W2～W4 每期都要跑這段。
def _w1():
    import array, math
    R = reel_audio
    eqs = [None, [{'t': 'bell', 'f': 1000, 'g': 3, 'q': 2}], [{'t': 'hp', 'f': 120, 'q': 0.71}, {'t': 'hs', 'f': 9000, 'g': -4.5, 'q': 0.71}]]
    mts = [None, {'k': 'mic', 'mic': 'sm58_sm7b', 'amt': 55}, {'k': 'ref', 'curve': [[63, -1.25], [1000, 0], [8000, 3.35]], 'amt': 120}]
    n = 0
    for on in (True, False, None):
        for lo, br, dy, nr in itertools.product(range(5), range(5), range(5), range(3)):
            for e, m, de, hm in itertools.product(eqs, mts, (None, 1, 2), (None, 50, 60)):
                x = {'low': lo, 'bright': br, 'dyn': dy, 'nr': nr}
                if on is not None: x['on'] = on
                if e: x['eq'] = e
                if m: x['match'] = m
                if de: x['deess'] = de
                if hm: x['hum'] = hm
                n += 1
                v2 = json.loads(json.dumps(R.fx_v1_to_v2(x)))
                old = R.fx_chain_v1(x)
                if R.fx_chain(x) != old or R.fx_chain(v2) != old or R.fx_lag(v2) != R.fx_lag(x):
                    bad.append('W1 字串不同 %r' % x); return
    for x in (None, {}, 'x', 5, {'on': 1}, {'eq': 'x'}, {'on': True, 'low': 'NaN'}, {'on': True, 'low': 99, 'dyn': -3}):
        ok(R.fx_chain(x) == R.fx_chain_v1(x), 'W1 怪值 %r' % (x,))
    ok(R.fx2_out({'on': True}) == (R.TALK_TRACK_LUFS, R.FX_LIMIT), 'W1 舊格式的每軌目標／上限')
    # v:2 明確數值：夾範圍、自動補償、工作音量、上限
    c = R.fx2_clean({'v': 2, 'chain': {'pre': {'on': True, 'lufs': -50}, 'comp': {'knee': 12, 'makeup': 'auto', 'th': -28, 'ratio': 2.8}, 'out': {'ceil': -2}, 'eq': [{'t': 'bell', 'f': 630, 'g': -9, 'q': 6}], 'zz': 1}})
    ok(c['chain']['pre']['lufs'] == -30 and c['chain']['comp']['knee'] == 8 and 'zz' not in c['chain'], 'W1 清理夾範圍 %r' % c['chain'])
    s2 = R.fx_chain(c, pre_g=6.5)
    ok(s2.startswith('volume=6.500dB,highpass=f=90') and 'knee=8' in s2 and s2.endswith('limit=0.794328:level=false:latency=1') and s2.index('equalizer=f=630') < s2.index('acompressor'), 'W1 v2 鏈 %s' % s2)
    ok(not R.fx_chain(c).startswith('volume'), 'W1 工作音量沒量到＝不加')
    print('W1 字串閘門：%d 組一字不差' % n)
    ff = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
    if not os.path.exists(ff): print('W1 聲音閘門：沒有 ffmpeg，略過'); return
    td = tempfile.mkdtemp(prefix='w1gate_')
    try:
        w = os.path.join(td, 'v.wav')   # 像人聲：粉紅噪＋基頻 140 Hz 諧波，音節包絡、中間 0.6 秒靜音、尾段大聲
        subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'anoisesrc=c=pink:r=48000:d=6:a=0.25:s=5', '-f', 'lavfi', '-i', 'sine=f=140:r=48000:d=6,aeval=sin(2*PI*140*t)+0.5*sin(2*PI*280*t)+0.3*sin(2*PI*560*t)',
                        '-filter_complex', "[0][1]amix=inputs=2:weights=0.6 0.4,volume='0.15+0.85*abs(sin(2*PI*2.7*t))*(1-between(t,2.5,3.1))*(1+1.5*gte(t,4.5))':eval=frame", '-ac', '1', w], check=True)
        def rd(chain):
            r = subprocess.run([ff, '-v', 'error', '-i', w] + (['-af', chain] if chain else []) + ['-f', 'f32le', '-'], capture_output=True, check=True)
            return array.array('f', r.stdout)
        D = dict(R.FX_DEF, on=True)
        cases = [('預設', {'on': True}), ('極端一', {'on': True, 'low': 0, 'bright': 4, 'dyn': 4, 'nr': 2}), ('極端二', {'on': True, 'low': 4, 'bright': 0, 'dyn': 0, 'nr': 0}),
                 ('全開', dict(D, eq=eqs[2], match=mts[2], deess=2, hum=60)), ('人聲優化關＋EQ／匹配', {'on': False, 'low': 4, 'eq': eqs[1], 'match': mts[1]}),
                 ('只有去齒音／嗡聲', {'deess': 1, 'hum': 50}), ('去噪關＋麥克風修正', dict(D, nr=0, match=mts[1])), ('沒有 audio_fx', None)]
        worst = -999.0; same = 0
        for name, x in cases:
            a, b = rd(R.fx_chain_v1(x)), rd(R.fx_chain(json.loads(json.dumps(R.fx_v1_to_v2(x)))))
            if a == b: same += 1; continue
            pk = max(abs(p - q) for p, q in zip(a, b)) if len(a) == len(b) else 1.0
            db = 20 * math.log10(pk) if pk > 0 else -999.0; worst = max(worst, db)
            ok(db < -90, 'W1 聲音閘門 %s：差值峰值 %.1f dBFS（要 < -90）' % (name, db))
        print('W1 聲音閘門：%d 組，逐位元相同 %d 組，其餘差值峰值最大 %s' % (len(cases), same, ('%.1f dBFS' % worst) if worst > -999 else '—'))
    finally: shutil.rmtree(td, ignore_errors=True)
try: _w1()
except Exception as e:
    import traceback; traceback.print_exc(); bad.append('W1 例外：%r' % e)

# W2（2026-12-08）：監視器（desktop/tlshared.js AUDFX.fx2Chain）＝輸出（reel_audio.fx2_chain）同一條新鏈。
# (a) 舊格式全格（同 W1 的 91,125 組）：JS chain／fxV1toV2 換算＝Python，且 JS 新鏈＝JS 舊鏈 chainV1。
# (b) v:2 明確數值：門檻／上限全格（%.6f）、補償全格（_num(…,2)）、auto 補償、knee／起始／釋放、音色 q≠0.5、修正 EQ、工作音量、髒值，鏈與清理結果都一致。
# (c) 每軌上限照 out.ceil：talkMon（訪談監視器）跟 talk_mon_graph 逐字相同。
def _w2():
    R = reel_audio
    if not (node and m_): print('W2：沒有 node，略過'); return
    eqs = [None, [{'t': 'bell', 'f': 1000, 'g': 3, 'q': 2}], [{'t': 'hp', 'f': 120, 'q': 0.71}, {'t': 'hs', 'f': 9000, 'g': -4.5, 'q': 0.71}]]
    mts = [None, {'k': 'mic', 'mic': 'sm58_sm7b', 'amt': 55}, {'k': 'ref', 'curve': [[63, -1.25], [1000, 0], [8000, 3.35]], 'amt': 120}]
    old = []
    for on in (True, False, None):
        for lo, br, dy, nr in itertools.product(range(5), range(5), range(5), range(3)):
            for e, mt, de, hm in itertools.product(eqs, mts, (None, 1, 2), (None, 50, 60)):
                x = {'low': lo, 'bright': br, 'dyn': dy, 'nr': nr}
                if on is not None: x['on'] = on
                if e: x['eq'] = e
                if mt: x['match'] = mt
                if de: x['deess'] = de
                if hm: x['hum'] = hm
                old.append(x)
    old += [None, {}, 'x', 5, [], {'on': 1}, {'eq': 'x'}, {'on': True, 'low': 'NaN'}, {'on': True, 'low': 99, 'dyn': -3}, {'on': True, 'dn': 2, 'deess': True, 'hum': 50.0}]
    D = lambda **k: {'v': 2, 'chain': k}
    v2 = [D(comp={'th': t / 10.0}) for t in range(-600, 1)] + [D(out={'ceil': t / 10.0}) for t in range(-60, 1)] + [D(comp={'makeup': t / 100.0}) for t in range(0, 3601)]
    v2 += [D(comp={'makeup': 'auto', 'th': th, 'ratio': ra}) for th in (-60, -45.5, -32, -28, -24, -12, -6, 0) for ra in (1, 1.6, 2.8, 4.5, 7.25, 20)]
    v2 += [D(comp={'knee': k, 'att': a, 'rel': r_, 'ratio': ra}) for k in (0, 1, 2.35, 8, 12) for a in (0.001, 0.01, 3.333, 10, 2500) for r_ in (0, 47.125, 150, 9999) for ra in (0.5, 1.005, 3, 25)]
    v2 += [D(tone={'low': {'f': f, 'g': g_, 'q': q}, 'mid': {'f': f * 3, 'g': -g_, 'q': q * 2}, 'high': {'f': f * 20, 'g': g_ / 2, 'q': q}}) for f in (19, 80, 200, 1000) for g_ in (-20, -6.25, 0, 0.04, 3.15, 18) for q in (0.05, 0.5, 0.71, 2.005)]
    v2 += [D(pre={'on': True, 'lufs': l}, hp={'on': h, 'f': hf}, nr={'fft': ff_, 'dn': dn}, deess=de, out={'on': oo, 'lufs': l})
           for l in (-50, -20, -14.25, 0) for h in (True, False, 0, None) for hf in (5, 90, 133.6, 900) for ff_ in (0, 1, 2, 3, True, '1') for dn in (0, 2) for de in (0, 1, 2, True) for oo in (True, False)]
    v2 += [D(eq=e8, tone={'more': e8}, match=mt) for e8 in (None, 'x', [], [{'t': 'bell', 'f': 300 + i * 100, 'g': i - 4, 'q': 1 + i / 10} for i in range(10)], eqs[2]) for mt in mts]
    v2 += [{'v': 2}, {'v': 2.0, 'hum': 60}, {'v': 2, 'hum': True, 'chain': 'x'}, {'v': '2'}, D(comp={'th': '-30', 'ratio': ' 4 ', 'knee': True, 'att': None, 'rel': 'abc', 'makeup': '6'}, out={'ceil': '-2.5', 'lufs': []}, pre={'on': 1, 'lufs': {}})]
    pg = [None, 6.5, -0.0, -0.004, 25, -50, 3.14159]
    prog = m_.group(0) + """
const C = JSON.parse(ARG); const out = {
  old: C.old.map(x => [AUDFX.chain(x), AUDFX.chainV1(x), AUDFX.chain(x, true), AUDFX.fx2Out(x)]),
  v1to2: C.old.filter((_, i) => i % 37 === 0 || i >= C.old.length - 10).map(x => AUDFX.fxV1toV2(x)),
  v2: C.v2.map(x => [AUDFX.fx2Clean(x), AUDFX.chain(x), AUDFX.fx2Out(x)]),
  pg: C.pg.map(p => AUDFX.chain({ v: 2, chain: { pre: { on: true } } }, false, p)),
  mon: AUDFX.talkMon(C.mon, 1.5, 1) }; process.stdout.write(JSON.stringify(out));"""
    T = [{'id': 3, 'env': 6, 'ch': None, 'fx': D(out={'ceil': -2.5}, comp={'makeup': 'auto'}), 'g': 4.2}, {'id': 4, 'env': None, 'ch': 1, 'fx': {'on': True}, 'g': -1.0},
         {'id': 5, 'env': None, 'ch': 0, 'fx': D(out={'on': False}, nr={'fft': 2}), 'g': 2.0}]
    r = runjs(prog, json.dumps({'old': old, 'v2': v2, 'pg': pg, 'mon': T}))
    ok(r.returncode == 0, 'W2 node 跑得動：' + (r.stderr or '')[-300:])
    if r.returncode: return
    J = json.loads(r.stdout); nb = len(bad)
    for x, (c, c1, cn, o) in zip(old, J['old']):
        py = R.fx_chain(x)
        if c != py or c1 != R.fx_chain_v1(x) or c != c1 or list(R.fx2_out(x)) != o:
            bad.append('W2 舊格式 JS／Python 不同 %r\n py=%s\n js=%s\n v1=%s' % (x, py, c, c1)); break
        if cn.replace('@q', '').split(',') != c.replace('@q', '').split(',') and re.sub(r'@q\d+', '', cn) != c:
            bad.append('W2 named 版本跟沒帶名字的不同 %r' % x); break
    sub = [x for i, x in enumerate(old) if i % 37 == 0 or i >= len(old) - 10]
    for x, j in zip(sub, J['v1to2']):
        if json.loads(json.dumps(R.fx_v1_to_v2(x))) != j: bad.append('W2 fxV1toV2 不同 %r\n py=%r\n js=%r' % (x, R.fx_v1_to_v2(x), j)); break
    for x, (cl, c, o) in zip(v2, J['v2']):
        pc = json.loads(json.dumps(R.fx2_clean(x)))
        if pc != cl or R.fx_chain(x) != c or list(R.fx2_out(x)) != o:
            bad.append('W2 v:2 JS／Python 不同 %r\n py=%s %r\n js=%s %r' % (x, R.fx_chain(x), pc, c, cl)); break
    pp = [R.fx_chain({'v': 2, 'chain': {'pre': {'on': True}}}, pre_g=p) for p in pg]
    ok(pp == J['pg'], 'W2 工作音量字串 py=%r js=%r' % (pp, J['pg']))
    gm = R.talk_mon_graph(T, 1.5, 1)
    ok(gm == J['mon'] and 'limit=0.749894' in gm, 'W2 talkMon 每軌上限照 out.ceil，JS＝Python\n py=%s\n js=%s' % (gm[:300], J['mon'][:300]))
    if len(bad) == nb: print('W2 對拍：舊格式 %d 組（JS 新鏈＝JS 舊鏈＝Python）、換算 %d 組、v:2 明確數值 %d 組、工作音量 %d 組，全部一字不差' % (len(old), len(sub), len(v2), len(pg)))
try: _w2()
except Exception as e:
    import traceback; traceback.print_exc(); bad.append('W2 例外：%r' % e)

# W3（2026-12-08）：EQ 擴充——傾斜 tilt（tiltshelf）、凹口 notch（g≤0）、增益下限 −30、Q 上限 30、低切斜率 6／12／18／24（只在 v:2 生效；舊格式照 W1／W2 閘門不變）。
# (a) JS＝Python：新參數全格（型態 × 頻率 × 增益 × Q × on，放修正 EQ 與音色加段）＋低切斜率全格＋髒值，清理結果與鏈字串（含 named）一字不差。
# (b) 清理夾範圍與字串規則。(c) 曲線對拍：JS eqDb／hpBands vs ffmpeg 衝擊響應（傾斜、高 Q 凹口、各斜率低切）≤0.2 dB。
def _w3():
    R = reel_audio
    D = lambda **k: {'v': 2, 'chain': k}
    # (b) 清理與字串（不用 node）
    nb0 = len(bad)
    e = R.fx2_clean(D(eq=[{'t': 'notch', 'f': 632, 'g': 5, 'q': 50}, {'t': 'notch', 'f': 1560, 'g': -45, 'q': 30}, {'t': 'bell', 'f': 300, 'g': -40, 'q': 0.01},
                          {'t': 'tilt', 'f': 1000, 'g': 3, 'q': 0.71}, {'t': 'bell', 'f': 300, 'g': 30, 'q': 12}]))['chain']['eq']
    ok(e == [{'t': 'notch', 'f': 632, 'g': 0.0, 'q': 30.0}, {'t': 'notch', 'f': 1560, 'g': -30.0, 'q': 30.0}, {'t': 'bell', 'f': 300, 'g': -30.0, 'q': 0.1},
             {'t': 'tilt', 'f': 1000, 'g': 3.0, 'q': 0.71}, {'t': 'bell', 'f': 300, 'g': 18.0, 'q': 12.0}], 'W3 清理夾範圍 %r' % e)
    ok(R.eq_chain(e) == 'equalizer=f=1560:t=q:w=30:g=-30,equalizer=f=300:t=q:w=0.1:g=-30,tiltshelf=f=1000:t=q:w=0.71:g=-3,equalizer=f=300:t=q:w=12:g=18', 'W3 修正 EQ 字串 ' + R.eq_chain(e))
    ok(R.eq_clean([{'t': 'tilt', 'f': 1000, 'g': 3}, {'t': 'bell', 'f': 500, 'g': -25, 'q': 25}]) == [{'t': 'bell', 'f': 500, 'g': -18.0, 'q': 10.0}], 'W3 舊格式 EQ 不認傾斜、範圍不變')
    hs_ = {sl: R.fx_chain(D(hp={'f': 80, 'slope': sl}, nr={'fft': 0}, comp={'on': False}, out={'on': False})) for sl in (6, 12, 18, 24, 5, '12', True, 12.0, None)}
    ok(hs_[6].startswith('highpass=f=80:poles=1,lowshelf') and hs_[12].startswith('highpass=f=80:poles=2,lowshelf')
       and hs_[18].startswith('highpass=f=80:poles=1,highpass=f=80:poles=2:t=q:w=1,lowshelf') and hs_[24].startswith('highpass=f=80:poles=2:t=q:w=0.54,highpass=f=80:poles=2:t=q:w=1.31,lowshelf')
       and all(hs_[k] == hs_[12] for k in (5, '12', True, 12.0, None)), 'W3 低切斜率字串 %r' % hs_)
    ok(R.fx2_clean(D(hp={'slope': 24}))['chain']['hp'] == {'on': True, 'f': 90, 'slope': 24} and R.fx2_clean(D())['chain']['hp']['slope'] == 12
       and R.fx_v1_to_v2({'on': True, 'low': 4})['chain']['hp']['slope'] == 12, 'W3 低切預設 12、舊格式換算 12')
    if len(bad) == nb0: print('W3 清理／字串規則：全過')
    if not (node and m_): print('W3：沒有 node，略過對拍'); return
    # (a) JS＝Python 全格
    bands = [dict(t=t, f=f, g=g_, q=q, **({} if on is None else {'on': on}))
             for t in ('bell', 'ls', 'hs', 'hp', 'lp', 'tilt', 'notch') for f in (19, 632, 20001) for g_ in (-40, -30, -24.35, -0.04, 0, 6, 25) for q in (0.05, 0.71, 10.5, 30, 45) for on in (None, False)]
    cases = [D(eq=[b], tone={'more': [b]}, nr={'fft': 0}) for b in bands]
    cases += [D(hp={'on': on, 'f': hf, 'slope': sl}) for sl in (6, 12, 18, 24, 5, 0, '12', '6', True, 12.0, 24.0, None, [], -6) for hf in (19, 90, 133.6, 401) for on in (True, False)]
    mix = [{'t': 'tilt', 'f': 2000, 'g': 2.5, 'q': 0.5}, {'t': 'notch', 'f': 632, 'g': -24, 'q': 28}, {'t': 'notch', 'f': 1560, 'g': -30, 'q': 30}, {'t': 'hp', 'f': 70, 'q': 0.71},
           {'t': 'tilt', 'f': 300, 'g': -6, 'q': 1.2, 'on': False}, {'t': 'bell', 'f': 4000, 'g': -29.95, 'q': 29.995}, {'t': 'zz', 'f': 1}, {'t': 'notch', 'f': 'x'}, {'t': 'ls', 'f': 150, 'g': -4, 'q': 0.71}, {'t': 'hs', 'f': 9000, 'g': 3, 'q': 0.71}]
    cases += [D(eq=mix, tone={'more': mix}, hp={'slope': sl}) for sl in (6, 12, 18, 24)]
    FR3 = [20 * (1000 ** (i / 239.0)) for i in range(240)]
    RB = [{'t': 'tilt', 'f': 1000, 'g': 6, 'q': 0.71}, {'t': 'tilt', 'f': 300, 'g': -4.5, 'q': 0.5}, {'t': 'tilt', 'f': 4000, 'g': 18, 'q': 2}, {'t': 'tilt', 'f': 800, 'g': -30, 'q': 0.1},
          {'t': 'notch', 'f': 632, 'g': -30, 'q': 30}, {'t': 'notch', 'f': 1560, 'g': -24, 'q': 20}, {'t': 'bell', 'f': 3000, 'g': -30, 'q': 12}, {'t': 'hp', 'f': 120, 'q': 30}]
    HP = [{'on': True, 'f': f, 'slope': sl} for sl in (6, 12, 18, 24) for f in (40, 90, 300)]
    prog = m_.group(0) + """
const C = JSON.parse(ARG); const out = {
  c: C.cases.map(x => [AUDFX.fx2Clean(x), AUDFX.chain(x), AUDFX.chain(x, true)]),
  rb: C.rb.map(b => C.fr.map(f => AUDFX.eqDb([AUDFX.eqBand(b, true)], f, 48000))),
  hp: C.hp.map(h => C.fr.map(f => AUDFX.eqDb(AUDFX.hpBands(h), f, 48000))),
  sum: C.fr.map(f => AUDFX.eqDb(C.rb.slice(0, 6).map(b => AUDFX.eqBand(b, true)).concat(AUDFX.hpBands(C.hp[10])), f, 48000)) }; process.stdout.write(JSON.stringify(out));"""
    r = runjs(prog, json.dumps({'cases': cases, 'rb': RB, 'hp': HP, 'fr': FR3}))
    ok(r.returncode == 0, 'W3 node 跑得動：' + (r.stderr or '')[-300:])
    if r.returncode: return
    J = json.loads(r.stdout); nb = len(bad)
    for x, (cl, c, cn) in zip(cases, J['c']):
        pc = json.loads(json.dumps(R.fx2_clean(x)))
        if pc != cl or R.fx_chain(x) != c:
            bad.append('W3 v:2 JS／Python 不同 %r\n py=%s %r\n js=%s %r' % (x, R.fx_chain(x), pc, c, cl)); break
        if re.sub(r'@q\d+', '', cn) != c: bad.append('W3 named 去掉 @qN 後不同 %r' % x); break
    if len(bad) == nb: print('W3 對拍：v:2 新參數 %d 組（%d 段 × 修正／音色加段、低切斜率、混合 8 段＋髒值）清理與鏈字串 JS＝Python 一字不差' % (len(cases), len(bands)))
    # (c) 曲線對拍
    try:
        import numpy as np
    except Exception:
        print('W3 曲線對拍：沒有 numpy，略過'); return
    if not ff or not os.path.exists(ff): print('W3 曲線對拍：沒有 ffmpeg，略過'); return
    with tempfile.TemporaryDirectory() as td:
        imp = os.path.join(td, 'imp.f32'); N = 1 << 18
        x0 = np.zeros(N, np.float32); x0[0] = 1.0; x0.tofile(imp)
        def ffresp(chain):
            out = os.path.join(td, 'o.f32')
            rr = subprocess.run([ff, '-v', 'error', '-y', '-f', 'f32le', '-ar', '48000', '-ac', '1', '-i', imp, '-af', 'aformat=sample_fmts=dbl,' + chain, '-f', 'f32le', '-c:a', 'pcm_f32le', out], capture_output=True, text=True)
            if rr.returncode: return None
            y = np.fromfile(out, np.float32).astype(np.float64)[:N]; H = np.fft.rfft(y, N); fr = np.fft.rfftfreq(N, 1 / 48000.0)
            return np.interp(FR3, fr, 20 * np.log10(np.maximum(np.abs(H), 1e-12)))
        hpc = lambda h: R.fx_chain(D(hp=h, nr={'fft': 0}, comp={'on': False}, tone={'low': {'g': 0}, 'high': {'g': 0}}, out={'on': False}))
        worst = {}
        for name, chain, jr in ([('型態 %s' % b['t'], R.eq_chain([R.eq_band(b, True)]), j) for b, j in zip(RB, J['rb'])] + [('低切 %d dB' % h['slope'], hpc(h), j) for h, j in zip(HP, J['hp'])]
                                + [('總和', R.eq_chain([R.eq_band(b, True) for b in RB[:6]]) + ',' + hpc(HP[10]), J['sum'])]):
            fr_ = ffresp(chain)
            ok(fr_ is not None, 'W3 ffmpeg 跑 %s：%s' % (name, chain))
            if fr_ is None: continue
            d = float(np.max(np.abs(fr_ - np.array(jr)))); k = name.split(' ')[0]; worst[k] = max(worst.get(k, 0.0), d)
            ok(d <= 0.2, 'W3 JS 曲線 vs ffmpeg 誤差 %.3f dB > 0.2：%s %s' % (d, name, chain))
        print('W3 曲線對拍最大誤差：' + '、'.join('%s %.4f dB' % kv for kv in worst.items()))
try: _w3()
except Exception as e:
    import traceback; traceback.print_exc(); bad.append('W3 例外：%r' % e)

# W4（2026-12-08）：總線 v:2——壓縮明確數值、上限（真峰值）、選配降噪（afftdn，預設關）；audio.bus 沒有 v:2＝舊專案。
# (a) 清理夾範圍與字串規則。(b) 舊格式閘門：拿 git HEAD~ 之前的 reel_audio（W3 版）當參考，舊總線全格 bus_clean／talk_bus_f／talk_graph／監視器圖／簽章一字不差，
#     ffmpeg 舊 vs 新相減逐位元相同。(c) JS＝Python：bus2Clean／busF／talkMon／talkMonDual 全格與髒值。(d) ffmpeg 吃得下、上限守得住。
def _w4():
    import array, importlib.util, math
    R = reel_audio
    D = lambda **c: {'v': 2, 'chain': c}
    # (a)
    c = R.bus2_clean(D(hp={'f': 9999, 'slope': 7}, nr={'fft': 3}, comp={'th': -80, 'ratio': 50, 'knee': 12, 'att': 0, 'rel': 1e9, 'makeup': 99}, out={'ceil': 3}, zz=1))['chain']
    ok(c == {'hp': {'on': True, 'f': 400, 'slope': 12}, 'nr': {'fft': 0}, 'comp': {'on': True, 'th': -60.0, 'ratio': 20.0, 'knee': 8.0, 'att': 0.01, 'rel': 9000.0, 'makeup': 36.0}, 'out': {'ceil': 0.0}}, 'W4 清理夾範圍 %r' % c)
    ok(R.bus2_clean({'comp': 2}) is None and R.bus_fx({'comp': 2}) == 2 and R.bus_fx({}) == 1 and R.bus_fx(None) == 1, 'W4 沒有 v:2＝舊壓縮格')
    d0 = R.talk_bus_f(R.bus_fx(D()), -2.5)
    ok(d0 == ['highpass=f=90:poles=2', 'acompressor=threshold=0.124451:ratio=2:attack=20:release=250:knee=6:makeup=1', 'volume=-2.500dB', 'aresample=192000', 'alimiter=limit=0.851138:level=false:latency=1', 'aresample=48000'], 'W4 預設字串 %r' % d0)
    ok('afftdn' not in ','.join(d0), 'W4 降噪預設關')
    d2 = ','.join(R.talk_bus_f(R.bus_fx(D(nr={'fft': 2}, hp={'on': False}, comp={'on': False}, out={'ceil': -2})), 0, True))
    ok(d2 == 'afftdn=nr=18:nf=-45:tn=1,atrim=start=0.025,asetpts=PTS-STARTPTS,highshelf=f=12000:g=2.5,volume=0.000dB', 'W4 降噪／fast %r' % d2)
    ok(R._mon_bus(R.bus_fx(D(nr={'fft': 1})), 0)[1] == 0.025 and R._mon_bus(1, 0) == (','.join(R.talk_bus_f(1, 0.0)), 0), 'W4 監視器拿掉降噪延遲')
    ok(R.bus_v1_to_v2(0)['chain']['comp']['on'] is False and R.bus_v1_to_v2(2)['chain']['comp']['th'] == -22.0 and R.bus_v1_to_v2('x')['chain']['comp']['ratio'] == 2.0, 'W4 舊格換算')
    # (b) 舊格式閘門：參考＝W3 那一版（commit d2827534）的 reel_audio
    td = tempfile.mkdtemp(prefix='w4gate_')
    try:
        src = subprocess.run(['git', '-C', ROOT, 'show', 'd2827534:core/reel_audio.py'], capture_output=True, text=True, encoding='utf-8')
        if src.returncode:
            # 公開版（沒有 git 歷史）拿不到 W3 舊版當參考：略過這段閘門，不算失敗
            print('  略過 W4 舊格式閘門：沒有 git 歷史（commit d2827534）')
            return
        fp = os.path.join(td, 'reel_audio_w3.py'); open(fp, 'w', encoding='utf-8').write(src.stdout)
        sp_ = importlib.util.spec_from_file_location('reel_audio_w3', fp); O = importlib.util.module_from_spec(sp_); sp_.loader.exec_module(O)
        buses = [None, {}, 'x'] + [dict(b, **({} if cp is None else {'comp': cp})) for cp in (None, 0, 1, 2, '2', 2.6, -1, 3, True, 'x', None)
                                    for b in ({}, {'on': True}, {'on': True, 'mon': True, 'gate': False}, {'loud': True, 'gate': True, 'ref': '/a/b.wav'}, {'fx': {'on': True, 'nr': 2}}, {'v': 1, 'chain': {'nr': {'fft': 2}}})]
        trk = [{'id': 1, 'env': 5, 'ch': 0, 'fx': {'on': True, 'nr': 2}, 'g': 1.5}, {'id': 2, 'env': None, 'ch': None, 'fx': None, 'g': -2, 'mute': True}]
        at = [{'id': 1, 'ch': 0, 'v': 1}, {'id': 2, 'ch': None, 'v': 0}, {'id': 3, 'ch': 1, 'v': 1}]
        w = os.path.join(td, 'v.wav')
        ff = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'; has_ff = os.path.exists(ff)
        if has_ff:
            subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'anoisesrc=c=pink:r=48000:d=4:a=0.3:s=7', '-f', 'lavfi', '-i', 'sine=f=180:r=48000:d=4',
                            '-filter_complex', "[0][1]amerge=inputs=2,volume='0.2+0.8*abs(sin(2*PI*1.9*t))':eval=frame", w], check=True)
        else: open(w, 'wb').write(b'0')
        rows = [('A', {'file': w, 'channel': 0, 'stream': None}, {'on': True, 'nr': 1}, None), ('B', {'file': w, 'channel': 1, 'stream': None, 'cal': {'trim': 1.5}}, None, None)]
        n = 0
        for b in buses:
            nb = O.bus_clean(b); ok(R.bus_clean(b) == nb, 'W4 舊格式 bus_clean %r' % (b,))
            cn, co = R.bus_fx(b), (nb or {}).get('comp', 1)
            ok(cn == co, 'W4 舊格式 bus_fx %r：%r vs %r' % (b, cn, co))
            for g_ in (0, -0.0, 3.25, -7.1, None):
                for fast in (False, True):
                    n += 1
                    if g_ is not None and R.talk_bus_f(cn, g_, fast) != O.talk_bus_f(co, g_, fast): bad.append('W4 舊格式 talk_bus_f %r %r' % (b, g_)); break
                    if R.talk_graph(rows, None, [1.0, -2.0], g_, cn, total=4.0, fast=fast) != O.talk_graph(rows, None, [1.0, -2.0], g_, co, total=4.0, fast=fast): bad.append('W4 舊格式 talk_graph %r %r' % (b, g_)); break
                ok(R.talk_mon_graph(trk, g_, cn) == O.talk_mon_graph(trk, g_, co) and R.talk_mon_dual(at, trk, g_, cn) == O.talk_mon_dual(at, trk, g_, co), 'W4 舊格式監視器圖 %r %r' % (b, g_))
            gt = {'on': True}
            ok(R.talk_sig({}, rows, gt, cn) == O.talk_sig({}, rows, gt, co), 'W4 舊格式簽章 %r' % (b,))
        print('W4 舊格式字串閘門：總線 %d 種 × 增益／fast %d 組（talk_bus_f／talk_graph／監視器兩種圖／簽章）一字不差' % (len(buses), n))
        # (c) JS＝Python
        if node and m_:
            V2 = [D()] + [D(comp={'th': th, 'ratio': ra, 'knee': kn, 'att': a_, 'rel': rl, 'makeup': mk, **({} if on is None else {'on': on})})
                          for th in (-61, -40.04, -18.1, -0.05, 0, 'x') for ra in (0.5, 1.7, 2.345, 25) for kn in (1, 6, 12) for a_, rl in ((0.004, 50), (20, 250), (2500, 1e4)) for mk in ('auto', 0, 4.567, 40, None) for on in (None, False)]
            V2 += [D(hp={'on': on, 'f': f, 'slope': sl}, nr={'fft': nr}, out={'ceil': ce}) for on in (True, False) for f in (19, 90, 133.6, 401) for sl in (6, 12, 18, 24, 5, '12', True)
                   for nr in (0, 1, 2, 3, '1', True, None, 1.0) for ce in (-7, -1, -1.04, -1.1, 0.5, '-2', None)]
            V2 += [{'v': 2}, {'v': 2, 'chain': 'x'}, D(hp=[], nr='x', comp=None, out=[1]), {'v': '2'}, {'v': 2.0, 'chain': {}}]
            LEG = buses + [{'comp': c_} for c_ in (0, 1, 2)]
            prog = m_.group(0) + """
const C = JSON.parse(ARG), A = AUDFX; process.stdout.write(JSON.stringify({
  v2: C.v2.map(x => { const f = A.busFx(x); return [A.bus2Clean(x), A.busF(f, -3.25), A.busF(f, 0)]; }),
  mon: C.v2.slice(0, 40).concat(C.leg).map(x => [A.talkMon(C.trk, 1.75, A.busFx(x)), A.talkMonDual(C.at, C.trk, -0.0, A.busFx(x))]),
  leg: C.leg.map(x => A.busFx(x)), cv: [0, 1, 2, '2', 'x', null, true, 2.5, 7].map(c => A.busV1toV2(c)) }));"""
            r = runjs(prog, json.dumps({'v2': V2, 'leg': [R.bus_clean(b) for b in LEG], 'trk': trk, 'at': at}))
            ok(r.returncode == 0, 'W4 node 跑得動：' + (r.stderr or '')[-300:])
            if r.returncode == 0:
                J = json.loads(r.stdout); nb0 = len(bad)
                for x, (cl, f1, f0) in zip(V2, J['v2']):
                    fx = R.bus_fx(x); pcl = json.loads(json.dumps(R.bus2_clean(x)))
                    if pcl != cl or R.talk_bus_f(fx, -3.25) != f1 or R.talk_bus_f(fx, 0) != f0:
                        bad.append('W4 v:2 JS／Python 不同 %r\n py=%r %r\n js=%r %r' % (x, pcl, R.talk_bus_f(fx, -3.25), cl, f1)); break
                for x, (m1, m2) in zip(V2[:40] + [R.bus_clean(b) for b in LEG], J['mon']):
                    fx = R.bus_fx(x)
                    if R.talk_mon_graph(trk, 1.75, fx) != m1 or R.talk_mon_dual(at, trk, -0.0, fx) != m2: bad.append('W4 監視器圖 JS／Python 不同 %r' % (x,)); break
                ok(J['leg'] == [R.bus_fx(R.bus_clean(b)) for b in LEG], 'W4 舊格式 busFx JS＝Python')
                ok(J['cv'] == [json.loads(json.dumps(R.bus_v1_to_v2(c_))) for c_ in (0, 1, 2, '2', 'x', None, True, 2.5, 7)], 'W4 舊格換算 JS＝Python %r' % J['cv'])
                if len(bad) == nb0: print('W4 對拍：v:2 %d 組（壓縮數值、低切、降噪、上限、髒值）清理與總線字串、監視器圖 %d 組 JS＝Python 一字不差' % (len(V2), len(J['mon'])))
        else: print('W4：沒有 node，略過對拍')
        if not has_ff: print('W4 聲音：沒有 ffmpeg，略過'); return
        # (b) 聲音：舊 vs 新 逐位元
        def rd(fc_ins):
            ins, fc, _ = fc_ins
            # 逐位元比對要固定切塊：A 軌去噪切掉 25 ms、比 B 早結束，兩個輸入各自一條讀檔執行緒，EOF 先後不定 → amix 最後一段有時 1200 樣本一塊、有時 961＋239，
            # 後面濾鏡的浮點誤差跟著切法變（最後 5 ms、約 −118 dBFS；W4 commit 43e319ab 就會 5 次 3 次失敗）。amix 本身的樣本是固定的，
            # 這裡在舊／新兩張圖的 amix 後面都插同一個 asetnsamples 固定切塊（只在測試裡，輸出鏈不變），門檻照樣逐位元。
            assert fc.count('[s];[s]') == 1, fc
            fc = fc.replace('[s];[s]', '[s];[s]asetnsamples=n=1024:p=0,')
            r = subprocess.run([ff, '-v', 'error'] + ins + ['-filter_complex', fc, '-map', '[aout]', '-f', 'f32le', '-'], capture_output=True)
            ok(r.returncode == 0, 'W4 ffmpeg：' + (r.stderr or b'')[-200:].decode('utf-8', 'replace')); return r.stdout
        same = 0
        for cp_ in (0, 1, 2):
            a = rd(O.talk_graph(rows, None, [1.0, -2.0], -1.5, cp_, total=4.0)); b_ = rd(R.talk_graph(rows, None, [1.0, -2.0], -1.5, R.bus_fx({'comp': cp_}), total=4.0))
            same += a == b_ and len(a) > 0
        ok(same == 3, 'W4 聲音閘門：舊格式 %d/3 逐位元相同' % same)
        # 參考：舊格換成 v:2 數值（門檻取到 0.1 dB）跟舊格差多少（不要求，只印）
        a = array.array('f', rd(O.talk_graph(rows, None, [1.0, -2.0], -1.5, 1, total=4.0))); b_ = array.array('f', rd(R.talk_graph(rows, None, [1.0, -2.0], -1.5, R.bus_v1_to_v2(1), total=4.0)))
        pk = max(abs(p - q) for p, q in zip(a, b_)) if len(a) == len(b_) else 1.0
        print('W4 聲音閘門：舊格式 %d/3 逐位元相同（參考：輕壓縮換成 v:2 數值差值峰值 %.1f dBFS）' % (same, 20 * math.log10(pk) if pk > 0 else -999))
        # (d) 上限守得住：增益推大 +14 dB、降噪強 → 真峰值 ≤ 上限 +0.2（4× 超取樣限幅轉回 48 kHz 會略高；實測 −2.0 → −1.9、−1.0 → −1.1）
        for ce in (-2.0, -1.0):
            ins, fc, _ = R.talk_graph(rows, None, [6.0, 6.0], 8.0, R.bus_fx(D(nr={'fft': 2}, comp={'th': -30, 'ratio': 4, 'makeup': 'auto'}, out={'ceil': ce})), total=4.0)
            r = subprocess.run([ff, '-hide_banner', '-nostats'] + ins + ['-filter_complex', fc + ';[aout]ebur128=peak=true[mo]', '-map', '[mo]', '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace')
            m = re.search(r'True peak:\s+Peak:\s+(-?[\d.]+) dBFS', (r.stderr or '').split('Summary:')[-1])
            ok(r.returncode == 0 and m and float(m.group(1)) <= ce + 0.2, 'W4 上限 %s：真峰值 %s' % (ce, m and m.group(1)))
            if m: print('W4 上限 %.1f dBTP：實測真峰值 %s dBFS' % (ce, m.group(1)))
    finally: shutil.rmtree(td, ignore_errors=True)
try: _w4()
except Exception as e:
    import traceback; traceback.print_exc(); bad.append('W4 例外：%r' % e)


# 新每軌預設 ⑥（2026-12-09 作者聽 A/B 選）：第一次開人聲優化寫 FX_FIRST＝{deess:2, base:6}（＝AUDFX.FIRST）。
# (a) 新軌預設的鏈＝⑥ 的鏈（A/B 做法：{"on":true} 換 v:2、high 0、low −3、去齒音中、去掉 12 kHz 補償＝nr.hf 0），JS＝Python。
# (b) 舊格式（沒有 base）仍走原輸出＝舊鏈 fx_chain_v1；base:6 × 375 旋鈕格 JS＝Python；v:2 nr.hf 清理與字串 JS＝Python。
def _nd():
    R = reel_audio
    first = dict(R.FX_FIRST, on=True)
    v = R.fx_v1_to_v2({'on': True}); c = v['chain']
    c['tone']['high']['g'] = 0.0; c['tone']['low']['g'] = -3.0; c['deess'] = 2; c['nr']['hf'] = 0.0
    six = R.fx_chain(v)
    ok('highshelf' not in six and 'lowshelf=f=200:g=-3' in six and 'deesser=i=0.5:f=0.6' in six, '⑥ 鏈內容 %s' % six)
    ok(R.fx_chain(first) == six, '新軌預設＝⑥ py=%s' % R.fx_chain(first))
    ok(R.fx_store(first) == {'on': True, 'deess': 2, 'base': 6}, '存檔留 base %r' % R.fx_store(first))
    old = [{'on': True}, {'on': True, 'deess': 1}, {'on': True, 'nr': 2}, {'on': True, 'base': 5}, {'on': True, 'base': True}]
    for x in old: ok(R.fx_chain(x) == R.fx_chain_v1(x), '舊格式仍走原輸出 %r' % x)
    ok(R.fx2_of({'v': 2, 'chain': {'nr': {'fft': 2}}})['chain']['nr']['hf'] == 2.5 and R.fx2_of({'v': 2, 'chain': {}})['chain']['nr']['hf'] == 1.0, 'v:2 沒給 nr.hf＝照降噪檔位')
    combos = [dict(zip(('low', 'bright', 'dyn', 'nr'), k), on=True, base=6, deess=2) for k in itertools.product(range(5), range(5), range(5), range(3))]
    HF = [{'v': 2, 'chain': {'nr': {'fft': f, 'hf': h}}} for f in (0, 1, 2) for h in (None, 0, 0.04, 0.05, 1, 2.5, 3.33, 7, -1, '2', 'x', True)]
    HF = [{'v': 2, 'chain': {'nr': {k: w for k, w in x['chain']['nr'].items() if w is not None}}} for x in HF]
    if not node: print('新預設：沒有 node，略過對拍'); return
    js = open(os.path.join(ROOT, 'desktop', 'tlshared.js'), encoding='utf-8').read()
    m_ = re.search(r'const AUDFX = \(\(\) => \{.*?\n  \}\)\(\);\n', js, re.S)
    prog = m_.group(0) + """
const C = JSON.parse(ARG), A = AUDFX; process.stdout.write(JSON.stringify({ first: A.FIRST, six: A.chain(Object.assign({}, A.FIRST, { on: true })), store: A.store(Object.assign({}, A.FIRST, { on: true })),
  old: C.old.map(x => A.chain(x)), co: C.co.map(x => A.chain(x)), cv: C.co.slice(0, 40).map(x => A.fxV1toV2(x)), hf: C.hf.map(x => [A.fx2Clean(x), A.chain(x)]),
  kb: A.knobBands(Object.assign({}, A.FIRST, { on: true })) }));"""
    r = runjs(prog, json.dumps({'old': old, 'co': combos, 'hf': HF}))
    ok(r.returncode == 0, '新預設 node 跑得動：' + (r.stderr or '')[-300:])
    if r.returncode: return
    J = json.loads(r.stdout)
    ok(J['first'] == R.FX_FIRST, 'FIRST JS＝Python %r' % J['first'])
    ok(J['six'] == six and J['store'] == R.fx_store(first), '新軌預設 JS＝⑥ js=%s' % J['six'])
    ok(J['old'] == [R.fx_chain(x) for x in old], '舊格式 JS＝Python')
    bad0 = len(bad)
    for x, jc in zip(combos, J['co']):
        if R.fx_chain(x) != jc: bad.append('base:6 JS／Python 不同 %r\n py=%s\n js=%s' % (x, R.fx_chain(x), jc)); break
    ok(J['cv'] == [json.loads(json.dumps(R.fx_v1_to_v2(x))) for x in combos[:40]], 'base:6 換算 JS＝Python')
    for x, (cl, ch) in zip(HF, J['hf']):
        if json.loads(json.dumps(R.fx2_clean(x))) != cl or R.fx_chain(x) != ch: bad.append('nr.hf JS／Python 不同 %r py=%r js=%r' % (x, R.fx2_clean(x)['chain']['nr'], cl['chain']['nr'])); break
    ok(not any(b['t'] == 'hs' for b in J['kb']) and any(b['t'] == 'ls' and b['g'] == -3 for b in J['kb']), '旋鈕曲線＝⑥（沒有高擱架、低擱架 −3）%r' % J['kb'])
    if len(bad) == bad0: print('新預設 ⑥：新軌鏈＝⑥（JS＝Python）、舊格式 %d 組走原輸出、base:6 %d 格、nr.hf %d 組 JS＝Python' % (len(old), len(combos), len(HF)))
try: _nd()
except Exception as e:
    import traceback; traceback.print_exc(); bad.append('新預設 例外：%r' % e)

if bad:
    print('FAIL（%d）' % len(bad)); [print(' -', b) for b in bad[:12]]; sys.exit(1)
print('test_audio_fx.py：全部通過')
