# S1（2026-12-05，audiofx）：聲音校正第一期。研究_聲音校正範圍_2026-12-04.md §2、§5。
# ① 沒開新功能：濾鏡鏈、監視器圖、輸出圖跟 S0 版（git f0051c0d 的 core/reel_audio.py）逐字相同
# ② JS（AUDFX.chain／talkMon／talkMonDual）與 Python 對拍：去齒音、嗡聲、±6 dB、反相、延遲
# ③ 人為把一軌反相＋晚 5 ms：體檢抓到 → 全部套用 → 輸出跟沒動過的版本相減 ≤ -60 dB → 復原回原設定
# ④ 監視器（真 mpv）聽多軌＝同設定的單獨多軌圖＝校正後的輸出公式
# ⑤ 嗡聲、齒音偵測與濾除；每人 ±6 dB；主混音補到 -14 LUFS
# 跑法：python3 -X utf8 tests/test_audiocal.py（要 numpy、ffmpeg；JS 對拍要 node、④要 mpv）。AUDCAL_KEEP=1 保留暫存。
import json, os, re, shutil, subprocess, sys, tempfile, types
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import pubtree  # noqa: E402
import reel_audio as R, common  # noqa: E402

bad = []
def ok(c, msg):
    if not c: bad.append(msg)

node, ff = shutil.which('node'), shutil.which('ffmpeg'); mpv = shutil.which('mpv') or common.load_tools().get('mpv')
BASE = 'f0051c0d'
FXS = [None, {'on': True}, {'on': True, 'nr': 2}, {'on': True, 'eq': [{'t': 'bell', 'f': 500, 'g': 3, 'q': 1}]}, {'on': False, 'match': {'k': 'mic', 'mic': 'sm58_sm7b'}},
       {'on': True, 'low': 0, 'bright': 4, 'dyn': 4, 'nr': 0}]
T0 = [{'id': 3, 'env': 6, 'ch': None, 'fx': {'on': True, 'nr': 2}, 'g': 10.2}, {'id': 4, 'env': None, 'ch': 1, 'fx': None, 'g': -0.004, 'mute': True},
      {'id': 5, 'env': 7, 'ch': 0, 'fx': FXS[3], 'g': 16.3}]
AT = [{'id': 1, 'ch': None, 'v': 1}, {'id': 3, 'ch': None, 'v': 0}, {'id': 4, 'ch': 1, 'v': 1}, {'id': 5, 'ch': 0, 'v': 0}]
ROWS = [('A', {'file': 'a.wav', 'channel': None, 'stream': None}, FXS[2], 0), ('B', {'file': 'b.wav', 'channel': 1, 'stream': None}, FXS[3], 1)]

# ① 舊版逐字
r = subprocess.run(['git', '-C', ROOT, 'show', BASE + ':core/reel_audio.py'], capture_output=True)
if r.returncode == 0:
    O = types.ModuleType('reel_audio_base'); O.__file__ = os.path.join(ROOT, 'core', 'reel_audio.py'); exec(compile(r.stdout.decode('utf-8'), 'base', 'exec'), O.__dict__)
    ok(all(R.fx_chain(x) == O.fx_chain(x) and R.fx_store(x) == O.fx_store(x) for x in FXS), '沒開新功能：fx_chain／fx_store 跟舊版相同')
    ok(R.talk_mon_graph(T0, 2.8, 1) == O.talk_mon_graph(T0, 2.8, 1) and R.talk_mon_dual(AT, T0, 2.8, 1) == O.talk_mon_dual(AT, T0, 2.8, 1), '沒開新功能：監視器圖逐字相同')
    ok(R.talk_graph(ROWS, ['e0', None], [3.0, -2.5], 1.2, 1, total=10.0) == O.talk_graph(ROWS, ['e0', None], [3.0, -2.5], 1.2, 1, total=10.0), '沒開新功能：輸出圖逐字相同')
    g_ = {'rows': ROWS}; ok(R.talk_sig({}, ROWS, {'on': True}, 1) == O.talk_sig({}, [(n, a, fx, i) for n, a, fx, i in ROWS], {'on': True}, 1) if all(os.path.exists(a['file']) for _, a, _, _ in ROWS) else True, '簽章相同')
    ok(R.bus_clean({'on': True, 'comp': 2}) == O.bus_clean({'on': True, 'comp': 2}), 'bus_clean 舊欄位相同')
