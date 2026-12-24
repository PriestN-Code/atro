# S2（2026-12-05，audiofx）：正片／短片打開講話者分軌＝取代主混音（不疊加），分軌套母專案的聲音校正。
# ① spk_mix 單元：被取代的段只剩分軌、其他段原音照舊、跟沒被取代的鄰段溶接互補；±dB／反相／延遲；沒開分軌＝None（舊專案不變）
# ② 真輸出（子專案 reel_render）：主混音＝兩人分軌相加時，打開兩條分軌的成片跟沒打開的一樣大聲、波形相同（舊的疊加做法會大 6 dB）；
#    主混音換成別的頻率時，打開分軌後主混音的頻率消失
# ③ 監視器（reel/monitor.js）：分軌開著＝原音那道的主混音部分在分軌跟得上的段歸零；沒開＝原樣
# 跑法：python3 -X utf8 tests/test_spkreplace.py（要 numpy、ffmpeg；③要 node）
import json, os, re, shutil, subprocess, sys, tempfile, wave
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, HERE)
import reel_audio as R, common as C  # noqa: E402
import test_family as F  # noqa: E402

bad = []
def ok(c, msg):
    if not c: bad.append(msg)

ff, node = shutil.which('ffmpeg'), shutil.which('node')


def unit():
    import numpy as np
    td = tempfile.mkdtemp(prefix='spkrep_')
    try:
        sr = 48000; total = 4 * sr
        def wav16(name, v, n=10 * sr):
            p = os.path.join(td, name)
            with wave.open(p, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.full(n, v) * 32767).astype('<i2').tobytes() if np.isscalar(v) else (np.asarray(v) * 32767).astype('<i2').tobytes())
            return p
        src = os.path.join(td, 'src.wav')
        with wave.open(src, 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.full(total * 2, 0.5) * 32767).astype('<i2').tobytes())
        ramp = np.arange(10 * sr) / (20.0 * sr)
        a, b = wav16('a.wav', 0.1), wav16('b.wav', ramp)
        stems = [{'id': 'a', 'name': 'A', 'file': a}, {'id': 'b', 'name': 'B', 'file': b}]
        tracks = {'spk:a': {'mute': False}, 'spk:b': {'mute': True}}
        x = sr // 4
        rows = [{'p': 0, 'n': sr, 'r': 1.0, 'x': 0}, {'p': sr, 'n': sr, 'r': None, 'x': 0}, {'p': 2 * sr - x, 'n': sr + x, 'r': 3.0, 'x': x}, {'p': 3 * sr, 'n': sr, 'r': 4.0, 'x': 0}]
        def mix(st, tr):
            o = os.path.join(td, 'o.wav')
            if R.spk_mix(ff, src, rows, st, tr, sr, total, o) is None: return None
            with open(o, 'rb') as f: off, ln = R._wav_data(f); f.seek(off); return np.frombuffer(f.read(ln), '<f4').reshape(-1, 2)[:, 0].astype(float)
        ok(mix(stems, {}) is None and mix(stems, {'spk:a': {'mute': True}}) is None, '沒開分軌＝None（照舊用原音）')
        y = mix(stems, tracks)
        near = lambda s, e, v, msg: ok(np.abs(y[s:e] - v).max() < 2e-4, '%s：%.5f..%.5f 要 %.4f' % (msg, y[s:e].min(), y[s:e].max(), v))
        near(100, sr - 100, 0.1, '取代：只剩分軌（原音 0.5 不見、沒疊加）')
        near(sr, 2 * sr - x, 0.5, '沒有分軌的段原音照舊')
        mid = 2 * sr - x // 2; ok(abs(y[mid] - (0.5 * 0.5 + 0.1 * 0.5)) < 2e-3, '溶接重疊中點＝原音與分軌互補 %.4f' % y[mid])
        near(2 * sr + 100, total - 100, 0.1, '後面兩段取代')
        y0 = mix(stems, {'spk:b': {'mute': False}}); yc = mix([dict(stems[1], cal={'trim': 6, 'inv': True, 'delay': 4800})], {'spk:b': {'mute': False}})
        i = sr // 2; want = -ramp[int(1.0 * sr) + i - 4800] * 10 ** (6 / 20)
        ok(abs(y0[i] - ramp[sr + i]) < 2e-4 and abs(yc[i] - want) < 4e-4, '校正：+6 dB、反相、延遲 100 ms %.5f 要 %.5f' % (yc[i], want))
        st = C.spk_list({'podcast': {'speakers': [{'name': 'A', 'audio': {'file': a}, 'audio_cal': {'inv': True}}, {'name': 'B', 'audio': {'file': b}}]}})
        ok(st[0].get('cal') == {'inv': True} and 'cal' not in st[1], 'spk_list 帶母專案校正（沒設＝沒有欄位）')
    finally:
        shutil.rmtree(td, ignore_errors=True)


