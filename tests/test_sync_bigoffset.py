"""syncfix（2026-12-22）：對時落差大／同一台中途重開／左右聲道分開收音。需要 ffmpeg＋numpy（App 的 venv）。
python -I -X utf8 tests/test_sync_bigoffset.py            （全部）
python -I -X utf8 tests/test_sync_bigoffset.py --bench    （印每個情境的結果表；SYNC_CORE=<別版的 core> 可拿舊版來比）
假素材全用程式合成：兩人隨機輪流講話的一整場（「世界時間」），錄音機與每台相機各自從不同時間開錄；相機＝現場音（殘響＋底噪）或左右各一支麥。
真值：相機時間 = 錄音機時間 + 偏移 → 偏移 = 錄音機開錄時刻 − 相機開錄時刻。"""
import datetime, json, os, shutil, subprocess, sys, tempfile, time, unittest, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
try: import numpy as np
except ImportError: raise unittest.SkipTest('需要 numpy（App 的 venv）')
import common as C
CORE = os.environ.get('SYNC_CORE') or os.path.join(ROOT, 'core')
FF = C.load_tools().get('ffmpeg', 'ffmpeg'); PY = sys.executable; SR = 16000
DEMO = json.load(open(os.path.join(ROOT, 'tests', 'fixtures', 'demo_podcast', 'project.json'), encoding='utf-8'))
T0 = datetime.datetime(2026, 12, 20, 6, 0, 0)                         # 世界時間 0 秒


def talk(dur, seed):
    """兩個人隨機輪流講話（偶爾重疊）。回 [A, B]（float32，SR）。"""
    rng = np.random.default_rng(seed); n = int(dur * SR); out = [np.zeros(n, np.float32) for _ in range(2)]; t = 0.5; who = 0
    while t < dur:
        L = float(rng.uniform(1.5, 14)); x = t
        while x < min(t + L, dur):
            s = float(rng.uniform(0.1, 0.32)); i0, i1 = int(x * SR), min(n, int((x + s) * SR)); k = i1 - i0
            if k < 100: break
            f = (120, 210)[who] * (1 + 0.1 * np.sin(np.linspace(0, float(rng.uniform(1, 6)), k))); ph = np.cumsum(f) / SR
            out[who][i0:i1] += ((2 * (ph % 1) - 1) * np.sin(np.linspace(0, np.pi, k)) ** 0.6 * float(rng.uniform(0.25, 1)) * 0.3).astype(np.float32)
            x += s + float(rng.uniform(0.02, 0.14)) + (float(rng.uniform(0.2, 0.9)) if rng.random() < 0.12 else 0)
        t = x + float(rng.uniform(-0.6, 1.4)); who = 1 - who if rng.random() < 0.8 else who
        t = max(t, 0)
    return out


def reverb(x, rt=0.45, seed=3):
    k = int(rt * SR); h = np.random.default_rng(seed).normal(0, 1, k) * np.exp(-6.9 * np.arange(k) / k); h[0] = 6; h /= np.sqrt((h * h).sum())
    m = 1 << int(np.ceil(np.log2(len(x) + k))); return np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(h, m), m)[:len(x)].astype(np.float32)


class Scene:
    """一場錄影。cut(kind, a, b)＝某種收音在世界時間 a～b 秒錄到的聲音（回聲道清單）。"""
    def __init__(self, dur, seed=1):
        self.dur = dur; A, B = talk(dur, seed); self.src = {'A': A, 'B': B}; rng = np.random.default_rng(seed + 9); no = lambda db, s: rng.normal(0, 10 ** (db / 20), len(s)).astype(np.float32)
        wet = reverb(A + B); g = 10 ** (-18 / 20)
        self.src.update(micA=A + g * B + no(-62, A), micB=B + g * A + no(-62, A), mix=0.7 * (A + B) + no(-60, A), room=0.35 * wet + no(-38, A),
                        lavA=0.6 * A + 0.05 * wet + no(-55, A), lavB=0.6 * B + 0.05 * wet + no(-55, A), quiet=no(-75, A), hum=(0.25 * np.sin(2 * np.pi * 100 * np.arange(len(A)) / SR)).astype(np.float32) * (1 + 0.5 * np.sign(np.sin(np.arange(len(A)) / SR * 1.7))).astype(np.float32),
                        clean_A=A + no(-65, A), clean_B=B + no(-65, A))

    def write(self, path, chans, a, b, ppm=0.0, ctime=None):
        """chans＝聲道清單（src 的名字）；a～b＝世界秒；ppm＝這台的時鐘快幾 ppm；ctime＝拍攝時間（None＝不寫）。.wav 或影片。"""
        i0, i1 = int(a * SR), int(b * SR); xs = [self.src[c][i0:i1] for c in chans]
        if ppm: k = np.arange(int(len(xs[0]) * (1 + ppm * 1e-6))) / (1 + ppm * 1e-6); xs = [np.interp(k, np.arange(len(x)), x) for x in xs]
        y = (np.clip(np.stack(xs, 1), -1, 1) * 32767).astype('<i2'); w = path if path.endswith('.wav') else path + '.tmp.wav'
        with wave.open(w, 'wb') as f: f.setnchannels(len(chans)); f.setsampwidth(2); f.setframerate(SR); f.writeframes(y.tobytes())
        if w == path: return
        subprocess.run([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=64x36:r=24', '-i', w, '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '96k', '-shortest']
                       + (['-metadata', 'creation_time=' + ctime.strftime('%Y-%m-%dT%H:%M:%S.000000Z')] if ctime else []) + [path], check=True, capture_output=True); os.remove(w)


