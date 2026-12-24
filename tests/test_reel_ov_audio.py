"""Fable 難題 5：疊加片段（V2…）的聲音交給 mpv 混——監視器 vs 輸出對拍。
1. 清單：前端 desktop/reel/overlay_gl.js ovAudio（node require）＝ core/reel_layers.ov_audio（reel_render.ov_audio 用的），隨機 300 組故事（含溶接、變速、隱藏軌、靜音）逐筆全等。
2. EDL 放置：edlPieces／edlTrack／edlFill／edlGate／gateF／ovLanes 的邊界（變速段＝空白、重疊或不同檔的疊加分道、空白用同檔填＋閘門、總長＝EDL 長）。
3. 聲音本身：同一個故事＋疊加，
   輸出＝reel_audio.build(ov=reel_layers.ov_audio…)（ffmpeg，跟 reel_render 一樣以 V1 串接的聲音當 input 0）；
   監視器＝照 monitor.js edlBuild 的格式組 EDL（V1、原音、每道疊加一條 !new_stream；空白用同檔填＋閘門，overlay_gl.js edlFill／edlGate／gateF），
   真的用 mpv 播（--ao=pcm）＋lavfi-complex 閘門＋amix（＝monitor.js mixF）；從頭播一次、從 2.2 秒播一次（拖動後）。
   每個疊加片段、V1 每段逐 0.25 秒對來源互相關：輸出偏移 0；監視器 V1 一路同一個偏移（既有 −¼ 格）、疊加相對 V1 ≤ 1 ms；疊加內外總電平跟輸出差 ≤ 0.5 dB（頭尾 30 ms 不算：輸出有 20 ms 淡入淡出、EDL 沒有）。
python -I -X utf8 tests/test_reel_ov_audio.py"""
import json, os, random, shutil, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_layers as RL
import reel_audio as RA

NODE = shutil.which('node')
JS = os.path.join(ROOT, 'desktop', 'reel', 'overlay_gl.js')
MON = os.path.join(ROOT, 'desktop', 'reel', 'monitor.js')


def tool(k):
    try:
        import common
        p = common.load_tools().get(k) or k
    except Exception: p = k
    return p if os.path.isabs(p) and os.path.exists(p) else shutil.which(p) or shutil.which(k)


FF, MPV = tool('ffmpeg'), tool('mpv')


def node(js):
    r = subprocess.run([NODE, '-'], input=js, capture_output=True, text=True, encoding='utf-8')   # 走 stdin：Windows 命令列上限 32K，案例 JSON 放不下
    if r.returncode: raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout)


def py_list(story, doc, fps):
    tot = RL.total_frames(story, fps); out = []
    for o in RL.active(RL.abs_times(story, doc)):
        a = RL.ov_audio(o, fps, tot)
        if a: out.append(a)
    return out


def rand_case(rng):
    story, ids = [], []
    for i in range(rng.randint(1, 5)):
        a = round(rng.uniform(0, 20), 3); d = round(rng.uniform(0.3, 6), 3)
        c = {'id': 's%d' % i, 'in_s': a, 'out_s': round(a + d, 3), 'speed': rng.choice([1, 1, 1, 0.5, 2, 1.5])}
        if i and rng.random() < 0.3: c['trans_in'] = {'type': 'dissolve', 'dur': rng.choice([0.2, 0.3, 0.5, 1.0])}
        story.append(c); ids.append(c['id'])
    items = []
    for j in range(rng.randint(0, 5)):
        x = {'id': 'o%d' % j, 'track': rng.choice(RL.TRACK_IDS[:3]), 'kind': 'media', 'media': 'm%d' % j,
             'anchor': {'clip': rng.choice(ids + ['gone']), 'off': round(rng.uniform(-1, 4), 3)}, 'start_s': round(rng.uniform(0, 15), 3),
             'dur': round(rng.uniform(0.05, 5), 3), 'in_s': round(rng.uniform(0, 8), 3), 'speed': rng.choice([1, 1, 2, 0.5]),
             'gain_db': rng.choice([0, -6, 3.5]), 'fade': {'in': rng.choice([0, 0.2]), 'out': rng.choice([0, 0.5])}}
        r = rng.random()
        if r < 0.6: x['mute'] = False
        elif r < 0.8: x['mute'] = True
        items.append(x)
    tracks = [{'id': t, 'hidden': rng.random() < 0.2, 'locked': False} for t in RL.TRACK_IDS[:3]]
    return {'story': story, 'doc': RL.clean_layers({'tracks': tracks, 'items': items}), 'fps': rng.choice([30, 25, 24, 60])}