elif not pubtree.PUBLIC:      # 公開樹只有 1 個 commit、沒有基準版：略過這一組；私有樹讀不到＝紅
    bad.append('讀不到基準版 %s' % BASE)
ok(R.cal_clean({}) is None and R.cal_clean({'trim': 0, 'inv': False, 'delay': 0}) is None and R.cal_clean({'trim': 9, 'delay': -99999, 'inv': True}) == {'trim': 6.0, 'inv': True, 'delay': -24000}, 'cal_clean 夾值、沒值不存')
ok(R.fx_store({'on': False, 'deess': 1}) == {'on': False, 'deess': 1} and R.fx_chain({'on': False, 'deess': 1}) == R.DEESS[1] and R.fx_chain({'on': False, 'hum': 60}).startswith('bandreject=f=60:t=h:w=2,bandreject=f=120'), '去齒音／嗡聲：人聲優化關著也作用')
c_ = R.fx_chain({'on': True, 'deess': 2, 'hum': 50}).split(',')
ok(c_[1].startswith('bandreject=f=50') and c_[-2:] == ['deesser=i=0.5', 'f=0.6'] if False else (c_[1].startswith('bandreject=f=50') and c_[-2].startswith('deesser=i=0.5') and c_[-1].startswith('alimiter')), '鏈順序：嗡聲緊接高通、去齒音在限幅前 %r' % c_)

# ② JS 對拍
T1 = [dict(T0[0], trim=3.0, delay=-240, inv=True), dict(T0[1], trim=-6, delay=96), dict(T0[2], fx={'on': False, 'deess': 1, 'hum': 60})]
FX2 = FXS + [{'on': True, 'deess': 1}, {'on': True, 'deess': 2, 'hum': 50, 'nr': 2}, {'on': False, 'hum': 60}, {'on': False, 'deess': 2}, {'on': True, 'deess': 7, 'hum': 55}, {'on': True, 'deess': True}]
src = open(os.path.join(ROOT, 'desktop', 'tlshared.js'), encoding='utf-8').read()
m_ = re.search(r'const AUDFX = \(\(\) => \{.*?\n  \}\)\(\);\n', src, re.S)
if node and m_:
    prog = m_.group(0) + '\nconst C = JSON.parse(require("fs").readFileSync(0, "utf8")); process.stdout.write(JSON.stringify({ c: C.fx.map(x => AUDFX.chain(x)), s: C.fx.map(x => AUDFX.store(x)), m: C.t.map(t => AUDFX.talkMon(t, 2.8, 1)), d: C.t.map(t => AUDFX.talkMonDual(C.at, t, 2.8, 1)) }));'
    with tempfile.TemporaryDirectory() as td_:
        fp = os.path.join(td_, 'p.js'); open(fp, 'w', encoding='utf-8').write(prog)
        r = subprocess.run([node, fp], input=json.dumps({'fx': FX2, 't': [T1, T1[:1], [T1[1]]], 'at': AT}), capture_output=True, text=True, encoding='utf-8')
    J = json.loads(r.stdout) if r.returncode == 0 else {}
    TS = [T1, T1[:1], [T1[1]]]
    ok(J.get('c') == [R.fx_chain(x) for x in FX2], 'AUDFX.chain 對拍 %s' % [(x, y) for x, y in zip(J.get('c', []), [R.fx_chain(x) for x in FX2]) if x != y][:2])
    ok(J.get('s') == [R.fx_store(x) for x in FX2], 'AUDFX.store 對拍 %r' % J.get('s'))
    ok(J.get('m') == [R.talk_mon_graph(t, 2.8, 1) for t in TS], 'talkMon 帶校正對拍 %r' % r.stderr[-300:])
    ok(J.get('d') == [R.talk_mon_dual(AT, t, 2.8, 1) for t in TS], 'talkMonDual 帶校正對拍')


