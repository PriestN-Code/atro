# fx3 #24（2026-11-18）：淡入淡出曲線——時間軸畫的（desktop/reel/timeline.js fadeK）＝成片 ffmpeg afade curve= 的音量，
# 舊專案（沒有 *_curve＝線性）濾鏡字串跟改版前一字不差；reel_edit 存檔只收認得的曲線。
# 跑法：python3 -I -X utf8 tests/test_fade_curves.py（要 ffmpeg 在 PATH；沒有就略過 ffmpeg 那段）
import json, os, re, shutil, struct, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_audio, reel_edit  # noqa: E402

bad = []
def ok(c, msg):
    if not c: bad.append(msg)

# 1) 濾鏡字串：線性＝舊版格式；其他曲線加 :curve=
ok(reel_audio.afade('in', 0, 0.5, 'tri') == ',afade=t=in:st=0:d=0.5000', 'clip in tri')
ok(reel_audio.afade('out', 1.23456, 0.5, 'tri') == ',afade=t=out:st=1.2346:d=0.5000', 'clip out tri')
ok(reel_audio.afade('in', 0, 0.3, 'tri', 3) == ',afade=t=in:st=0:d=0.300', 'music in tri')
ok(reel_audio.afade('out', 2, 0.5, 'tri', 3) == ',afade=t=out:st=2.000000:d=0.500', 'music out tri')
ok(reel_audio.afade('in', 0, 0.5, 'qsin').endswith(':curve=qsin'), 'curve appended')
ok(reel_audio.fade_curve({'fade_in_curve': 'hsin'}, 'fade_in') == 'hsin', 'fade_curve read')
ok(reel_audio.fade_curve({'fade_in_curve': 'zzz'}, 'fade_in') == 'tri', 'fade_curve unknown → tri')
ok(reel_audio.fade_curve({}, 'fade_out') == 'tri', 'fade_curve missing → tri')

# 2) 片段原音鏈：有曲線的段帶 curve=，沒有的段不帶
story = [{'fade_in': 0.5, 'fade_in_curve': 'log', 'fade_out': 0.4}, {'gain_db': -3}]
f, cut = reel_audio._voice_chain(story, [(0, 2), (2, 4)], 4 * 48000, 48000, 0, 'v')
ok(cut and 'afade=t=in:st=0:d=0.5000:curve=log' in f and 'afade=t=out:st=1.6000:d=0.4000[sq0]' in f, 'voice chain curves: ' + f[:200])

# 3) reel_edit 清理：認得的留、tri 刪掉（預設）、亂寫的丟掉並警告
w = []
s = {'fade_in': 0.5, 'fade_in_curve': 'exp', 'fade_out': 0.5, 'fade_out_curve': 'tri'}; reel_edit._clean_r7(s, 's1', 3.0, w)
ok(s.get('fade_in_curve') == 'exp' and 'fade_out_curve' not in s and not w, 'clean keep/drop tri %r %r' % (s, w))
s = {'fade_in_curve': 'bogus'}; reel_edit._clean_r7(s, 's2', 3.0, w)
ok('fade_in_curve' not in s and any('fade_in_curve' in x for x in w), 'clean bogus')

# 4) JS fadeK 跟 Python 對照公式一致（從 timeline.js 抽出函式用 node 算）
js = open(os.path.join(ROOT, 'desktop', 'reel', 'timeline.js'), encoding='utf-8').read()
m = re.search(r'  function fadeK\(cv, x\) \{.*?default: return x; \} \}', js, re.S)
ok(bool(m), 'fadeK not found in timeline.js')
def fk(cv, x):
    import math
    x = max(0.0, min(1.0, x))
    if cv == 'log': return 0.0 if x <= 0 else max(0.0, min(1.0, 1 + 0.2 * math.log10(x)))
    if cv == 'exp': return math.exp(-11.512925464970227 * (1 - x))
    if cv == 'hsin': return (1 - math.cos(x * math.pi)) / 2
    if cv == 'qsin': return math.sin(x * math.pi / 2)
    return x
XS = [0.0, 0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0]
node = shutil.which('node')
if m and node:
    out = subprocess.run([node, '-e', m.group(0) + ';console.log(JSON.stringify(%s.map(cv => %s.map(x => fadeK(cv, x)))))' % (json.dumps(list(reel_audio.FADE_CURVES)), json.dumps(XS))], capture_output=True, text=True).stdout
    got = json.loads(out)
    for cv, row in zip(reel_audio.FADE_CURVES, got):
        for x, v in zip(XS, row): ok(abs(v - fk(cv, x)) < 1e-9, 'js fadeK %s %g: %g vs %g' % (cv, x, v, fk(cv, x)))

# 5) ffmpeg afade 實際音量＝同一條公式（淡入看經過比例、淡出看剩下比例）
ff = shutil.which('ffmpeg')
if ff:
    SR = 1000
    for cv in reel_audio.FADE_CURVES:
        for t in ('in', 'out'):
            st = 0 if t == 'in' else 1
            af = reel_audio.afade(t, st, 1, cv).lstrip(',')
            raw = subprocess.run([ff, '-v', 'error', '-f', 'lavfi', '-i', 'aevalsrc=1:s=%d:d=2' % SR, '-af', af, '-f', 'f32le', '-ac', '1', '-'], capture_output=True).stdout
            a = struct.unpack('<%df' % (len(raw) // 4), raw)
            for fr in (0.1, 0.25, 0.5, 0.75, 0.9):
                want = fk(cv, fr if t == 'in' else 1 - fr)
                ok(abs(a[int((st + fr) * SR)] - want) < 0.01, 'ffmpeg %s %s %.2f: %g vs %g' % (cv, t, fr, a[int((st + fr) * SR)], want))
else: print('（沒有 ffmpeg，略過第 5 段）')

print('test_fade_curves:', 'OK' if not bad else 'FAIL'); [print('  -', b) for b in bad]
sys.exit(1 if bad else 0)
