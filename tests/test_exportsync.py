# -*- coding: utf-8 -*-
"""exportsync（2026-12-17 小美：4K 訪談 MP4 影像一路比聲音慢，575 段有 194 個接點各多跳一格，片尾 8.1 秒）＋追加（已剪專案改 fps 格數被讀錯）。
① 逐段＋concat 的串接：concat_list 每段寫死 duration（不靠各段容器長度）→ 第 n 格＝n÷fps；舊做法（只列檔名）遇到容器長度多一格的段就整條往後推。
② 輸出後校對 ts_check（只讀封包）＋無損重標 ts_fix（B 格／無 B 格都對、逐格畫面不變、修不了不動原檔）。
③ 輸出前素材檢查 media_check（29.97 素材配 23.976 輸出、可變幀率）。
④ 改 fps 防呆 fps_guard：已剪過的專案 logic_apply 擋下 fps、其他設定照存；export_mp4／run_pipeline 停下並白話說明。
⑤ 端到端：真的 export_mp4.py 跑 3 機位 29.97 → 23.976、40 段，成片 ts_check 通過、記錄有輸出前檢查與輸出後校對。
python -I -X utf8 tests/test_exportsync.py"""
import json, os, random, shutil, subprocess, sys, tempfile, unittest
from fractions import Fraction
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common  # noqa: E402
T = common.load_tools(); FF = T.get('ffmpeg', 'ffmpeg'); FP = T.get('ffprobe', 'ffprobe')
OUTQ = (24000, 1001)
NW = {'creationflags': 0x08000000} if os.name == 'nt' else {}


def sh(c): return subprocess.run(c, capture_output=True, check=True, **NW)


def has_x264():
    try: return 'libx264' in subprocess.run([FF, '-hide_banner', '-encoders'], capture_output=True, text=True, **NW).stdout
    except Exception: return False


def md5s(path):
    r = subprocess.run([FF, '-v', 'error', '-i', path, '-map', '0:v', '-fps_mode', 'passthrough', '-f', 'framemd5', '-'], capture_output=True, text=True, **NW).stdout
    return [l.split(',')[-1].strip() for l in r.splitlines() if l and not l.startswith('#')]


class Unit(unittest.TestCase):
    def test_concat_list_exact(self):
        """575 段（小美那支的段數）：第 k 段起點＝前面總格數÷fps，誤差 < 1 微秒、不累積。"""
        rnd = random.Random(3); fr = [rnd.randint(1, 400) for _ in range(575)]
        L = common.concat_list(['s%d.mp4' % i for i in range(575)], fr, OUTQ).splitlines()
        durs = [Fraction(l.split()[1]) for l in L if l.startswith('duration ')]
        self.assertEqual(len(durs), 575)
        cum = Fraction(0); n = 0
        for d, f in zip(durs, fr):
            cum += d; n += f
            self.assertLess(abs(cum - Fraction(n * 1001, 24000)), Fraction(1, 1000000), n)
        self.assertIn("file 'a/b'\\''c.mp4'", common.concat_list(["a\\b'c.mp4"], [3], OUTQ))