def project(tmp, md, name, speakers, wide='', more=(), main=None, cameras=()):
    p = os.path.join(tmp, name); os.makedirs(os.path.join(p, 'talk'), exist_ok=True); s = json.loads(json.dumps(DEMO)); s['media'] = {'dir': md, 'glob': '*.mp4'}; s['mode'] = '訪談'
    s['podcast'] = {'speakers': speakers, 'wide': {'camera': wide, 'offset_s': 0.0}, 'cameras': list(cameras) + [{'file': f, 'offset_s': None, 'role': 'more', 'of': of} for f, of in more],
                    'main_audio': {'file': main} if main else {'file': '', 'auto': True, 'automix': {'strength': '標準'}}}
    s.setdefault('audio', {})['target_lufs'] = -24; C.save_json(os.path.join(p, 'project.json'), s, ensure_ascii=False, indent=1)
    C.save_json(os.path.join(p, 'logic.json'), {'params': {}, 'modules': {}, 'stages': {}, 'features': {}}, ensure_ascii=False, indent=1); return p


def sync(p):
    t = time.time(); r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(CORE, 'av_sync.py'), '--project', p, '--write'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    try: res = C.load_json(os.path.join(p, 'talk', 'av_sync.json'))
    except Exception: res = {}
    return r, res, time.time() - t


# ---- 情境：每個回 (專案, {av_sync 的鍵: 真正的偏移秒}) ----
class Lab:
    def __init__(self, tmp, dur=2400.0, seed=1): self.tmp = tmp; self.sc = Scene(dur, seed); self.n = 0

    def go(self, name, rec, cams, main='mix', spk=('micA', 'micB'), rec_stereo=False, spans=None, norec=False, mainf=None, src=None):
        """rec＝(起, 迄)；cams＝[(名字, 鍵, 聲道, 起, 迄, 拍攝時間差秒或 None)]；鍵＝A｜B｜wide｜more:<主檔名字>。spans＝{收音: (起, 迄)}：各支麥分開錄"""
        md = os.path.join(self.tmp, name + '_m'); os.makedirs(md, exist_ok=True); truth = {}; sps = [{'name': 'A', 'camera': ''}, {'name': 'B', 'camera': ''}]; wide = ''; more = []; extra = []
        W = lambda f, ch, a, b, **k: (os.makedirs(os.path.dirname(os.path.join(md, f)), exist_ok=True), self.sc.write(os.path.join(md, f), ch, a, b, **k))
        if norec: main = None
        elif rec_stereo:
            W('rec.wav', ['clean_A', 'clean_B'], *rec)
            for i, s in enumerate(sps): s['audio'] = {'file': os.path.join(md, 'rec.wav'), 'channel': i}
        else:
            for s, m in zip(sps, spk): W(m + '.wav', [m], *(spans or {}).get(m, rec)); s['audio'] = {'file': os.path.join(md, m + '.wav')}
        mp = None
        if main: mp = os.path.join(md, 'main.wav'); W('main.wav', [main], *(spans or {}).get('main', rec))
        r0 = rec[0] if not spans or main else min(v[0] for v in spans.values())
        for f, key, ch, a, b, ct, *ppm in cams:
            W(f, ch, a, b, ctime=None if ct is None else T0 + datetime.timedelta(seconds=a + ct), ppm=ppm[0] if ppm else 0.0)
            if key == 'wide': wide = f
            elif key.startswith('more:'): more.append((f, key[5:])); key = '續錄 ' + os.path.basename(f); key = '續錄 ' + f if key in truth else key
            elif key.startswith('free:'): extra.append({'file': f, 'offset_s': None}); continue
            else: next(s for s in sps if s['name'] == key)['camera'] = f
            truth[key] = r0 - a
        world = {f: (a, b) for f, _k, _c, a, b, *_ in cams}
        if norec:                                                                    # 收音來源＝相機檔的聲道；真值只看各檔彼此（world_err）
            for s in sps: f, ch = src[s['name']]; s['audio'] = dict({'file': os.path.join(md, f)}, **({'channel': ch} if ch is not None else {}))
            mp = os.path.join(md, mainf); truth = None
        return project(self.tmp, md, name, sps, wide, more, mp, extra), truth, world


