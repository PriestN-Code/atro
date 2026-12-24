"""對時體檢（syncchk，common.sync_check）：拿 ~/Developer/test_media 的分軌片段，人工在某秒刪掉 N 毫秒造「掉樣本」階梯、加極性反轉、加固定延遲 → 全部抓到、
位置誤差 ≤ 20 毫秒；示範講座／小安兩組正常素材 0 誤報。原檔只讀，合成檔寫在暫存資料夾、跑完刪。需要 numpy＋ffmpeg；素材不在這台就略過。"""
import glob, os, shutil, subprocess, sys, tempfile, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(ROOT, 'core'))
import common
M = os.path.expanduser('~/Developer/test_media'); SET3 = os.path.join(M, '示範講座_10min', '音檔'); SET2 = os.path.join(M, '小安預錄_10min', '1991 - 21 Aug 2026')
try: import numpy as np
except ImportError: print('SKIP：這個 Python 沒有 numpy（用 App 的 venv 跑）'); sys.exit(0)
if not (os.path.isdir(SET3) and os.path.isdir(SET2)): print('SKIP：找不到 ~/Developer/test_media 的兩組素材'); sys.exit(0)
FF = common.load_tools().get('ffmpeg') or 'ffmpeg'
fails = []


def ok(cond, what):
    print(('  ✓ ' if cond else '  ✗ ') + what, flush=True)
    if not cond: fails.append(what)


def spec(d, n, main=True):
    sp = [{'name': 'S%d' % (k + 1), 'audio': {'file': f}} for k, f in enumerate(sorted(glob.glob(os.path.join(d, 'Track[1-%d]-*.wav' % n))))]
    return {'podcast': {'main_audio': {'file': os.path.join(d, 'Stereo Mix.wav')} if main else {'auto': True}, 'speakers': sp}}


def check(s):
    log = []; r = common.sync_check(s, os.path.join(tempfile.gettempdir(), 'no_such_project'), FF, log=log.append)
    print('  （%.0f 秒的素材，體檢 %.1f 秒）' % (r['dur_s'], r['took_s']))
    return r, log


NAMES = ['Stereo Mix', 'Track1-Combo 1', 'Track2-Combo 2', 'Track3-Combo 3']
RAW = {n: subprocess.run([FF, '-nostdin', '-v', 'error', '-i', os.path.join(SET3, n + '.wav'), '-f', 's24le', '-c:a', 'pcm_s24le', '-'], capture_output=True, check=True).stdout for n in NAMES}
BPS = lambda n: 6 if n == 'Stereo Mix' else 3                        # 每個樣本框幾個位元組
at = lambda n, sec: int(round(sec * 48000)) * BPS(n)


def invert(b):
    a = np.frombuffer(b, np.uint8).reshape(-1, 3).astype(np.int32); v = a[:, 0] | a[:, 1] << 8 | a[:, 2] << 16
    v = np.where(v >= 1 << 23, v - (1 << 24), v); v = np.clip(-v, -(1 << 23), (1 << 23) - 1) & 0xFFFFFF
    return np.stack([v & 255, v >> 8 & 255, v >> 16 & 255], 1).astype(np.uint8).tobytes()


