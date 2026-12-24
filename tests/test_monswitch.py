# S0（2026-12-04，audiofx）：訪談監視器〔主混音｜多軌〕切換鈕（評估_多軌混音 §2.1 做法丙）。
# ① JS（AUDFX.talkMonDual／talkMonSw／talkMonAlign）與 Python（reel_audio.talk_mon_dual／talk_mon_sw／talk_mon_align）逐字相同；talkMon 舊圖字串沒變
# ② 真 mpv 播一張雙邊圖（EDL：主混音＋兩人分軌＋兩條 gate 包絡）：聽 A＝跟主混音原檔逐樣本相同（時間差 0）；聽 B＝跟單獨的 talk_mon_graph 逐樣本相同
# ③ 等響度只壓大聲的那邊；沒量過整集＝EDL 不帶包絡（舊專案不變）、量過＝帶
# 跑法：python3 -I -X utf8 tests/test_monswitch.py（JS 對拍要 node、播放要 mpv＋ffmpeg）
import json, os, re, shutil, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_audio as R, common  # noqa: E402

bad = []
def ok(c, msg):
    if not c: bad.append(msg)

node, ff = shutil.which('node'), shutil.which('ffmpeg'); mpv = shutil.which('mpv') or common.load_tools().get('mpv')
src = open(os.path.join(ROOT, 'desktop', 'tlshared.js'), encoding='utf-8').read()
m_ = re.search(r'const AUDFX = \(\(\) => \{.*?\n  \}\)\(\);\n', src, re.S)
def runjs(prog, arg):
    with tempfile.TemporaryDirectory() as td_:
        fp = os.path.join(td_, 'p.js'); open(fp, 'w', encoding='utf-8').write("const ARG = require('fs').readFileSync(0, 'utf8');\n" + prog)
        return subprocess.run([node, fp], input=arg, capture_output=True, text=True, encoding='utf-8')

T = [{'id': 3, 'env': 6, 'ch': None, 'fx': {'on': True, 'nr': 2, 'match': {'k': 'mic', 'mic': 'sm58_sm7b'}}, 'g': 10.2}, {'id': 4, 'env': None, 'ch': 1, 'fx': None, 'g': -0.004, 'mute': True},
     {'id': 5, 'env': 7, 'ch': 0, 'fx': {'eq': [{'t': 'bell', 'f': 500, 'g': 3, 'q': 1}]}, 'g': 16.3}]
AT = [{'id': 1, 'ch': None, 'v': 1}, {'id': 3, 'ch': None, 'v': 0}, {'id': 4, 'ch': 1, 'v': 1}, {'id': 5, 'ch': 0, 'v': 0}]
cases = [[AT, T, 2.8, 1], [AT[:1], T[:1], -0.0, 0], [AT[:2], T[:1], 1.25, 2]]
if node and m_:
    r = runjs(m_.group(0) + '\nconst C = JSON.parse(ARG); process.stdout.write(JSON.stringify({ d: C.map(c => AUDFX.talkMonDual(c[0], c[1], c[2], c[3])), s: [AUDFX.talkMonSw("a", 0, -9.2), AUDFX.talkMonSw("b", -3.5, 0), AUDFX.talkMonSw("a"), AUDFX.talkMonSw("b", 0, 0)],'
              ' l: [AUDFX.talkMonAlign(-23.2, -14), AUDFX.talkMonAlign(-14, -18.5), AUDFX.talkMonAlign(null, -14), AUDFX.talkMonAlign(-14, -14)], m: C.map(c => AUDFX.talkMon(c[1], c[2], c[3])) }));', json.dumps(cases))
    J = json.loads(r.stdout) if r.returncode == 0 else {}
    ok(bool(J) and all(j == R.talk_mon_dual(*c) for c, j in zip(cases, J['d'])), 'talkMonDual JS／Python 逐字相同 %r' % (r.stderr[-300:],))
    ok(bool(J) and J['s'] == [R.talk_mon_sw('a', 0, -9.2), R.talk_mon_sw('b', -3.5, 0), R.talk_mon_sw('a'), R.talk_mon_sw('b', 0, 0)], 'talkMonSw JS／Python 逐字相同 %r' % (J.get('s'),))
    ok(bool(J) and J['l'] == [list(R.talk_mon_align(-23.2, -14)), list(R.talk_mon_align(-14, -18.5)), list(R.talk_mon_align(None, -14)), list(R.talk_mon_align(-14, -14))], 'talkMonAlign JS／Python 相同 %r' % (J.get('l'),))
    ok(bool(J) and all(j == R.talk_mon_graph(c[1], c[2], c[3]) for c, j in zip(cases, J['m'])), 'talkMon（舊圖）仍與 Python 逐字相同')