R3, R2 = ['room', 'room'], ['lavA', 'lavB']
def cases():
    """{名字: kwargs}。世界 0～2400 秒；錄音機一般從 300 開錄。"""
    c = {}
    for d in (-1200, -300, -90, 0.7, 90, 300, 1200):                                       # 正＝相機晚開
        r = (1210, 2390) if d < 0 else (5, 2390); c['a 相機%s%g 秒' % ('晚' if d > 0 else '早', abs(d))] = dict(rec=r, cams=[('cam.mp4', 'wide', R3, r[0] + d, 2380, 0)])
    seg = lambda ct: [('C0001.mp4', 'wide', R3, 310, 800, 0 if ct is not None else None), ('C0002.mp4', 'more:C0001.mp4', R3, 830, 1300, ct), ('C0003.mp4', 'more:C0001.mp4', R3, 1600, 2100, ct)]
    c['b 重開 時間正確'] = dict(rec=(300, 2390), cams=seg(0)); c['b 重開 錯一小時'] = dict(rec=(300, 2390), cams=seg(3600)); c['b 重開 沒有時間'] = dict(rec=(300, 2390), cams=seg(None))
    c['b 重開 主檔也差5分'] = dict(rec=(5, 2390), cams=seg(0))
    c['c 相機LR兩人'] = dict(rec=(300, 2390), cams=[('cam.mp4', 'wide', R2, 310, 2300, 0)])
    c['c 相機L麥R靜音'] = dict(rec=(300, 2390), cams=[('cam.mp4', 'wide', ['lavA', 'quiet'], 310, 2300, 0)])
    c['c 相機L麥R嗡聲'] = dict(rec=(300, 2390), cams=[('cam.mp4', 'wide', ['lavA', 'hum'], 310, 2300, 0)])
    c['c 相機L麥R靜音 晚5分'] = dict(rec=(300, 2390), cams=[('cam.mp4', 'wide', ['lavB', 'quiet'], 600, 2300, 0)])
    c['c 錄音機LR各一人'] = dict(rec=(300, 2390), rec_stereo=True, main=None, cams=[('cam.mp4', 'wide', R3, 310, 2300, 0)])
    c['c 兩支麥分開錄 差4分'] = dict(rec=(300, 2390), main=None, spans={'micA': (300, 2390), 'micB': (540, 2350)}, cams=[('cam.mp4', 'wide', R3, 310, 2300, 0)])
    c['c 主混音比分軌早4分'] = dict(rec=(300, 2390), spans={'micA': (300, 2390), 'micB': (300, 2390), 'main': (60, 2390)}, cams=[('cam.mp4', 'wide', R3, 310, 2300, 0)])
    c['d 三台混合'] = dict(rec=(5, 2390), rec_stereo=True, main=None, cams=[
        ('w/C0001.mp4', 'wide', R3, 305, 900, 0), ('w/C0002.mp4', 'more:w/C0001.mp4', R3, 1020, 2300, 3600),
        ('a/C0001.mp4', 'A', ['lavA', 'quiet'], 95, 700, 0), ('a/C0002.mp4', 'more:a/C0001.mp4', ['lavA', 'quiet'], 1000, 1400, None), ('a/C0003.mp4', 'more:a/C0001.mp4', ['lavA', 'quiet'], 1500, 2350, None),
        ('b/C0001.mp4', 'B', ['hum', 'lavB'], 1205, 2380, 0, 35.0)])
    seg18 = lambda ct: [('W0001.mp4', 'wide', R3, 20, 700, 0), ('W0002.mp4', 'more:W0001.mp4', R3, 718, 1500, ct)]
    c['b 停錄18秒 接進整串 別台一直錄'] = dict(rec=(0, 0), norec=True, mainf='W0001.mp4', cams=seg18(0) + [('B.mp4', 'B', R3, 60, 1480, 0)], src={'A': ('B.mp4', None), 'B': ('B.mp4', None)})
    # e：作者那位使用者的配置——3 機 × 2 檔、沒有錄音機、來賓分軌＝相機 L／R、全景機頂麥（影片檔，自己也有續錄）當總混音；空檔 18／41／27 秒、偏移 0～133 秒
    E = lambda ct: [('w/W0001.mp4', 'wide', R3, 100, 800, 0), ('w/W0002.mp4', 'more:w/W0001.mp4', R3, 818, 1700, ct),
                    ('a/A0001.mp4', 'A', R2, 233, 790, 0), ('a/A0002.mp4', 'more:a/A0001.mp4', R2, 831, 1690, ct),
                    ('b/B0001.mp4', 'B', R3, 171, 795, 0), ('b/B0002.mp4', 'more:b/B0001.mp4', R3, 822, 1650, ct)]
    LR = {'A': ('a/A0001.mp4', 0), 'B': ('a/A0001.mp4', 1)}
    c['e 三機兩檔 都停過'] = dict(rec=(0, 0), norec=True, mainf='w/W0001.mp4', cams=E(0), src=LR)
    c['e 三機兩檔 時間錯'] = dict(rec=(0, 0), norec=True, mainf='w/W0001.mp4', cams=E(3600), src=LR)
    c['e 三機兩檔 沒時間'] = dict(rec=(0, 0), norec=True, mainf='w/W0001.mp4', cams=E(None), src=LR)
    lap = E(0); lap[4] = ('b/B0001.mp4', 'B', R3, 171, 900, 0); lap[5] = ('b/B0002.mp4', 'more:b/B0001.mp4', R3, 960, 1650, 0)
    c['e 三機兩檔 有一台撐過去'] = dict(rec=(0, 0), norec=True, mainf='w/W0001.mp4', cams=lap, src=LR)
    two = [list(x) for x in E(0)]; two[2][2] = two[3][2] = ['lavA', 'quiet']; two[4][2] = two[5][2] = ['lavB', 'quiet']
    c['e2 來賓各在不同相機'] = dict(rec=(0, 0), norec=True, mainf='w/W0001.mp4', cams=[tuple(x) for x in two], src={'A': ('a/A0001.mp4', 0), 'B': ('b/B0001.mp4', 0)})
    return c