def render():
    import numpy as np
    if not F.HAS: return
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='spkrep2_'))
    try:
        media = os.path.join(tmp, '素材'); F.make_media(media); root = os.path.join(tmp, '20261205_分軌'); F.make_parent(root, media)
        sine = lambda f, n: F.sh([F.FF, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'sine=f=%d:d=12:sample_rate=48000' % f, '-c:a', 'pcm_s16le', os.path.join(media, n)])
        sine(300, 'spk_a.wav'); sine(500, 'spk_b.wav')
        F.sh([F.FF, '-y', '-v', 'error', '-i', os.path.join(media, 'spk_a.wav'), '-i', os.path.join(media, 'spk_b.wav'), '-filter_complex', 'amix=inputs=2:normalize=0,pan=stereo|c0=c0|c1=c0', '-c:a', 'pcm_s16le', os.path.join(media, 'REC.wav')])
        P = F.rj(root, 'project.json'); sp = P['podcast']['speakers']
        sp[0]['audio'] = {'file': os.path.join(media, 'spk_a.wav').replace('\\', '/')}; sp[1]['audio'] = {'file': os.path.join(media, 'spk_b.wav').replace('\\', '/')}; F.wj(P, root, 'project.json')
        child = os.path.normpath(F.last(F.core('new_project.py', '--family-create', '--project', root, '--name', 'Reel1', '--size', '640x360', '--fps', '30'))['project'])
        ids = [C.spk_id(x) for x in C.load_spec(root)['podcast']['speakers']]
        def run(tracks):
            F.wj({'audio': {'loudnorm': False}, 'captions': {'enabled': False}, 'tracks': tracks}, child, '專案檔', 'settings.json')
            shutil.rmtree(os.path.join(child, 'exports'), ignore_errors=True)      # 舊成片留著會讀到上一次的
            r = F.last(F.core('reel_render.py', '--project', child, env={'EDITDESK_REEL_ENC': 'cpu'})); assert r['ok'], r
            mp4 = [f for f in os.listdir(os.path.join(child, 'exports')) if f.endswith('_reel.mp4')]; assert len(mp4) == 1, mp4
            raw = subprocess.run([F.FF, '-v', 'error', '-i', os.path.join(child, 'exports', mp4[0]), '-map', '0:a:0', '-ac', '1', '-ar', '48000', '-f', 'f32le', '-'], capture_output=True).stdout
            return np.frombuffer(raw, np.float32).astype(float)
        base = run({}); both = run({'spk:' + ids[0]: {'mute': False}, 'spk:' + ids[1]: {'mute': False}})
        k = min(len(base), len(both)) - 4800; u, v = base[4800:k], both[4800:k]
        rms = lambda z: 20 * np.log10(np.sqrt((z ** 2).mean()) + 1e-12)
        d = rms(v) - rms(u); res = rms(u - v) - rms(u)
        ok(abs(d) < 0.3 and res < -30, '主混音＝兩軌相加：打開分軌後一樣大聲（差 %+.2f dB，疊加會 +6）、波形相減 %.1f dB' % (d, res))
        def level(z, f):
            Z = np.abs(np.fft.rfft(z * np.hanning(len(z)))); fr = np.fft.rfftfreq(len(z), 1 / 48000); return 20 * np.log10(Z[(fr > f - 3) & (fr < f + 3)].max() + 1e-12)
        sine(1000, 'tone.wav'); F.sh([F.FF, '-y', '-v', 'error', '-i', os.path.join(media, 'tone.wav'), '-ac', '2', '-c:a', 'pcm_s16le', os.path.join(media, 'REC.wav')])
        shutil.rmtree(os.path.join(root, 'talk', 'main_aligned.wav'), ignore_errors=True)
        for n in os.listdir(os.path.join(root, 'talk')):
            if n.startswith('main_aligned'): os.remove(os.path.join(root, 'talk', n))
        one = run({'spk:' + ids[0]: {'mute': False}})
        ok(level(one, 300) - level(one, 1000) > 30 and level(one, 300) - level(one, 500) > 30, '只開甲的分軌：聽到甲（300 Hz），主混音（1000 Hz）%.0f dB 以下、乙沒有' % (level(one, 300) - level(one, 1000)))
        off = run({})
        ok(level(off, 1000) - level(off, 300) > 30, '沒開分軌＝照舊主混音')
        print('S2 分軌取代：輸出差 %+.2f dB、波形相減 %.1f dB；只開一軌時主混音低 %.0f dB' % (d, res, level(one, 300) - level(one, 1000)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def monitor():
    if not node: return
    src = open(os.path.join(ROOT, 'desktop', 'reel', 'monitor.js'), encoding='utf-8').read()
    def grab(head):
        i = src.index(head); j = src.index('\n  }\n', i) + 4; return src[i:j]
    line = lambda head: src[src.index(head):src.index('\n', src.index(head))]
    prog = ('let HEARD = {}; const trackHeard = k => !!HEARD[k]; const trkOf = s => s.trk || "main"; const f5 = v => v.toFixed(5);\n'
            'const STORY = [{id:1},{id:2,trk:"orig"},{id:3,speed:2},{id:4}]; const LO = () => STORY.map((c,i) => ({c, t:i*2, d:2}));\n'
            + line('  const spkOf = EX') + '\n' + line('  const spkOn = EX') + '\n' + line('  const spkSeg = (s, EX)') + '\n' + grab('  function spkReplace(') +
            'const EX = { lanes: [{role:"orig"},{role:"spk",sid:"a"}], aud: {1:1,2:1,3:1,4:1} };\n'
            'const off = spkReplace({}, EX, {main:null}); HEARD = {"spk:a": true}; const on = spkReplace({}, EX, {main:null}), mix = spkReplace({}, EX, {orig:"A", main:"B"}), o = spkReplace({}, EX, {orig:null});\n'
            'process.stdout.write(JSON.stringify([off, on, mix, o]));')
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, 'm.js'); open(p, 'w', encoding='utf-8').write(prog)
        r = subprocess.run([node, p], capture_output=True, text=True, encoding='utf-8')
    J = json.loads(r.stdout) if r.returncode == 0 else None
    cut = '(1-(gte(ld(0),0.00000)*lt(ld(0),2.00000)+gte(ld(0),6.00000)*lt(ld(0),8.00000)))'
    ok(J == [{'main': None}, {'main': cut}, {'orig': 'A', 'main': '(B)*' + cut}, {'orig': None}], '監視器：沒開原樣；開著＝主混音段（不含原音段、變速段）歸零 %r %s' % (J, r.stderr[-300:]))


for fn in (unit, render, monitor):
    try: fn()
    except Exception as e:
        import traceback; traceback.print_exc(); bad.append('%s 例外：%r' % (fn.__name__, e))
if bad:
    print('FAIL（%d）' % len(bad)); [print(' -', b) for b in bad]; sys.exit(1)
print('test_spkreplace.py：全部通過')