def case(title, edit, main=True):
    print(title, flush=True)
    d = tempfile.mkdtemp(prefix='syncchk_')
    try:
        data = dict(RAW); edit(data)
        for n, b in data.items():
            with wave.open(os.path.join(d, n + '.wav'), 'wb') as w: w.setnchannels(BPS(n) // 3); w.setsampwidth(3); w.setframerate(48000); w.writeframes(b)
        return check(spec(d, 3, main))
    finally: shutil.rmtree(d, ignore_errors=True)


def cut(data, n, sec, ms): data[n] = data[n][:at(n, sec)] + data[n][at(n, sec + ms / 1000.0):]


def match(r, want, tol_s=0.02, main=True):
    """want＝[(名稱, 秒, 少了幾毫秒)]：一一對上、沒有多的"""
    got = list(r['steps'])
    for name, t, ms in want:
        near = [s for s in got if s['name'] == name and abs(s['t'] - t) <= tol_s and abs(s['lost_ms'] - ms) <= 1.0]
        ok(bool(near), '抓到 %s 在 %.3f 秒少 %d 毫秒（%s）' % (name or '主混音', t, ms, '位置差 %.1f ms、可信度 %s' % ((near[0]['t'] - t) * 1000, near[0]['conf']) if near else '沒抓到：%s' % r['steps']))
        if near: got.remove(near[0])
    ok(not got, '沒有多報的階梯 %s' % got)


# ① 正常素材：0 誤報（有主混音、沒有主混音兩種比法）
for title, d, n in (('示範講座 10 分鐘（3 支麥）', SET3, 3), ('小安預錄 10 分鐘（2 支麥）', SET2, 2)):
    for main in (True, False):
        print('正常：%s・%s' % (title, '對主混音' if main else '沒有主混音'), flush=True)
        r, log = check(spec(d, n, main))
        ok(r['mode'] == ('mix' if main else 'tracks'), '比法 ' + r['mode'])
        ok(r['steps'] == [], '0 個階梯 %s' % r['steps'])
        bad = [(t['name'], t['flags']) for t in r['tracks'] if t['flags']]
        ok(not bad and not [x for x in log if x.startswith('⚠')], '沒有任何警告 %s' % bad)
        if main:
            sp = [t for t in r['tracks'] if t['speaker']]
            ok(len(sp) == n and all(t['lag_samples'] is not None and 6 <= t['lag_samples'] <= 10 and t['polarity'] == 1 for t in sp), '主混音固定晚約 8 個樣本、極性相同 %s' % [(t['lag_samples'], t['polarity']) for t in sp])

# ② 掉樣本階梯（9/18 型：同一刻兩軌各掉 341、61 毫秒；另一軌在別的時間掉 25）
def e2(d): cut(d, NAMES[1], 303.3, 341); cut(d, NAMES[2], 303.3, 61); cut(d, NAMES[3], 150.7, 25)
r, log = case('階梯：同一刻兩軌掉樣本＋另一軌掉 25 毫秒', e2)
match(r, [('S1', 303.3, 341), ('S2', 303.3, 61), ('S3', 150.7, 25)])
ok(all(s['matches_length'] and s['conf'] == 'high' for s in r['steps']), '跟樣本數短少對得上、可信度高')
ok(len([x for x in log if x.startswith('⚠')]) == 3, '三行警告 %s' % log)

def e3(d): cut(d, NAMES[1], 461.534, 10); cut(d, NAMES[2], 458.088, 100); cut(d, NAMES[3], 83.752, 500)
r, _ = case('階梯：10／100／500 毫秒（含別人講話時）', e3)
match(r, [('S1', 461.534, 10), ('S2', 458.088, 100), ('S3', 83.752, 500)])

# ③ 主混音自己掉樣本：算在主混音頭上，不是三支麥
def e4(d): cut(d, NAMES[0], 240.25, 120)
r, _ = case('階梯：主混音掉 120 毫秒', e4)
match(r, [('', 240.25, 120)])
ok(all(s['main'] for s in r['steps']), '算在主混音')

# ④ 極性反轉＋固定延遲＋結尾少一段
def e5(d):
    d[NAMES[2]] = invert(d[NAMES[2]])
    d[NAMES[3]] = bytes(at(NAMES[3], 0.025)) + d[NAMES[3]][:-at(NAMES[3], 0.025)]
    d[NAMES[1]] = d[NAMES[1]][:-at(NAMES[1], 0.5)]
r, log = case('S2 極性反轉、S3 固定晚 25 毫秒、S1 結尾少 0.5 秒', e5)
T = {t['name']: t for t in r['tracks'] if t['speaker']}
ok(T['S2']['flags'] == ['polarity'] and T['S2']['polarity'] == -1, '抓到極性相反 %s' % T['S2'])
ok(T['S3']['flags'] == ['delay'] and abs(T['S3']['lag_samples'] - (8 - 1200)) <= 2, '抓到固定延遲（%s 樣本）' % T['S3']['lag_samples'])
ok(T['S1']['flags'] == ['length'] and abs(T['S1']['diff_ms'] + 500) < 1, '抓到長度短少 %s' % T['S1']['diff_ms'])
ok(r['steps'] == [], '固定延遲不會被當成階梯 %s' % r['steps'])

# ⑤ 沒有主混音：靠串音找階梯（時間精度較差，只要求抓到、±1 秒、不亂報）
def e6(d): cut(d, NAMES[2], 393.203, 341); cut(d, NAMES[3], 405.221, 100)
r, _ = case('沒有主混音：兩軌掉樣本', e6, main=False)
match(r, [('S2', 393.203, 341), ('S3', 405.221, 100)], tol_s=1.0)

# ⑥ 快取：聲音檔沒換就沿用上次的結果
print('快取', flush=True)
d = tempfile.mkdtemp(prefix='syncchk_proj_')
try:
    s = spec(SET3, 1); a = common.sync_check_run(s, d, FF); m = os.path.getmtime(os.path.join(d, 'talk', 'sync_check.json')); b = common.sync_check_run(s, d, FF)
    ok(a['sig'] == b['sig'] and os.path.getmtime(os.path.join(d, 'talk', 'sync_check.json')) == m, '第二次沒有重算、沒有重寫')
finally: shutil.rmtree(d, ignore_errors=True)

if fails: print('✗ 對時體檢 %d 項失敗' % len(fails)); sys.exit(1)
print('✓ 對時體檢全部通過')