def world_err(p, world):
    """不靠「錄音機時間」的檢查：主混音（main_audio）上隨便一點，照專案偏移換到每支影片，應該是同一個世界時刻。
    world＝{檔: (世界起, 迄)}。回 {檔: (最大誤差秒)}：以全景主檔為準、逐段（停錄全停的空檔被接掉時各段各自比）。也驗分軌與主混音。"""
    P = C.load_json(os.path.join(p, 'project.json')); pc = P['podcast']; out = {}; W0 = pc['wide']['camera']; ws = [W0] + [c['file'] for c in pc['cameras'] if c.get('of') == W0]
    for f, (a, b) in world.items():
        o, ppm = C.cam_sync(pc, f); best = None
        for w in ws:
            a2, b2 = world[w]; lo, hi = max(a, a2), min(b, b2)
            if hi - lo < 5: continue
            ow = C.cam_sync(pc, w)[0]
            e = (o - ow) - (a2 - a); best = e if best is None or abs(e) > abs(best) else best
        out[f] = best
    joins = {j['file']: j for j in pc.get('cam_joins') or []}
    for s in pc['speakers']:                                                        # 分軌（對齊後）與這支相機的畫面：同一段聲音
        a = s['audio']; j = joins.get(a['file'])
        if not j: continue
        for f, st in zip(j['parts'], j['starts']):                                  # 錄音機秒 t → 分軌檔 t＋offset；相機檔 t＋cam_offset → 差應＝段落開頭
            e = (float(a.get('offset_s') or 0) - st) - C.cam_sync(pc, f)[0]; k = '分軌 %s@%s' % (s['name'], os.path.basename(f)); out[k] = e
    mj = joins.get(pc['main_audio'].get('file'))
    if mj:
        for f, st in zip(mj['parts'], mj['starts']): out['總混音@' + os.path.basename(f)] = (float(pc['main_audio'].get('offset_s') or 0) - st) - C.cam_sync(pc, f)[0]
    return out


def bench():
    """全部情境（2400 秒的場）同時跑幾個：SYNC_ONLY＝名字含這幾個字的才跑、SYNC_JOBS＝同時幾個、SYNC_TMP＝留下專案的資料夾、SYNC_V＝印 log。"""
    from concurrent.futures import ThreadPoolExecutor
    tmp = os.environ.get('SYNC_TMP') or tempfile.mkdtemp(prefix='syncbig_'); L = Lab(tmp); only = os.environ.get('SYNC_ONLY', '')
    def one(it):
        name, kw = it; p, truth, world = L.go(name.replace(' ', '_'), **kw); r, res, dt = sync(p); need = list(res.get('sync_unsure') or {}); out = []
        if truth is None:
            for k, e in (world_err(p, world).items() if r.returncode == 0 else ()): out.append('%s %s' % (k, '無重疊' if e is None else '%sΔ%+.2f' % ('' if abs(e) <= 0.06 else '✗', e)))
        for k, t in (truth or {}).items():
            q = res.get(k) or {}; dr = q.get('drift') or {}; o = dr['offset_s'] if dr.get('apply') else q.get('offset_s')
            out.append('%s 真%+.2f 量%s 相關%s %s' % (k, t, '—' if o is None else '%+.2f' % o, q.get('corr'), '需決定' if not q.get('reliable') else 'OK' if abs(o - t) <= 0.06 else '✗錯卻當可靠'))
        s = '%-22s 結束碼%d %.1fs｜%s%s' % (name, r.returncode, dt, '；'.join(out), '｜待確認=' + ','.join(need) if need else '')
        print(s + (r.stdout[-600:] + r.stderr[-1500:] if r.returncode not in (0, 3) else r.stdout if os.environ.get('SYNC_V') else ''), flush=True)
    print('core＝%s' % CORE)
    with ThreadPoolExecutor(int(os.environ.get('SYNC_JOBS', 3))) as ex: list(ex.map(one, [(k, v) for k, v in cases().items() if only in k]))
    if not os.environ.get('SYNC_TMP'): shutil.rmtree(tmp, True)