ok(R.talk_mon_align(-23.2, -14) == (0.0, -9.2) and R.talk_mon_align(-14, -18.5) == (-4.5, 0.0) and R.talk_mon_align(None, -14) == (0.0, 0.0), '等響度：只壓大聲那邊、量不到不動')
ok(R.talk_mon_sw('a').startswith('lavfi=[pan=stereo|c0=1.00000*c0+0.00000*c2') and R.talk_mon_sw('b', 0, -6.0206).count('0.50000') == 2, '切換 af 係數')
g = R.talk_mon_dual(AT, T, 2.8, 1)
ok(g.count('asplit=2') == 3 and 'atrim=start_sample=1200,asetpts=PTS-0.025/TB,aformat=sample_fmts=fltp:channel_layouts=stereo[bs]' in g and g.endswith('amerge=inputs=2,channelmap=map=0|1|2|3:channel_layout=quad[ao]') and 'adelay=delays=1200S:all=1,aformat' not in g.split('[bs]')[1], 'B 實體切掉延遲、A 不動 %s' % g[-360:])
ok(R.talk_mon_graph(T[:1], 2.8, 1).endswith('pan=stereo|c0=c0|c1=c0[ao]'), '舊圖尾端沒變')

# ③ 沒量過整集＝EDL 不帶包絡
def _real():
    import numpy as np
    if not (ff and mpv and os.path.exists(mpv)): return
    td = tempfile.mkdtemp(prefix='monsw_')
    try:
        sr, Tn = 48000, 24.0; n = int(sr * Tn); rng = np.random.default_rng(11); t = np.arange(n) / sr
        syl = np.convolve(np.repeat(rng.random(int(Tn * 8) + 1) ** 2, sr // 8)[:n], np.ones(2880) / 2880, 'same')
        turn = (np.searchsorted(np.cumsum(rng.uniform(1.5, 5.0, 30)), t) % 2 == 0).astype(float)
        vo = lambda s: np.convolve(np.random.default_rng(s).standard_normal(n), [1, 0.6, 0.2], 'same') * syl
        A, B = vo(1) * turn * 0.08, vo(2) * (1 - turn) * 0.05
        def wav(name, x, ch=1):
            p = os.path.join(td, name); subprocess.run([ff, '-v', 'error', '-y', '-f', 'f32le', '-ar', str(sr), '-ac', str(ch), '-i', '-', '-c:a', 'pcm_s24le', p], input=x.astype(np.float32).tobytes(), check=True); return p
        fa, fb = wav('a.wav', A + 0.08 * B + 1e-4 * rng.standard_normal(n)), wav('b.wav', B + 0.08 * A + 1e-4 * rng.standard_normal(n))
        mix = 0.5 * (A + B) + 3e-4 * rng.standard_normal(n); fm = wav('mix.wav', np.repeat(mix[:, None], 2, 1).ravel(), 2)   # 主混音：雙單聲道（跟錄音機一樣）
        proj = os.path.join(td, 'proj'); os.makedirs(proj)
        json.dump({'name': 't', 'mode': 'TALK', 'podcast': {'main_audio': {'file': fm}, 'speakers': [{'name': 'A', 'audio': {'file': fa}}, {'name': 'B', 'audio': {'file': fb}}]}}, open(os.path.join(proj, 'project.json'), 'w'))
        R.talk_set(proj, {'speakers': {'0': {'on': True, 'nr': 2}, '1': {'on': True, 'match': {'k': 'mic', 'mic': 'sm58_sm7b'}}}, 'bus': {'on': True}})
        spec = common.load_spec(proj)
        ok(R.talk_dual_ready(proj) is False and R.talk_mon_env(spec, proj, ff) == [], '沒量過整集＝EDL 不帶 gate 包絡（舊專案不變）')
        st = R.talk_analyze(spec, proj, ff, progress=lambda *_: None)
        ok(st.get('ok') and (st['gate']['on'] or not common.am_available()), 'analyze＋gate 開 %r' % (st.get('gate'),))
        spec = common.load_spec(proj)
        ok(R.talk_dual_ready(proj) is True, '量過整集＝多軌那邊聽得到')
        env = R.talk_mon_env(spec, proj, ff)
        ok(not common.am_available() or [k for k, _ in env] == ['A', 'B'], '量過整集（沒開 mon）也帶兩條包絡 %r' % env)
        mi = R.talk_main_lufs(spec, proj, ff, measure=False); S = R.talk_state(spec, proj, ff)
        ok(mi is not None and -40 < mi < -5 and S.get('main_i') == mi, '主混音整集響度存快取 %r／state %r' % (mi, S.get('main_i')))
        if len(env) != 2: return
        seg = lambda p: '%%%d%%%s' % (len(p.replace('\\', '/').encode('utf-8')), p.replace('\\', '/'))
        edl = os.path.join(td, 'm.edl'); open(edl, 'w', encoding='utf-8', newline='\n').write('\n'.join(['# mpv EDL v0', seg(fm), '!new_stream', seg(fa), '!new_stream', seg(fb), '!new_stream', seg(env[0][1]), '!new_stream', seg(env[1][1])]) + '\n')
        tr = [{'id': 2 + i, 'env': 4 + i, 'ch': None, 'fx': r['fx'], 'g': r['gain_db']} for i, r in enumerate(st['rows'])]
        at = [{'id': 1, 'ch': None, 'v': 1}, {'id': 2, 'ch': None, 'v': 0}, {'id': 3, 'ch': None, 'v': 0}]   # 主混音＋兩人分軌（分軌跟多軌那邊共用同一條音軌＝asplit；v＝Solo／Mute 狀態）
        gd, gb_ = R.talk_mon_dual(at, tr, st['bus_db'], st['comp']), R.talk_mon_graph(tr, st['bus_db'], st['comp'])
        open(os.path.join(td, 'gd.txt'), 'w', encoding='utf-8').write(gd); open(os.path.join(td, 'gb.txt'), 'w', encoding='utf-8').write(gb_)
        def play1(name, g, af=None, start=2.0, dur=14.0):
            ow = os.path.join(td, 'out_' + name + '.wav')   # 檔名加前綴：macOS 不分大小寫，'B.wav' 會蓋掉素材 b.wav（踩過）
            rr = subprocess.run([mpv, '--no-config', '--no-video', '--msg-level=all=warn', '--ao=pcm', '--ao-pcm-file=' + ow, '--audio-samplerate=48000', '--audio-channels=stereo', '--start=%s' % start, '--length=%s' % dur, '--hr-seek=yes', '--lavfi-complex=' + g] + (['--af=@tms:' + af] if af else []) + [edl], capture_output=True, text=True, timeout=120)
            ok(rr.returncode == 0 and os.path.exists(ow), 'mpv 播得動 %s：rc=%s %s' % (name, rr.returncode, (rr.stderr or '')[-600:]))
            if not os.path.exists(ow): return None
            r_ = subprocess.run([ff, '-v', 'error', '-i', ow, '-f', 'f32le', '-ac', '2', '-'], capture_output=True)
            return np.frombuffer(r_.stdout, np.float32).reshape(-1, 2).astype(float)
        def play(name, g, af=None, **kw):
            """機器很忙時 mpv 多輸入的 lavfi-complex 會掉幀（本機 load 40～90 實測：B 邊整段變靜音）：同一張圖連播兩次，兩次逐樣本相同才算數（最多 5 輪）。"""
            prev = None
            for i in range(5):
                cur = play1(name, g, af, **kw)
                if cur is None: return None
                if prev is not None and len(prev) == len(cur) and float(np.abs(prev - cur).max()) < 1e-6: return cur
                prev = cur
            ok(False, '%s：連播 5 輪都不穩定（機器太忙？）' % name); return cur
        oa, ob = play('A', gd, R.talk_mon_sw('a')), play('B', gd, R.talk_mon_sw('b')); ref = play('Bref', gb_)
        if oa is None or ob is None or ref is None: return
        mm = np.frombuffer(subprocess.run([ff, '-v', 'error', '-i', fm, '-f', 'f32le', '-ac', '2', '-'], capture_output=True).stdout, np.float32).reshape(-1, 2).astype(float)
        def lag(x, y):   # y 相對 x 的樣本差（互相關）
            k = min(len(x), len(y), 48000 * 8); X, Y = x[:k, 0], y[:k, 0]; c = np.fft.irfft(np.fft.rfft(Y, 2 * k) * np.conj(np.fft.rfft(X, 2 * k)))
            i = int(np.argmax(c)); return i if i < k else i - 2 * k
        def resid(x, y):   # 對齊 1 樣本內再比：殘餘 dB（相對 x）
            l_ = lag(x, y); k = min(len(x), len(y)) - 2; u, v = (x[:k, 0], y[l_:l_ + k, 0]) if l_ >= 0 else (x[-l_:-l_ + k, 0], y[:k, 0])
            return 20 * np.log10(np.sqrt(((u - v) ** 2).mean()) / (np.sqrt((u ** 2).mean()) + 1e-12) + 1e-12)
        a0 = int(2.0 * sr); ra = mm[a0:a0 + len(oa)]
        ok(abs(lag(ra, oa)) <= 1 and resid(ra, oa) <= -60, '聽 A＝主混音原檔：時間差 %d 樣本（要 ≤1）、殘餘 %.1f dB（要 ≤ -60）' % (lag(ra, oa), resid(ra, oa)))
        ok(abs(lag(ref, ob)) <= 1 and resid(ref, ob) <= -60, '聽 B＝單獨的多軌圖：時間差 %d 樣本（要 ≤1）、殘餘 %.1f dB（要 ≤ -60）' % (lag(ref, ob), resid(ref, ob)))
        res, res2 = resid(ra, oa), resid(ref, ob)
        if False: print('B／多軌單圖 每秒比（dB）', [round(20 * np.log10(np.sqrt((ob[i:i + 48000, 0] ** 2).mean() + 1e-12) / np.sqrt((ref[i:i + 48000, 0] ** 2).mean() + 1e-12)), 1) for i in range(0, min(len(ob), len(ref)) - 48000, 48000)])
        # 單聲道模式（A 與 B 用同一條音軌、要 asplit）：同樣要對
        t1 = [{'id': 1, 'env': None, 'ch': None, 'fx': {'on': True, 'nr': 1}, 'g': 3.0}]; a1 = [{'id': 1, 'ch': None, 'v': 1}]
        gs_ = R.talk_mon_dual(a1, t1, -2.0, 1); rs_, bs_, as_ = play('sr', R.talk_mon_graph(t1, -2.0, 1)), play('sb', gs_, R.talk_mon_sw('b')), play('sa', gs_, R.talk_mon_sw('a'))
        if rs_ is not None and bs_ is not None and as_ is not None:
            ok(abs(lag(rs_, bs_)) <= 1 and resid(rs_, bs_) <= -60 and abs(lag(ra, as_)) <= 1 and resid(ra, as_) <= -60, '單聲道模式（同一條音軌分兩路）：B 殘餘 %.1f／A 殘餘 %.1f dB' % (resid(rs_, bs_), resid(ra, as_)))
        # 等響度：B 聽起來 −14，A 約 mi；對齊後兩邊整集響度差 ≤0.3 dB
        ad, bd = R.talk_mon_align(mi, st['final']['integrated']); oa2, ob2 = play('A2', gd, R.talk_mon_sw('a', ad, bd)), play('B2', gd, R.talk_mon_sw('b', ad, bd))
        rms = lambda x: 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-12)
        lu = lambda n: R._ebur_g(ff, ['-i', os.path.join(td, 'out_%s.wav' % n)], '[0:a]anull[aout]')
        la, lb = lu('A2'), lu('B2')
        ok(abs(rms(ob2) - rms(ob) - bd) <= 0.05 and abs(rms(oa2) - rms(oa) - ad) <= 0.05 and bd < 0 and ad == 0, '等響度只壓大聲那邊：A %+.2f／B %+.2f dB（目標 %+.2f／%+.2f）' % (rms(oa2) - rms(oa), rms(ob2) - rms(ob), ad, bd))
        ok(la is not None and lb is not None and abs(la - lb) <= 2.0, '等響度後兩邊這段的響度差 %s／%s LUFS（整集對齊，單段允許差 2）' % (la, lb))
        print('S0 切換鈕：聽 A 殘餘 %.1f dB、聽 B 殘餘 %.1f dB（對齊 ≤1 樣本）；等響度 A %+.1f／B %+.1f dB' % (res, res2, ad, bd))
    finally:
        if os.environ.get('MONSW_KEEP'): print('KEEP', td, json.dumps({'gd': gd}) if 'gd' in dir() else '')
        else: shutil.rmtree(td, ignore_errors=True)
try: _real()
except Exception as e:
    import traceback; traceback.print_exc(); bad.append('real 例外：%r' % e)

if bad:
    print('FAIL（%d）' % len(bad)); [print(' -', b) for b in bad[:12]]; sys.exit(1)
print('test_monswitch.py：全部通過')