class OvAudio(unittest.TestCase):
    @unittest.skipUnless(NODE, '沒有 node')
    def test_list_parity(self):
        rng = random.Random(5); cases = [rand_case(rng) for _ in range(300)]
        js = node("const O=require(%r);const C=%s;console.log(JSON.stringify(C.map(c=>O.ovAudio(c.doc,c.story,c.fps))))" % (JS, json.dumps(cases)))
        n = 0
        for c, j in zip(cases, js):
            p = py_list(c['story'], c['doc'], c['fps'])
            self.assertEqual([x['id'] for x in p], [x['id'] for x in j], c)
            for a, b in zip(p, j):
                for k in ('start_s', 'dur', 'in_s', 'speed', 'gain_db', 'fade_in', 'fade_out'): self.assertAlmostEqual(a[k], b[k], places=9, msg=(k, c))
                n += 1
        self.assertGreater(n, 200)

    @unittest.skipUnless(NODE, '沒有 node')
    def test_edl_place(self):
        segs = [{'a': 0, 'len': 2, 't': 0, 'sp': 1}, {'a': 2, 'len': 2, 't': 2, 'sp': 2}, {'a': 4, 'len': 2, 't': 3, 'sp': 1, 'cv': False}, {'a': 6, 'len': 1, 't': 5, 'sp': 1, 'cv': True}]
        L = [{'id': 'a', 'file': 'A', 'start_s': 1, 'dur': 3, 'in_s': 10, 'speed': 1}, {'id': 'b', 'file': 'B', 'start_s': 2, 'dur': 1, 'in_s': 0, 'speed': 1},
             {'id': 'c', 'file': 'A', 'start_s': 4.5, 'dur': 1, 'in_s': 0, 'speed': 1}, {'id': 'd', 'file': 'D', 'start_s': 0, 'dur': 1, 'in_s': 0, 'speed': 2},
             {'id': 'e', 'file': 'E', 'start_s': 4.2, 'dur': 0.2, 'in_s': 0, 'speed': 1}]
        r = node("const O=require(%r);const S=%s,L=O.ovLanes(%s);const T=L.map(l=>O.edlTrack(O.edlPieces(S,l),7));const F=O.edlFill(T[0],'A',8),G=O.edlGate(F);"
                 "console.log(JSON.stringify({L,T,F,G,gf:O.gateF(G),g0:O.gateF([]),short:O.edlFill(T[0],'A',0.5)}))" % (JS, json.dumps(segs), json.dumps(L)))
        self.assertEqual([[x['id'] for x in l] for l in r['L']], [['a', 'c'], ['b'], ['e']])   # d 變速＝不放；b 跟 a 重疊＝第二道；c 在 a 之後、同檔＝第一道；e 不重疊但不同檔＝自己一道（空白要用同檔填）
        T0 = r['T'][0]
        self.assertAlmostEqual(sum(x.get('n', x.get('sil', 0)) for x in T0), 7, places=6)
        got = [(x['f'], round(x['p'], 4), round(x['n'], 4)) for x in T0 if 'f' in x]
        # a：成片 1～2 在第 1 段（EDL 1～2）；成片 2～3 在變速段＝空白；成片 3～4 在第 3 段（EDL 4～5，來源 12～13）。c：成片 4.5～5 在第 3 段（EDL 5.5～6）；5～5.5 在曲線段＝空白
        self.assertEqual(got, [('A', 10.0, 1.0), ('A', 12.0, 1.0), ('A', 0.0, 0.5)])
        F = r['F']   # 空白全用同檔 0.5 秒起填、總長不變；閘門＝真的要聽的 EDL 秒
        self.assertFalse(any('sil' in x for x in F)); self.assertTrue(all(x['p'] == 0.5 and x['n'] <= 7.4 + 1e-9 for x in F if x.get('fill')))
        self.assertAlmostEqual(sum(x['n'] for x in F), 7, places=6)
        self.assertEqual([[round(a, 4), round(b, 4)] for a, b in r['G']], [[1, 2], [4, 5], [5.5, 6]])
        self.assertEqual(r['gf'], "aeval='val(ch)*(gte(t,1.0000)*lt(t,2.0000)+gte(t,4.0000)*lt(t,5.0000)+gte(t,5.5000)*lt(t,6.0000))':c=same")
        self.assertEqual(r['g0'], 'volume=0'); self.assertEqual(r['short'], T0)   # 素材太短（不知道長度）＝照舊靜音
        with open(MON, encoding='utf-8') as fh: src = fh.read()
        self.assertIn("role: 'ov'", src); self.assertIn('ovAud()', src)   # ④ edl：監視器的疊加聲音改走 audItems（role 'ov'）＋laneTrack／fillTo／audGraph；這組 overlay_gl 函式留作同一規則的參考實作，監視器端對拍在 tests/test_edl_only.py

    @unittest.skipUnless(NODE and FF and MPV, '沒有 node／ffmpeg／mpv')
    def test_mpv_vs_output(self):
        try: import numpy as np
        except ImportError: self.skipTest('沒有 numpy')
        d = tempfile.mkdtemp(prefix='ovaud_')
        try:
            fps, sr = 30, 48000
            v1, ov = os.path.join(d, 'v1.mov'), os.path.join(d, 'ov.mp4')
            # V1＝PCM 單聲道、疊加＝AAC 立體聲（格式故意不同：手機素材常見；兩道聲音各自的格式在自己那條軌裡要一路不變，見 overlay_gl.js edlFill）
            subprocess.run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=320x240:r=30:d=8', '-f', 'lavfi', '-i', 'anoisesrc=r=48000:a=0.05:seed=3:d=8',
                            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'pcm_s16le', '-shortest', v1], check=True)
            subprocess.run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=s=320x240:r=30:d=8', '-f', 'lavfi', '-i', 'anoisesrc=r=48000:a=0.12:seed=7:d=8',
                            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ac', '2', '-shortest', ov], check=True)
            story = [{'id': 's1', 'in_s': 1.0, 'out_s': 3.0, 'speed': 1}, {'id': 's2', 'in_s': 4.0, 'out_s': 6.5, 'speed': 1}]
            doc = RL.clean_layers({'items': [{'id': 'o1', 'track': 'v2', 'media': 'ov', 'anchor': {'clip': 's1', 'off': 0.5}, 'dur': 2.5, 'in_s': 2.0, 'mute': False},
                                             {'id': 'o2', 'track': 'v3', 'media': 'ov', 'anchor': {'clip': 's2', 'off': 0.4}, 'dur': 1.0, 'in_s': 5.0, 'mute': False},
                                             {'id': 'o3', 'track': 'v2', 'media': 'ov', 'anchor': {'clip': 's2', 'off': 1.6}, 'dur': 0.5, 'in_s': 0.0}]})   # o3 沒打開聲音（D4）
            tot = RL.total_frames(story, fps); total_s = tot / fps
            # ---- 輸出：reel_render 第 1 階段的串接聲音（逐段 -ss）→ reel_audio.build(ov=…) ----
            cat = os.path.join(d, 'cat.wav')
            parts = ''.join('[%d:a]aresample=48000,asetpts=PTS-STARTPTS[c%d];' % (i, i) for i in range(len(story)))
            ins = []
            for s in story: ins += ['-ss', '%.6f' % s['in_s'], '-t', '%.6f' % (s['out_s'] - s['in_s']), '-i', v1]
            subprocess.run([FF, '-v', 'error', '-y'] + ins + ['-filter_complex', parts + ''.join('[c%d]' % i for i in range(len(story))) + 'concat=n=%d:v=0:a=1[a]' % len(story), '-map', '[a]', '-ac', '2', cat], check=True)
            ovl = py_list(story, doc, fps)
            self.assertEqual([x['id'] for x in ovl], ['o1', 'o2'])
            for x in ovl: x['file'] = ov
            B = RA.build(story, [], {'audio': {'loudnorm': False, 'duck': False}}, total_s, fps=fps, sr=sr, voice_in=0, ov=ovl, probe=lambda f: 8.0)
            out = os.path.join(d, 'out.wav')
            subprocess.run([FF, '-v', 'error', '-y', '-i', cat] + B['inputs'] + ['-filter_complex', B['filter'], '-map', B['out'], '-c:a', 'pcm_f32le', out], check=True)
            # ---- 監視器：monitor.js edlBuild 的 EDL（V1／原音／每道疊加一條：edlTrack → edlFill 同檔填空 → edlGate 閘門）＋ mixF（每條 gateF → amix）----
            js = node("""const O=require(%r);const st=%s,doc=%s,fps=%d;const L=O.layout(st);let a=0;const segs=L.map((o,i)=>{const s=st[i],len=s.out_s-s.in_s,g={id:s.id,a,len,in_s:s.in_s,sp:s.speed||1,t:o.t,d:o.d};a+=len;return g;});
              const list=O.ovAudio(doc,st,fps,o=>({kind:'video',has_audio:true,abs:%r,dur:8}));
              const lanes=O.ovLanes(list).filter(l=>O.edlPieces(segs,l).length).map(l=>{const w=l.find(v=>v.fdur>0.8)||{},T=O.edlFill(O.edlTrack(O.edlPieces(segs,l),a),w.f,w.fdur);return {T,gf:O.gateF(O.edlGate(T))};});
              console.log(JSON.stringify({segs,vEnd:a,lanes,snap:st.map(s=>[O.snapIn(s.in_s,30),O.snapPad(30)])}))"""
                      % (JS, json.dumps(story), json.dumps(doc), fps, ov))
            esc = lambda p: '%%%d%%%s' % (len(p.encode('utf-8')), p)
            V, A = [], []
            for s, (gi, pad) in zip(story, js['snap']):
                ln = s['out_s'] - s['in_s']
                V.append(esc(v1) + ',start=%.4f,length=%.4f' % (gi - pad, ln)); A.append(esc(v1) + ',start=%.4f,length=%.4f' % (gi, ln))
            lanes = [[esc(x['f']) + ',start=%.4f,length=%.4f' % (x['p'], x['n']) for x in l['T']] for l in js['lanes']]
            self.assertEqual(len(lanes), 2)   # o1、o2 重疊＝兩道
            self.assertFalse(any('sil' in x for l in js['lanes'] for x in l['T']))   # 空白全用同檔填（不再有靜音檔）
            edl = 'edl://' + ';'.join(V) + ';!new_stream;' + ';'.join(A) + ''.join(';!new_stream;' + ';'.join(E) for E in lanes)
            ids = list(range(2, 2 + 1 + len(lanes)))   # V1 自己的聲音是 aid1；我們的是最後 1＋道數 條（＝edlPlay 的 au.slice(-nmix)）
            G = ['anull'] + [l['gf'] for l in js['lanes']]
            mix = ''.join('[aid%d]%s,aformat=channel_layouts=stereo[m%d];' % (i, g, k) for k, (i, g) in enumerate(zip(ids, G))) + ''.join('[m%d]' % k for k in range(len(ids))) + 'amix=inputs=%d:normalize=0:dropout_transition=0[ao]' % len(ids)   # ＝monitor.js mixF
            if os.environ.get('OVAUD_KEEP'):
                with open(os.path.join(d, 'edl.txt'), 'w', encoding='utf-8') as fh: fh.write(edl + '\n' + mix)
            def play(name, start=0.0):
                p = os.path.join(d, name)
                r = subprocess.run([MPV, '--no-config', '--vo=null', '--ao=pcm', '--ao-pcm-file=' + p, '--audio-format=float', '--audio-samplerate=48000', '--audio-channels=stereo',
                                    '--start=%.3f' % start, '--lavfi-complex=' + mix, '--no-input-terminal', '--msg-level=all=error', edl], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
                self.assertTrue(os.path.exists(p) and os.path.getsize(p) > 1000, r.stdout[-800:] + r.stderr[-800:])
                return np.concatenate([np.zeros(int(round(start * sr))), wav(p)])   # 從 start 播＝補回前面，成片秒對齊
            def wav(p):
                out = subprocess.run([FF, '-v', 'error', '-i', p, '-f', 'f32le', '-ac', '1', '-ar', str(sr), '-'], capture_output=True, check=True).stdout
                return np.frombuffer(out, dtype=np.float32).astype(np.float64)
            src = {ov: wav(ov), v1: wav(v1)}; W, CH = sr // 50, sr // 4   # 搜尋 ±20 ms；小段 0.25 s
            # 逐段量：每段（疊加片段、V1 每段）切 0.25 秒一小段，各自拿「該道應有的噪音」（來源從 in_s 起）跟成品互相關求偏移與增益。
            # 三道噪音彼此不相關 → 小段互相關只會對到自己那一道。頭尾 30 ms 不算（輸出有 20 ms 淡入淡出、EDL 沒有）。
            def probe(sig, x, f, after=0.0):
                r = []; t0 = max(x['start_s'], after) + 0.03; t1 = x['start_s'] + x['dur'] - 0.03
                while t0 + 0.05 < t1:
                    i0 = int(round(t0 * sr)); L = min(CH, int(round(t1 * sr)) - i0); j0 = int(round((x['in_s'] + t0 - x['start_s']) * sr))
                    ref = src[f][j0:j0 + L]; best, lag = None, 0
                    for k in range(-W, W + 1):
                        c = float(np.dot(sig[i0 + k:i0 + k + L], ref))
                        if best is None or c > best: best, lag = c, k
                    r.append((round(t0, 2), lag, round(best / (np.linalg.norm(ref) ** 2), 3)))   # 增益＝投影到來源上的係數（gain_db 0 → 1.0）
                    t0 += CH / sr
                return r
            V1X, t = [], 0
            for c in story: V1X.append({'id': 'V1.' + c['id'], 'start_s': t, 'dur': c['out_s'] - c['in_s'], 'in_s': c['in_s']}); t += c['out_s'] - c['in_s']
            o_ = wav(out)
            for run, start in (('mon.wav', 0.0), ('seek.wav', 2.2)):   # 第二輪＝從 2.2 秒開始播（拖動後）：閘門用的 t 必須是播放時間軸秒
                m_ = play(run, start); n = min(len(o_), len(m_)); self.assertGreater(n, int(total_s * sr) - sr // 10, (len(o_), len(m_), total_s))
                res = {x['id']: {'out': probe(o_, x, ov, start), 'mon': probe(m_, x, ov, start)} for x in ovl}
                res.update({x['id']: {'out': probe(o_, x, v1, start), 'mon': probe(m_, x, v1, start)} for x in V1X})
                win = [w for w in ((0.05, 0.45), (4.0, 4.4)) if w[0] >= start]   # 疊加以外：只剩 V1 噪音（閘門關的地方填空的素材不能漏出來）
                rms = lambda z, w: float(np.sqrt(np.mean(z[int(w[0] * sr):int(w[1] * sr)] ** 2)))
                res['rms_outside'] = [(round(rms(m_, w), 4), round(rms(o_, w), 4)) for w in win]
                res['rms_inside'] = [(round(rms(m_, w), 4), round(rms(o_, w), 4)) for w in ((1.0, 2.0), (2.5, 3.3)) if w[0] >= start]   # 疊加區：總電平要跟輸出一樣
                print('監視器 vs 輸出（%s；每段 [成片秒, 偏移樣本, 增益]）：' % run, json.dumps(res, ensure_ascii=False))
                base = [lm for x in V1X for (_, lm, _) in res[x['id']]['mon']]
                self.assertTrue(base and max(base) - min(base) <= 1, ('V1 原音本身要一路同一個偏移', res))
                self.assertLessEqual(abs(base[0]), sr // fps, ('整體偏移 ≤ 1 格', res))   # 既有：EDL 起點取格線 −1/4 格（snapIn）→ 約 −400 樣本，V1 也一樣
                for x in ovl + V1X:
                    for (tt, lo, go), (_, lm, gm) in zip(res[x['id']]['out'], res[x['id']]['mon']):
                        self.assertEqual(lo, 0, (x['id'], tt, res)); self.assertLessEqual(abs(lm - base[0]), sr // 1000, (x['id'], tt, res))   # 輸出＝0；監視器相對 V1 ≤ 1 ms
                        self.assertAlmostEqual(go, 1.0, delta=0.05, msg=(x['id'], tt, res)); self.assertTrue(0.85 <= gm <= 1.05, (x['id'], tt, res))   # AAC 跳段後解出的波形不逐樣本相同（同電平、相關 ≈0.92）
                for qm, qo in res['rms_outside'] + res['rms_inside']: self.assertAlmostEqual(qm, qo, delta=qo * 0.06, msg=res)   # ±0.5 dB
        finally:
            if not os.environ.get('OVAUD_KEEP'): shutil.rmtree(d, ignore_errors=True)
            else: print('留著', d)


if __name__ == '__main__':
    unittest.main(verbosity=2)