class Synth(unittest.TestCase):
    """短的場（560 秒）跑整支 av_sync --write，看寫進 project.json 的結果。"""
    @classmethod
    def setUpClass(cls): cls.tmp = tempfile.mkdtemp(prefix='syncbig_'); cls.L = Lab(cls.tmp, 560.0, 4)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def ok(self, name, **kw):
        p, truth, world = self.L.go(name, **kw); r, res, _ = sync(p); self.assertEqual(r.returncode, 0, r.stdout[-2500:] + r.stderr[-1500:])
        for k, t in (truth or {}).items():
            q = res[k]; dr = q.get('drift') or {}; self.assertAlmostEqual(dr['offset_s'] if dr.get('apply') else q['offset_s'], t, delta=0.06, msg=k)
        if truth is None:
            for k, e in world_err(p, world).items(): self.assertIsNotNone(e, k); self.assertAlmostEqual(e, 0.0, delta=0.06, msg=k)
        return p, res, r

    def test_small_offset_unchanged(self):
        """落差小：照原本的量法，不走整條找"""
        _p, res, r = self.ok('small', rec=(5, 550), cams=[('cam.mp4', 'wide', R3, 5.7, 540, 0)]); self.assertNotIn('method', res['wide']); self.assertNotIn('整條找到', r.stdout)

    def test_camera_far_later(self): self.ok('late', rec=(5, 550), cams=[('cam.mp4', 'wide', R3, 305, 540, 0)])

    def test_camera_far_earlier_and_free_closeup(self):
        """相機早開 5 分鐘；另一台沒指定給人的特寫機差 100 秒也先量好（機位判斷自己只找 ±60 秒）"""
        p, _res, _r = self.ok('early', rec=(305, 550), cams=[('cam.mp4', 'wide', R3, 5, 540, 0), ('free.mp4', 'free:', R3, 205, 545, 0)])
        c = next(c for c in C.load_json(os.path.join(p, 'project.json'))['podcast']['cameras'] if c['file'] == 'free.mp4'); self.assertAlmostEqual(c['offset_s'], 100.0, delta=0.06)

    def test_restart_same_names_wrong_clock(self):
        """兩台相機各有同名的續錄檔；拍攝時間一台錯一小時、一台沒有；主檔自己也差 100 秒；B 機快 35 ppm、一邊是嗡聲"""
        p, _res, _r = self.ok('restart', rec=(5, 550), cams=[('a/C1.mp4', 'A', R3, 105, 230, 0), ('a/C2.mp4', 'more:a/C1.mp4', R3, 260, 540, 3600), ('b/C1.mp4', 'B', ['hum', 'lavB'], 20, 240, None, 35.0), ('b/C2.mp4', 'more:b/C1.mp4', ['hum', 'lavB'], 330, 545, None, 35.0)])
        cs = {c['file']: c['offset_s'] for c in C.load_json(os.path.join(p, 'project.json'))['podcast']['cameras']}; self.assertAlmostEqual(cs['a/C2.mp4'], -255.0, delta=0.06); self.assertAlmostEqual(cs['b/C2.mp4'], -325.0, delta=0.06)

    def tmap(self, p): return C.load_json(os.path.join(p, 'talk', 'time_map.json'))

    def unsure(self, p): pc = C.load_json(os.path.join(p, 'project.json'))['podcast']; return pc.get('sync_unsure') or {}, pc

    def goes_on(self, name, bad=(), **kw):
        """跑一次：不停（結束碼 0）、其他檔照樣對準。bad＝預期對不上的鍵。回 (專案, 待確認, podcast, av_sync 結果, 真值)"""
        p, truth, _w = self.L.go(name, **kw); r, res, _ = sync(p); self.assertEqual(r.returncode, 0, r.stdout[-2500:] + r.stderr[-1500:]); u, pc = self.unsure(p)
        for k, t in truth.items():
            if k in bad: continue
            q = res[k]; dr = q.get('drift') or {}; self.assertAlmostEqual(dr['offset_s'] if dr.get('apply') else q['offset_s'], t, delta=0.06, msg=k)
        self.assertEqual(sorted(u), sorted(bad), r.stdout[-2500:]); return p, u, pc, res, truth

    def test_no_overlap_goes_on(self):
        """跟誰都沒有重疊的相機：不停，照後備順序排、標 guess"""
        _p, u, pc, _r, _t = self.goes_on('none', bad=['wide'], rec=(5, 300), cams=[('cam.mp4', 'wide', R3, 310, 540, 0), ('a.mp4', 'A', R3, 20, 290, 0)])
        self.assertEqual((u['wide']['why'], u['wide']['by'], u['wide']['level'], u['wide']['file']), ('no_overlap', 'clock_cross', 'low', 'cam.mp4')); self.assertIsInstance(u['wide']['candidates'], list)
        self.assertEqual(pc['wide']['sync_src'], 'guess'); self.assertAlmostEqual(pc['wide']['offset_s'], -295.0, delta=1.1); self.assertTrue(C.cam_unsure(pc, 'cam.mp4')); self.assertFalse(C.cam_unsure(pc, 'a.mp4'))      # 錄音機 295 秒停：空白不留，接在結尾

    def test_silent_segment_uses_own_clock(self):
        """續錄檔沒收到聲音：照同一台自己的拍攝時間差排"""
        _p, u, pc, _r, t = self.goes_on('silent', bad=['續錄 W2.mp4'], rec=(5, 550), cams=[('W1.mp4', 'wide', R3, 10, 260, 7200), ('W2.mp4', 'more:W1.mp4', ['quiet', 'quiet'], 300, 540, 7200)])
        x = u['續錄 W2.mp4']; self.assertEqual((x['by'], x['level'], x['why']), ('clock_same', 'low', 'silent')); self.assertAlmostEqual(x['offset_s'], t['續錄 W2.mp4'], delta=1.1)
        c = next(c for c in pc['cameras'] if c['file'] == 'W2.mp4'); self.assertEqual((c['sync_src'], c['offset_s']), ('guess', x['offset_s']))

    def test_broken_files_do_not_stop(self):
        """截斷的影片、0 位元組的影片、壞掉的麥克風：標讀不了，其他照對；讀不了的檔偏移不動"""
        kw = dict(rec=(5, 300), cams=[('w.mp4', 'wide', R3, 20, 290, 0), ('a.mp4', 'A', R3, 12, 290, 0), ('b.mp4', 'B', R3, 30, 290, 0)]); p, truth, _w = self.L.go('broken', **kw); md = os.path.join(self.tmp, 'broken_m')
        open(os.path.join(md, 'a.mp4'), 'wb').close(); b = os.path.join(md, 'b.mp4'); n = os.path.getsize(b); f = open(b, 'r+b'); f.truncate(n // 3); f.close()
        f = open(os.path.join(md, 'micB.wav'), 'wb'); f.write(b'RIFF'); f.close()
        r, res, _ = sync(p); self.assertEqual(r.returncode, 0, r.stdout[-2500:] + r.stderr[-1500:]); u, pc = self.unsure(p); self.assertEqual({k: v['why'] for k, v in u.items()}, {'A': 'unreadable', 'B': 'unreadable', 'src:B': 'unreadable'})
        self.assertAlmostEqual(res['wide']['offset_s'], truth['wide'], delta=0.06); self.assertEqual(pc['speakers'][0]['camera_offset_s'], 0.0) if 'camera_offset_s' in pc['speakers'][0] else None
        self.assertTrue(C.cam_unsure(pc, 'a.mp4') and C.cam_unsure(pc, 'b.mp4')); self.assertFalse(C.cam_unsure(pc, 'w.mp4'))

    def test_clock_conflict_follows_sound(self):
        """拍攝時間差兩小時，聲音量得到：聽聲音的，標黃請看一眼；按「位置是對的」後就不再問"""
        p, u, pc, _r, t = self.goes_on('conflict', bad=['續錄 W2.mp4'], rec=(5, 550), cams=[('W1.mp4', 'wide', R3, 10, 200, 0), ('W2.mp4', 'more:W1.mp4', R3, 300, 540, 7200)])
        x = u['續錄 W2.mp4']; self.assertEqual((x['level'], x['by'], x['why']), ('mid', 'audio', 'clock_conflict')); self.assertAlmostEqual(x['offset_s'], t['續錄 W2.mp4'], delta=0.06); self.assertFalse(C.cam_unsure(pc, 'W2.mp4'))
        pj = os.path.join(p, 'project.json'); P = C.load_json(pj); P['podcast']['sync_fix'] = {'續錄 W2.mp4': {'mode': 'accept', 'offset_s': x['offset_s']}}; C.save_json(pj, P); r, _res, _ = sync(p); self.assertEqual(r.returncode, 0); self.assertEqual(self.unsure(p)[0], {})

    def test_clock_reset_no_day_count(self):
        """相機時鐘歸零：照樣聽聲音，但原因改說時鐘不可信——差幾千天、或日期早於 2010（同一台只差兩小時也算）"""
        old = -9847 * 86400
        for name, ct in (('reset_gap', (0, old)), ('reset_old', (old, old + 7200))):
            with self.subTest(name):
                _p, u, _pc, _r, t = self.goes_on(name, bad=['續錄 W2.mp4'], rec=(5, 550), cams=[('W1.mp4', 'wide', R3, 10, 200, ct[0]), ('W2.mp4', 'more:W1.mp4', R3, 300, 540, ct[1])])
                x = u['續錄 W2.mp4']; self.assertEqual((x['level'], x['by'], x['why']), ('mid', 'audio', 'clock_reset')); self.assertAlmostEqual(x['offset_s'], t['續錄 W2.mp4'], delta=0.06)

    def test_gap_300s_still_measured(self):
        """回歸鎖：同一台停 300 秒再錄、別台一直錄 → 聲音接進整串、空檔準"""
        cams = [('W1.mp4', 'wide', R3, 10, 120, 0), ('W2.mp4', 'more:W1.mp4', R3, 420, 540, 0), ('B.mp4', 'B', R3, 20, 545, 0)]; self.gap('g300', 300.0, 0, cams)

    def gap(self, name, want, err, cams):
        p, _t, w = self.L.go(name, rec=(0, 0), norec=True, mainf='W1.mp4', cams=cams, src={'A': ('B.mp4', None), 'B': ('B.mp4', None)}); r, _res, _ = sync(p); self.assertEqual(r.returncode, 0, r.stdout[-2500:] + r.stderr[-1500:])
        u, pc = self.unsure(p); self.assertAlmostEqual(pc['cam_joins'][0]['gaps'][0], want, delta=0.06)
        for k, e in world_err(p, w).items(): self.assertTrue(e is None or abs(e) <= 0.06, (k, e))
        return u

    def test_map_main_offset(self):
        """舊專案重跑對齊：主混音偏移變了 → talk/time_map.json 一段；再跑一次沒變 → 空的"""
        kw = dict(rec=(5, 550), spans={'micA': (5, 550), 'micB': (5, 550), 'main': (245, 550)}, cams=[('cam.mp4', 'wide', R3, 255, 540, 0)]); p, _t, _w = self.L.go('moved', **kw); T_ = os.path.join(p, 'talk')
        C.save_json(os.path.join(T_, 'transcript_mix.json'), []); lp = os.path.join(p, 'logic.json'); lg = C.load_json(lp); lg['stale_from'] = 'sync'; C.save_json(lp, lg)
        r, res, _ = sync(p); self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:]); g, = self.tmap(p)['segs']
        self.assertEqual(g['t0'], 0.0); self.assertAlmostEqual(g['shift'], -res['main_audio']['offset_s'], delta=0.001); self.assertAlmostEqual(g['shift'], 240.0, delta=0.06)
        self.assertEqual(C.load_json(os.path.join(T_, 'transcript_mix.json')), []); self.assertFalse(os.path.exists(os.path.join(T_, 'transcript_extend.json')))      # 只輸出對映，不動逐字稿、不標重聽
        r, res, _ = sync(p); self.assertEqual(r.returncode, 0); self.assertEqual(self.tmap(p), {'segs': []})

    def test_map_seam(self):
        """舊版把停錄空檔接成 0 秒：重跑後空檔量出來 → 接縫前不動、接縫後往後移；同一個世界時刻換算要對"""
        lap = self.e_cams()[:2] + [('b/B.mp4', 'B', R3, 30, 520, 0)]; p, _t, w = self.L.go('seam', rec=(0, 0), norec=True, mainf='w/W1.mp4', cams=lap, src={'A': ('b/B.mp4', None), 'B': ('b/B.mp4', None)})
        T_ = os.path.join(p, 'talk'); r, _res, _ = sync(p); self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:]); pj = os.path.join(p, 'project.json'); P = C.load_json(pj)      # 先正常跑一次，再把專案改回「舊版接成 0 秒」的樣子
        j = P['podcast']['cam_joins'][0]; self.assertAlmostEqual(j['gaps'][0], 18.0, delta=0.06); d = j['starts'][1] - j['gaps'][0]; good = j['starts'][1]; j['starts'] = [0.0, d]; j['gaps'] = [0.0]; C.save_json(pj, P); C.save_json(os.path.join(T_, 'transcript_mix.json'), [])
        r, _res, _ = sync(p); self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:]); a, b = self.tmap(p)['segs']
        off = C.load_json(pj)['podcast']['main_audio'].get('offset_s') or 0; self.assertEqual(a, {'t0': 0.0, 'shift': 0.0}); self.assertAlmostEqual(b['t0'], d - off, delta=0.01); self.assertAlmostEqual(b['shift'], good - d, delta=0.001)
        self.assertFalse(os.path.exists(os.path.join(T_, 'transcript_extend.json')))

    @unittest.skipUnless(C.am_available(), '略過：沒有自動混音引擎')
    def test_map_impossible_falls_back(self):
        """自動混音、兩支麥移動的量不一樣（合成的聲音變了）→ 對映空的、寫原因"""
        p, _t, _w = self.L.go('nomap', rec=(5, 550), main=None, spans={'micA': (5, 550), 'micB': (245, 548)}, cams=[('cam.mp4', 'wide', R3, 15, 540, 0)]); T_ = os.path.join(p, 'talk'); C.save_json(os.path.join(T_, 'transcript_mix.json'), [])
        r, _res, _ = sync(p); self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:]); m = self.tmap(p); self.assertEqual(m['segs'], []); self.assertTrue(m['reason']); self.assertFalse(os.path.exists(os.path.join(T_, 'transcript_extend.json')))

    def e_cams(self, a=R2, b=R3): return [('w/W1.mp4', 'wide', R3, 10, 260, 0), ('w/W2.mp4', 'more:w/W1.mp4', R3, 278, 530, 3600), ('a/A1.mp4', 'A', a, 143, 255, 0), ('a/A2.mp4', 'more:a/A1.mp4', a, 296, 525, 3600), ('b/B1.mp4', 'B', b, 81, 258, 0), ('b/B2.mp4', 'more:b/B1.mp4', b, 285, 510, 3600)]

    @unittest.skipUnless(C.am_available(), '略過：沒有自動混音引擎')
    def test_separate_mics_far_apart(self): self.ok('mics', rec=(5, 550), main=None, spans={'micA': (5, 550), 'micB': (245, 548)}, cams=[('cam.mp4', 'wide', R3, 15, 540, 0)])

    def test_three_cameras_two_files_each(self):
        """使用者實際配置：3 機 × 2 檔、沒有錄音機、來賓分軌＝相機 L／R、全景機頂麥（影片，自己也有續錄）當總混音；空檔 18／41／27 秒、開機差到 133 秒"""
        self.ok('e', rec=(0, 0), norec=True, mainf='w/W1.mp4', cams=self.e_cams(), src={'A': ('a/A1.mp4', 0), 'B': ('a/A1.mp4', 1)})

    def test_guests_on_different_cameras(self): self.ok('e2', rec=(0, 0), norec=True, mainf='w/W1.mp4', cams=self.e_cams(['lavA', 'quiet'], ['lavB', 'quiet']), src={'A': ('a/A1.mp4', 0), 'B': ('b/B1.mp4', 0)})