@unittest.skipUnless(has_x264(), '要 libx264')
class Concat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix='exportsync_'); cls.src = os.path.join(cls.d, 'src.mp4')
        sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=30000/1001:d=30', '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '30', '-pix_fmt', 'yuv420p', cls.src])
        rnd = random.Random(5); cls.fr = []; cls.segs = {}
        clips = [(rnd.uniform(0, 26), rnd.randint(4, 30)) for _ in range(24)]
        cls.fr = [n for _, n in clips]
        for bf in ('0', '2'):                                          # 無 B 格（Mac VideoToolbox 預設）／有 B 格（NVENC -bf 2、libx264）
            S = []
            for i, (t, n) in enumerate(clips):
                seg = os.path.join(cls.d, 'b%s_%02d.mp4' % (bf, i)); ss = max(0.0, (round(t * 24000 / 1001) - 0.5) * 1001 / 24000)
                sh([FF, '-v', 'error', '-y', '-ss', '%.6f' % ss, '-i', cls.src, '-frames:v', str(n), '-an', '-vf', 'scale=320:180,fps=24000/1001,format=yuv420p,tpad=stop=3:stop_mode=clone',
                    '-c:v', 'libx264', '-preset', 'ultrafast', '-bf', bf, '-pix_fmt', 'yuv420p', seg])
                if i % 3 == 1:                                          # 模擬「容器長度多算一格」：最後一個封包長度 2 格（同空白 edit／edit list／捨入讓段長≠格數÷fps）
                    lg = seg[:-4] + '_long.mp4'
                    mx = max(int(x) for x in subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=pts', '-of', 'csv=p=0', seg], capture_output=True, text=True, **NW).stdout.split())
                    sh([FF, '-v', 'error', '-y', '-i', seg, '-c', 'copy', '-bsf:v', 'setts=pts=PTS:dts=DTS:duration=if(eq(PTS\\,%d)\\,2*DURATION\\,DURATION)' % mx, lg]); seg = lg
                S.append(seg)
            cls.segs[bf] = S

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    def cat(self, bf, new, name):
        lst = os.path.join(self.d, name + '.txt'); out = os.path.join(self.d, name + '.mp4')
        if new == 'bad':                                                # 小美那支的樣子：每 3 段有 1 段起點多推一格（影像越來越慢）
            body = ''.join("file '%s'\nduration %.6f\n" % (s.replace('\\', '/'), (n + (i % 3 == 1)) * 1001 / 24000) for i, (s, n) in enumerate(zip(self.segs[bf], self.fr)))
        else: body = common.concat_list(self.segs[bf], self.fr, OUTQ) if new else ''.join("file '%s'\n" % s.replace('\\', '/') for s in self.segs[bf])
        open(lst, 'w', encoding='utf-8').write(body)
        sh([FF, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', out]); return out

    def test_old_drifts_new_exact(self):
        old = common.ts_check(self.cat('0', False, 'old0'), OUTQ, FP, sum(self.fr))   # 無 B 格：最後一格長度進容器長度 → 舊做法每段多推一格
        self.assertFalse(old['ok']); self.assertGreaterEqual(old['njumps'], 1); self.assertGreaterEqual(old['drift'], 1.0)   # 段的容器長度多算＝之後影像整條慢（＝小美的症狀；幾段中招看 ffmpeg 怎麼記容器長度）
        for bf in ('0', '2'):
            new = common.ts_check(self.cat(bf, True, 'new' + bf), OUTQ, FP, sum(self.fr))
            self.assertTrue(new['ok'], (bf, new)); self.assertEqual(new['njumps'], 0); self.assertEqual(new['frames'], sum(self.fr))

    def test_fix_lossless(self):
        """已輸出的壞檔（舊做法）→ ts_fix：時間標記回到格線、格數不變、逐格畫面（解碼後 md5）完全一樣。"""
        for bf in ('0', '2'):
            bad = self.cat(bf, 'bad', 'fix' + bf); before = md5s(bad)
            c0 = common.ts_check(bad, OUTQ, FP, sum(self.fr)); self.assertEqual(c0['njumps'], 8, bf); self.assertAlmostEqual(c0['drift'], 8.0, 2)
            r = common.ts_fix(bad, OUTQ, FF, FP, sum(self.fr))
            self.assertTrue(r['fixed'] and r['ok'], (bf, r)); self.assertEqual(r['drift'], 0.0)
            self.assertEqual(md5s(bad), before, bf)
            self.assertFalse(os.path.exists(bad[:-4] + '.tsfix.mp4'))

    def test_fix_refuses_keeps_original(self):
        """修不了（格數對不上）＝不替換、原檔一個位元組都不動、不留暫存。"""
        bad = self.cat('0', 'bad', 'keep'); b = open(bad, 'rb').read()
        r = common.ts_fix(bad, OUTQ, FF, FP, sum(self.fr) + 5)
        self.assertFalse(r['fixed']); self.assertEqual(open(bad, 'rb').read(), b); self.assertFalse(os.path.exists(bad[:-4] + '.tsfix.mp4'))


@unittest.skipUnless(has_x264(), '要 libx264')
class Project(unittest.TestCase):
    """合成訪談專案：3 機位 29.97（C 機是可變幀率）、輸出 23.976、40 段。"""
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix='exportsync_p_'); M = os.path.join(cls.d, 'media'); cls.P = os.path.join(cls.d, 'p'); os.makedirs(M)
        for i, c in enumerate(('A.MP4', 'B.MP4', 'C.MP4')):
            vf = ['-vf', "settb=1/90000,setpts='(N+0.35*mod(N\\,2))*3003'", '-fps_mode', 'passthrough', '-enc_time_base', '1/90000'] if c == 'C.MP4' else []   # 手機型可變幀率
            sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=30000/1001:d=40', '-f', 'lavfi', '-i', 'sine=f=%d:r=44100:d=40' % (300 + 100 * i)] + vf +
               ['-c:v', 'libx264', '-preset', 'ultrafast', '-bf', '2', '-pix_fmt', 'yuv420p', '-c:a', 'aac', os.path.join(M, c)])
        os.makedirs(os.path.join(cls.P, 'speaker_switch'))
        spec = {'mode': 'PODCAST', 'output': {'width': 320, 'height': 180, 'fps_num': 24000, 'fps_den': 1001}, 'media': {'dir': M},
                'podcast': {'cameras': [{'file': c} for c in ('A.MP4', 'B.MP4', 'C.MP4')], 'main_audio': {'file': os.path.join(M, 'A.MP4')}}}
        json.dump(spec, open(os.path.join(cls.P, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        rnd = random.Random(11); clips = []; pieces = []; t = 0.3
        for i in range(40):
            fr = rnd.randint(3, 30)
            if t + fr / 23.976 > 38: t = 0.3
            clips.append({'id': i + 1, 'source': rnd.choice(('A.MP4', 'B.MP4', 'C.MP4')), 'in_s': round(t, 4), 'frames': fr}); pieces.append({'src_s': round(t, 4), 'frames': fr}); t += fr / 23.976 + rnd.uniform(0, 0.3)
        cls.total = sum(c['frames'] for c in clips)
        json.dump({'clips': clips, 'audio_pieces': pieces}, open(os.path.join(cls.P, 'speaker_switch', 'cutlist_final.json'), 'w', encoding='utf-8'))
        cls.env = dict(os.environ, EDITDESK_REEL_ENC='cpu', EDITDESK_LANG='zh')

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    def export(self, out):
        return subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'export_mp4.py'), '--project', self.P, '--out', out], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600, env=self.env, **NW)

    def test_1_media_check(self):
        m = common.media_check(common.load_spec(self.P), self.P, ['A.MP4', 'B.MP4', 'C.MP4'], FP)
        ks = [(x['k'], x.get('cam')) for x in m]
        self.assertIn(('fpsDiff', 'A.MP4'), ks); self.assertIn(('vfr', 'C.MP4'), ks); self.assertIn(('sr', None), ks)
        self.assertNotIn(('vfr', 'A.MP4'), ks)
        self.assertTrue(all(common.media_check_text(m)))

    def test_2_export_end_to_end(self):
        out = os.path.join(self.d, 'out.mp4'); r = self.export(out)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        c = common.ts_check(out, OUTQ, FP, self.total)
        self.assertTrue(c['ok'], c); self.assertEqual(c['njumps'], 0); self.assertLessEqual(abs(c['av_s']), 0.05)
        self.assertIn('輸出前檢查', r.stdout); self.assertIn('輸出後校對', r.stdout)

    def test_3_fps_guard(self):
        """已剪過（有 cutlist_final）：設定頁（logic_apply）改 fps 被擋、其他設定照存；AI 直接改 logic.json → export_mp4 停下說明；改回就能輸出。"""
        self.assertIsNone(common.fps_guard(self.P))                       # 第一次：記下剪輯時的 fps
        self.assertEqual(common.load_logic(self.P).get('edit_fps'), [24000, 1001])
        tpl = common.load_json(os.path.join(ROOT, 'core', 'logic_template.json'))
        mod = next(m for m in tpl['modules'] if any(p.get('path') == 'output.fps_num' for p in m['params']))
        ix = {p.get('path'): i for i, p in enumerate(mod['params'])}
        other = next((p for p in mod['params'] if p.get('path') and not p['path'].startswith('output.fps') and isinstance(p.get('default', None), (int, float)) and not isinstance(p.get('default'), bool)), None)
        params = {'p%d' % ix['output.fps_num']: 30000}
        if 'output.fps_den' in ix: params['p%d' % ix['output.fps_den']] = 1001
        if other: params['p%d' % mod['params'].index(other)] = other['default'] + 1
        src = os.path.join(self.d, 'imp'); os.makedirs(os.path.join(src, 'modules'), exist_ok=True)
        json.dump({'params': params}, open(os.path.join(src, 'modules', mod['id'] + '.json'), 'w', encoding='utf-8'))
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'logic_apply.py'), '--project', self.P, '--from', src, '--params-only'], capture_output=True, text=True, encoding='utf-8', errors='replace', env=self.env, **NW)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr); self.assertIn('不能把輸出幀率改成', r.stderr)
        lp = common.load_logic(self.P)['params']
        self.assertNotIn('output.fps_num', lp)
        if other: self.assertEqual(lp.get(other['path']), other['default'] + 1, '其他設定照存')
        lg = common.load_logic(self.P); lg['params']['output.fps_num'] = 30000; lg['params']['output.fps_den'] = 1001   # AI 直接改檔
        common.save_json(os.path.join(self.P, 'logic.json'), lg, ensure_ascii=False, indent=1)
        self.assertTrue(common.fps_guard(self.P))
        e = self.export(os.path.join(self.d, 'blocked.mp4'))
        self.assertNotEqual(e.returncode, 0); self.assertIn('剪過', e.stderr); self.assertFalse(os.path.exists(os.path.join(self.d, 'blocked.mp4')))
        for k in ('output.fps_num', 'output.fps_den'): lg['params'].pop(k)
        common.save_json(os.path.join(self.P, 'logic.json'), lg, ensure_ascii=False, indent=1)
        self.assertIsNone(common.fps_guard(self.P))

    def test_4_guard_unedited_ok(self):
        """還沒剪（沒有剪輯資料）的專案改 fps 不擋。"""
        q = os.path.join(self.d, 'fresh'); os.makedirs(q); shutil.copy(os.path.join(self.P, 'project.json'), q)
        self.assertIsNone(common.fps_guard(q, new=(30000, 1001)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