def _real():
    import numpy as np
    if not ff: return
    td = tempfile.mkdtemp(prefix='audcal_')
    try:
        sr, Tn = 48000, 90.0; n = int(sr * Tn); rng = np.random.default_rng(7); t = np.arange(n) / sr
        syl = np.convolve(np.repeat(rng.random(int(Tn * 8) + 1) ** 2, sr // 8)[:n], np.ones(960) / 960, 'same')
        turn = (np.searchsorted(np.cumsum(rng.uniform(1.5, 5.0, 80)), t) % 2 == 0).astype(float)
        vo = lambda s: np.convolve(np.random.default_rng(s).standard_normal(n), [1, 0.7, 0.4, 0.2], 'same') * syl
        A, B = vo(1) * turn * 0.07, vo(2) * (1 - turn) * 0.03
        def wav(name, x, ch=1):
            p = os.path.join(td, name); os.makedirs(os.path.dirname(p), exist_ok=True)
            subprocess.run([ff, '-v', 'error', '-y', '-f', 'f32le', '-ar', str(sr), '-ac', str(ch), '-i', '-', '-c:a', 'pcm_s24le', p], input=x.astype(np.float32).tobytes(), check=True); return p
        noise = lambda s: 1e-4 * np.random.default_rng(s).standard_normal(n)
        ta, tb = A + 0.04 * B + noise(3), B + 0.04 * A + noise(4)
        D = 240                                                                          # 5 ms
        tb_bad = -np.r_[np.zeros(D), tb[:-D]]
        mix = 0.7 * (ta + tb)
        def mkproj(name, a, b):
            d = os.path.join(td, name); fa, fb = wav(name + '_rec/a.wav', a), wav(name + '_rec/b.wav', b); fm = wav(name + '_rec/mix.wav', np.repeat(mix[:, None], 2, 1).ravel(), 2)
            os.makedirs(d, exist_ok=True)
            json.dump({'name': name, 'mode': 'TALK', 'podcast': {'main_audio': {'file': fm}, 'speakers': [{'name': 'A', 'audio': {'file': fa}}, {'name': 'B', 'audio': {'file': fb}}]}}, open(os.path.join(d, 'project.json'), 'w'))
            return d, fm
        good, _ = mkproj('good', ta, tb); proj, fm = mkproj('bad', ta, tb_bad)
        quiet = lambda *_: None
        pj = lambda d: json.load(open(os.path.join(d, 'project.json'), encoding='utf-8'))
        before = pj(proj)
        ck = R.talk_check(common.load_spec(proj), proj, ff, progress=quiet)
        it = {(x['kind'], x['speaker']): x for x in ck['items']}
        ok(('polarity', 1) in it and ('delay', 1) in it and ('polarity', 0) not in it and ('delay', 0) not in it, '體檢抓到 B 反相與延遲 %r' % [(x['kind'], x['speaker'], x['value']) for x in ck['items']])
        if ('delay', 1) not in it: return
        ok(it[('delay', 1)]['fix'] == {'cal': {'1': {'delay': -D}}}, '延遲修正＝往前 %d 樣本 %r' % (D, it[('delay', 1)]['fix']))
        ok(('loud', 1) in it and it[('loud', 1)]['auto'] and ('mainloud', None) in it, '人跟人響度差與主混音響度有列 %r' % list(it))
        ok(pj(proj) == before, '體檢本身不寫 project.json')
        fixes = [x['fix'] for x in ck['items'] if x['auto'] and not x['done'] and x['kind'] != 'mainloud']
        R.talk_apply(proj, {'fixes': fixes}); P = pj(proj)
        ok(P['podcast']['speakers'][1].get('audio_cal') == {'inv': True, 'delay': -D} and P['audio']['bus']['on'] is True and 'audio_cal' not in P['podcast']['speakers'][0], '全部套用寫進講話者 %r' % P['podcast']['speakers'][1])
        ck2 = R.talk_check(common.load_spec(proj), proj, ff, progress=quiet)
        ok(all(x['done'] for x in ck2['items'] if x['kind'] in ('polarity', 'delay', 'loud')), '套用後標成已處理')
        R.talk_set(good, {'bus': {'on': True}})
        def output(d, gains=(0.0, 0.0), bus_g=0.0):
            rows, _ = R.talk_rows(common.load_spec(d), d, ff)
            ins, fc, _ = R.talk_graph(rows, None, list(gains), bus_g, 1, ch=2, total=Tn - 0.1)
            z = subprocess.run([ff, '-v', 'error'] + ins + ['-filter_complex', fc, '-map', '[aout]', '-f', 'f32le', '-ac', '2', '-'], capture_output=True)
            ok(z.returncode == 0, '輸出圖跑得動 %r' % z.stderr[-300:])
            return np.frombuffer(z.stdout, np.float32).reshape(-1, 2).astype(float)[:, 0]
        db = lambda u, v: 20 * np.log10(np.sqrt(((u - v) ** 2).mean()) / (np.sqrt((u ** 2).mean()) + 1e-12) + 1e-12)
        og, of = output(good), output(proj); k = min(len(og), len(of)) - sr
        res_fix = db(og[sr:k], of[sr:k])
        R.talk_set(proj, {'cal': {'1': None}}); ob = output(proj); res_bad = db(og[sr:k], ob[sr:k]); R.talk_set(proj, {'cal': {'1': {'inv': True, 'delay': -D}}})
        ok(res_fix <= -60 and res_bad > -10, '修完跟沒動過的版本相減 %.1f dB（要 ≤ -60；沒修 %.1f dB）' % (res_fix, res_bad))
        u = R.talk_undo(proj); P = pj(proj)
        ok(u['ok'] and 'audio_cal' not in P['podcast']['speakers'][1] and 'bus' not in P.get('audio', {}), '復原回套用前 %r %r' % (P['podcast']['speakers'][1], P.get('audio')))
        ok(R.talk_undo(proj)['ok'] is False, '沒得復原時回錯誤')
        R.talk_apply(proj, {'fixes': fixes})
        # 整集量測＋±6 dB
        st = R.talk_analyze(common.load_spec(proj), proj, ff, progress=quiet)
        ok(st.get('ok') and abs(st['final']['integrated'] + 14) <= 0.3 and st['rows'][1].get('cal') == {'inv': True, 'delay': -D}, 'analyze 帶校正 %r' % st.get('final'))
        S = R.talk_state(common.load_spec(proj), proj, ff); ok(S['last'] and S['fresh'] and S['rows'][1]['cal'] == {'inv': True, 'delay': -D}, 'state 帶 cal、量測是新的')
        R.talk_set(proj, {'cal': {'1': {'inv': True, 'delay': -D, 'trim': -6}}})
        ok(R.talk_state(common.load_spec(proj), proj, ff)['fresh'] is False, '改了 ±dB＝上次量測過期')
        only = lambda seg: np.sqrt((seg ** 2).mean())
        g = [r['gain_db'] for r in st['rows']]
        o0, o6 = output(good, g, st['bus_db']), None; R.talk_set(good, {'cal': {'1': {'trim': -6}}}); o6 = output(good, g, st['bus_db']); R.talk_set(good, {'cal': {'1': None}})
        mB = (np.convolve(1 - turn, np.ones(sr // 2) / (sr // 2), 'same') > 0.999)[sr:k]; mA = (np.convolve(turn, np.ones(sr // 2) / (sr // 2), 'same') > 0.999)[sr:k]
        dB_ = 20 * np.log10(only(o6[sr:k][mB]) / only(o0[sr:k][mB])); dA_ = 20 * np.log10(only(o6[sr:k][mA]) / only(o0[sr:k][mA]))
        ok(-6.8 <= dB_ <= -3.0 and abs(dA_) <= 1.0, '每人 -6 dB：B 講話段 %+.1f dB（總線壓縮前 -6）、A 段 %+.1f dB' % (dB_, dA_))
        # ④ 監視器（真 mpv）
        if mpv and os.path.exists(mpv):
            R.talk_set(proj, {'cal': {'1': {'inv': True, 'delay': -D, 'trim': 2}}, 'speakers': {'0': {'on': True, 'nr': 2}, '1': {'on': False, 'deess': 1, 'hum': 60}}})
            spec = common.load_spec(proj); rows, _ = R.talk_rows(spec, proj, ff)
            seg = lambda p: '%%%d%%%s' % (len(p.encode('utf-8')), p)
            edl = os.path.join(td, 'm.edl'); open(edl, 'w', encoding='utf-8', newline='\n').write('\n'.join(['# mpv EDL v0', seg(fm), '!new_stream', seg(rows[0][1]['file']), '!new_stream', seg(rows[1][1]['file'])]) + '\n')
            tr = [{'id': 2 + i, 'env': None, 'ch': None, 'fx': fx, 'g': g[i], 'trim': (a.get('cal') or {}).get('trim', 0), 'inv': (a.get('cal') or {}).get('inv', False), 'delay': (a.get('cal') or {}).get('delay', 0)} for i, (nm, a, fx, si) in enumerate(rows)]
            at = [{'id': 1, 'ch': None, 'v': 1}, {'id': 2, 'ch': None, 'v': 0}, {'id': 3, 'ch': None, 'v': 0}]
            def play(name, graph, af=None):
                prev = None
                for i in range(5):
                    ow = os.path.join(td, 'out_%s.wav' % name)
                    z = subprocess.run([mpv, '--no-config', '--no-video', '--msg-level=all=warn', '--ao=pcm', '--ao-pcm-file=' + ow, '--audio-samplerate=48000', '--audio-channels=stereo', '--start=2', '--length=20', '--hr-seek=yes', '--lavfi-complex=' + graph] + (['--af=@tms:' + af] if af else []) + [edl], capture_output=True, text=True, timeout=180)
                    if z.returncode or not os.path.exists(ow): ok(False, 'mpv %s：%s' % (name, (z.stderr or '')[-400:])); return None
                    cur = np.frombuffer(subprocess.run([ff, '-v', 'error', '-i', ow, '-f', 'f32le', '-ac', '2', '-'], capture_output=True).stdout, np.float32).reshape(-1, 2).astype(float)[:, 0]
                    if prev is not None and len(prev) == len(cur) and np.abs(prev - cur).max() < 1e-6: return cur
                    prev = cur
                ok(False, '%s：連播 5 輪不穩定' % name); return prev
            def lag(x, y):
                m = min(len(x), len(y), sr * 8); c = np.fft.irfft(np.fft.rfft(y[:m], 2 * m) * np.conj(np.fft.rfft(x[:m], 2 * m))); i = int(np.argmax(c)); return i if i < m else i - 2 * m
            single, dual = play('single', R.talk_mon_graph(tr, st['bus_db'], st['comp'])), play('dual', R.talk_mon_dual(at, tr, st['bus_db'], st['comp']), R.talk_mon_sw('b'))
            ins, fc, _ = R.talk_graph(rows, None, g, st['bus_db'], st['comp'], ch=2, total=30.0)
            exp = np.frombuffer(subprocess.run([ff, '-v', 'error'] + ins + ['-filter_complex', fc, '-map', '[aout]', '-f', 'f32le', '-ac', '2', '-'], capture_output=True).stdout, np.float32).reshape(-1, 2).astype(float)[2 * sr:22 * sr, 0]
            if single is not None and dual is not None:
                def resid(x, y):
                    l_ = lag(x, y); m = min(len(x), len(y)) - abs(l_) - 2; u, v = (x[:m], y[l_:l_ + m]) if l_ >= 0 else (x[-l_:-l_ + m], y[:m]); return l_, db(u[sr:-sr], v[sr:-sr])
                l1, r1 = resid(single, dual); l2, r2 = resid(exp, single)
                ok(abs(l1) <= 1 and r1 <= -60, '雙邊圖聽多軌＝單獨多軌圖（帶校正）：時差 %d、殘餘 %.1f dB' % (l1, r1))
                ok(abs(l2) <= 1 and r2 <= -30, '監視器＝輸出公式（帶校正）：時差 %d 樣本、殘餘 %.1f dB' % (l2, r2))
                print('監視器對輸出：時差 %d 樣本、殘餘 %.1f dB；雙邊對單邊 %.1f dB' % (l2, r2, r1))
        # ⑤ 嗡聲、齒音、主混音響度
        env = (np.sin(2 * np.pi * t / 2.0) > 0.3).astype(float)
        hum = 0.01 * np.sin(2 * np.pi * 60 * t) + 0.006 * np.sin(2 * np.pi * 120 * t)
        S_ = np.random.default_rng(9).standard_normal(n); F = np.fft.rfft(S_); fr = np.fft.rfftfreq(n, 1 / sr); F[(fr < 5500) | (fr > 9000)] = 0; sib = np.fft.irfft(F, n); sib /= sib.std()
        burst = ((t % 1.0) < 0.2).astype(float)
        h = os.path.join(td, 'hs'); os.makedirs(h)
        f1 = wav('hs_rec/h.wav', A * 1.5 + hum + noise(5)); f2 = wav('hs_rec/s.wav', B * 2 * (1 - burst) + 0.1 * sib * burst + noise(6)); fm2 = wav('hs_rec/m.wav', np.repeat((0.15 * mix)[:, None], 2, 1).ravel(), 2)
        json.dump({'name': 'hs', 'mode': 'TALK', 'podcast': {'main_audio': {'file': fm2}, 'speakers': [{'name': 'H', 'audio': {'file': f1}}, {'name': 'S', 'audio': {'file': f2}}]}}, open(os.path.join(h, 'project.json'), 'w'))
        ck = R.talk_check(common.load_spec(h), h, ff, progress=quiet); it = {(x['kind'], x['speaker']): x for x in ck['items']}
        ok(('hum', 0) in it and it[('hum', 0)]['value'] == 60 and not it[('hum', 0)]['auto'], '60 Hz 嗡聲：列出、只建議 %r' % [(x['kind'], x['speaker'], x['value']) for x in ck['items']])
        ok(('sib', 1) in it and it[('sib', 1)]['fix'] == {'fx': {'1': {'deess': 1}}} and not it[('sib', 1)]['auto'], '齒音：列出、只建議、預設輕')
        R.talk_apply(h, {'fixes': [it[k]['fix'] for k in (('hum', 0), ('sib', 1)) if k in it]})
        rows, _ = R.talk_rows(common.load_spec(h), h, ff)
        def one(i, with_fx=True):
            a, fx = rows[i][1], rows[i][2]; c = R.fx_chain(fx) if with_fx else ''
            return np.frombuffer(subprocess.run([ff, '-v', 'error', '-i', a['file'], '-af', c or 'anull', '-f', 'f32le', '-ac', '1', '-'], capture_output=True).stdout, np.float32).astype(float)
        def band(x, lo, hi):
            F = np.fft.rfft(x); fr = np.fft.rfftfreq(len(x), 1 / sr); return 10 * np.log10((np.abs(F[(fr >= lo) & (fr < hi)]) ** 2).sum() + 1e-20)
        dh = band(one(0), 59, 61) - band(one(0, False), 59, 61); ds = band(one(1), 5500, 9000) - band(one(1, False), 5500, 9000)
        ok(dh <= -20 and -20 <= ds <= -1.5, '套用後 60 Hz %+.1f dB、齒音頻帶 %+.1f dB' % (dh, ds))
        spec = common.load_spec(h); R.talk_set(h, {'bus': {'loud': True}}); spec = common.load_spec(h)
        out = R.talk_main_loud(spec, h, ff, progress=quiet)
        v = R._ebur_g(ff, ['-i', out], '[0:a]anull[aout]') if out else None
        ok(R.bus_loud(spec) and v is not None and abs(v + 14) <= 0.3, '主混音補到 -14：%r LUFS' % v)
        m1 = os.path.getmtime(out) if out else 0; ok(R.talk_main_loud(spec, h, ff, progress=quiet) == out and os.path.getmtime(out) == m1, '沒改＝沿用')
        print('S1 聲音校正：反相＋5 ms 修回殘餘 %.1f dB（沒修 %.1f）；60 Hz %+.1f dB、齒音 %+.1f dB；主混音 %.2f LUFS' % (res_fix, res_bad, dh, ds, v or 0))
    finally:
        if os.environ.get('AUDCAL_KEEP'): print('KEEP', td)
        else: shutil.rmtree(td, ignore_errors=True)


try: _real()
except Exception as e:
    import traceback; traceback.print_exc(); bad.append('real 例外：%r' % e)

if bad:
    print('FAIL（%d）' % len(bad)); [print(' -', b) for b in bad[:20]]; sys.exit(1)
print('test_audiocal.py：全部通過')