class LongGap(Synth):
    """同一台停 40 分鐘再錄（別台一直錄）：以前空檔超過 30 分鐘一律當 0"""
    @classmethod
    def setUpClass(cls): cls.tmp = tempfile.mkdtemp(prefix='syncgap_'); cls.L = Lab(cls.tmp, 2800.0, 4)

    def go40(self, ct):
        u = self.gap('g2400', 2400.0, ct, [('W1.mp4', 'wide', R3, 10, 160, 0), ('W2.mp4', 'more:W1.mp4', R3, 2560, 2760, ct), ('B.mp4', 'B', R3, 20, 2780, 0)]); self.assertEqual(list(u), ['續錄 W2.mp4'] if ct else [])

    def test_gap_40min(self): self.go40(0)

    def test_gap_40min_clock_off_2h(self): self.go40(7200)                                 # 拍攝時間差兩小時：一樣聽聲音，標黃


for _n in [n for n in dir(Synth) if n.startswith('test_')]: setattr(LongGap, _n, None)      # 只借工具，不重跑上面那些


class GuessPos(unittest.TestCase):
    """common.guess_pos：後備順序（純函式）"""
    def test_order(self):
        T = lambda s: T0 + datetime.timedelta(seconds=s); G = C.guess_pos; D = {'a1': 100.0, 'a2': 100.0, 'b': 500.0}
        self.assertEqual(G('a2', ['a1', 'a2'], {'a1': -10.0, 'b': 0.0}, {'a1': T(50), 'a2': T(250), 'b': T(0)}, D, (0, 500)), (-210.0, 'clock_same'))
        self.assertEqual(G('a2', ['a1', 'a2'], {'a1': -10.0, 'b': 0.0}, {'a1': None, 'a2': T(250), 'b': T(0)}, D, (0, 500)), (-250.0, 'clock_cross'))
        self.assertEqual(G('a2', ['a1', 'a2'], {'a1': -10.0, 'b': 0.0}, {'a1': None, 'a2': T(90000), 'b': T(0)}, D, (0, 500)), (-110.0, 'name'))      # 時鐘差一天＝不採用
        self.assertEqual(G('a2', ['a1', 'a2'], {'a1': -10.0}, {'a1': T(500), 'a2': T(0)}, D, (0, 500)), (-110.0, 'name'))                             # 拍攝時間跟檔名順序相反
        self.assertEqual(G('a1', ['a1', 'a2'], {'a2': -210.0}, {}, D, (0, 500)), (-110.0, 'name')); self.assertEqual(G('a1', ['a1'], {}, {}, D, (0, 500)), (0.0, 'head'))


class Locate(unittest.TestCase):
    """common.env_locate：找得到的要準；不是同一段聲音不能說可靠"""
    def test_unrelated_never_reliable(self):
        def lv(x): n = len(x) // 320; return 10 * np.log10((x[:n * 320].reshape(n, 320).astype(float) ** 2).mean(1) + 1e-7)
        E = [lv(sum(talk(600, 20 + i))) for i in range(5)]; bad = [(i, j, L) for i in range(5) for j in range(5) if i != j for L in (1000, 5000, 30000) if C.env_locate(E[i], E[j][:L])['reliable']]; self.assertEqual(bad, [])
        for i in range(5):
            r = C.env_locate(E[i][5000:], E[i][:9000]); self.assertTrue(r['reliable']); self.assertAlmostEqual(r['offset_s'], 100.0, delta=0.03)      # 只有一段重疊

    def test_one_vote_is_only_a_candidate(self):
        """太短、只切得出一窗：再像也沒有第二個證據 → 不算可靠，只列候選"""
        x = sum(talk(300, 31)); n = len(x) // 320; e = 10 * np.log10((x[:n * 320].reshape(n, 320).astype(float) ** 2).mean(1) + 1e-7)
        r = C.env_locate(e, e[5000:6000]); self.assertFalse(r['reliable']); self.assertAlmostEqual(r['candidates'][0]['offset_s'], -100.0, delta=0.03)


class Real(unittest.TestCase):
    """真實素材（示範素材：三台相機機上收音＋總混音，10 分鐘；夾具只有 20 ms 音量包絡、0.1 dB 一格，沒有聲音內容）"""
    @classmethod
    def setUpClass(cls):
        with np.load(os.path.join(ROOT, 'tests', 'fixtures', 'sync_real_env.npz')) as z: cls.E = {k: z[k] / 10.0 for k in z.files}
        cls.off = {'mix': 0.0, 'a7s': 9.6, 'fx3a': 10.0, 'fx3b': 9.9}                    # 對總混音的偏移（舊版 av_sync 量的）

    def cut(self, k, a, b): o = self.off[k]; return self.E[k][int(round((a + o) * 50)):int(round((b + o) * 50))]      # 世界時間（總混音秒）a～b

    def test_no_overlap_is_never_found(self):
        ks = list(self.E); bad = []; n = 0
        for x in ks:
            for y in ks:
                for a, b, c, d in ((0, 280, 298, 585), (0, 180, 200, 260), (0, 180, 400, 585), (300, 585, 5, 290), (300, 585, 100, 145), (0, 400, 420, 480)):
                    n += 1; r = C.env_locate(self.cut(x, a, b), self.cut(y, c, d)); bad += [(x, y, a, c, r)] if r['reliable'] else []
        self.assertEqual(n, 96); self.assertEqual(bad, [])

    def test_overlap_is_found_right(self):
        for x, y in (('a7s', 'fx3a'), ('fx3b', 'mix'), ('mix', 'a7s'), ('fx3a', 'fx3b')):
            for a, b, c, d in ((0, 280, 143, 255), (0, 585, 316, 500), (298, 585, 200, 420)):
                r = C.env_locate(self.cut(x, a, b), self.cut(y, c, d)); self.assertTrue(r['reliable'], (x, y, a, c, r)); self.assertAlmostEqual(r['offset_s'], a - c, delta=0.06)


if __name__ == '__main__':
    if '--bench' in sys.argv: bench()
    else: unittest.main(verbosity=1)
