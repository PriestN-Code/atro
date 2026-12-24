"""exp0（輸出介面第 0 期）：平台長度上限單一來源、K13 不再誤導 30fps、K11 改設定算過期、export_info 帶出平台表。
python -I -X utf8 tests/test_export_exp0.py"""
import json, os, re, shutil, subprocess, sys, tempfile, time, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
FIX = os.path.join(ROOT, 'tests', 'fixtures', '空白專案')


def src(*p): return open(os.path.join(ROOT, *p), encoding='utf-8').read()


class Platforms(unittest.TestCase):
    def test_single_table(self):
        import reel_text, reel_data
        P = reel_text.PLATFORMS
        self.assertTrue({'ig', 'tiktok', 'shorts'} <= set(P))   # exp12 加 fb
        self.assertEqual(P['ig'][1], 180); self.assertEqual(P['shorts'][1], 180); self.assertEqual(P['tiktok'][1], 600)
        self.assertEqual(tuple(P), reel_data.EXPORT_PRESETS)          # 合法預設名單跟平台表同一份

    def test_no_hardcoded_copies(self):
        rr = src('core', 'reel_render.py')
        self.assertNotIn("'ig': 90", rr); self.assertNotIn("'shorts': 60", rr)
        self.assertNotIn("'ig': ['IG Reels', 90]", src('desktop', 'export.html'))
        self.assertNotIn("['IG Reels', 90]", src('desktop', 'reel', 'inspector.js'))

    def test_k13_no_30fps_nag(self):
        rr = src('core', 'reel_render.py')
        self.assertNotIn('建議 1080×1920 30fps', rr)
        self.assertNotIn('30fps', src('locales', 'zh-TW.json').split('"export.rx.reelNote"')[1].split('\n')[0])


class Ui(unittest.TestCase):
    def test_export_html_static(self):
        h = src('desktop', 'export.html')
        self.assertNotIn("it.key === 'reel_mp4') more.append(setsBox())", h)   # K5：短片不再放無效下拉
        self.assertIn("if (it.key === 'mp4') more.append(talkPub(setsBox()))", h)   # exp12：訪談四個下拉收進「進階」
        self.assertIn('j.warnings', h); self.assertIn('warnBox', h)             # K4：warnings 顯示
        for lang in ('zh-TW', 'en', 'ja'):
            d = json.loads(src('locales', lang + '.json')); self.assertIn('export.warnHead', d); self.assertIn('export.doneWarn', d)

    def test_rules_md(self):
        head = src('knowledge', 'rules.md').split('## 1.')[0]
        self.assertIn('成片 MP4', head); self.assertIn('並列', head)


class Stale(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(); self.p = os.path.join(self.tmp, 'P'); shutil.copytree(FIX, self.p)
        os.makedirs(os.path.join(self.p, 'exports')); open(os.path.join(self.p, 'exports', 'P_reel.mp4'), 'w').write('x')
    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)
    def info(self):
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'export_info.py'), '--project', self.p, '--layout', 'reel'], capture_output=True, text=True, encoding='utf-8')
        return json.loads(r.stdout.strip().splitlines()[-1])
    def item(self, d, k): return next(i for i in d['items'] if i['key'] == k)

    def test_settings_change_marks_video_stale(self):
        self.assertEqual(self.item(self.info(), 'reel_mp4')['state'], 'done')
        time.sleep(1.2); import common; sf = common.rpath(self.p, 'settings.json'); os.makedirs(os.path.dirname(sf), exist_ok=True); json.dump({'export': {'preset': 'tiktok'}}, open(sf, 'w'))
        d = self.info(); it = self.item(d, 'reel_mp4')
        self.assertEqual(it['state'], 'stale'); self.assertIn('設定', it['detail'])
        self.assertEqual(self.item(d, 'edl')['state'], 'none')         # 交棒 XML 不受平台設定影響

    def test_platforms_in_info(self):
        d = self.info(); self.assertEqual(d['platforms']['ig'][1], 180)



# ---------- 實際跑 reel_render（ffmpeg 現做素材）：warnings 內容 ----------
try:
    import common as _C
    _FF = _C.load_tools()['ffmpeg']; HAS_FF = bool(shutil.which(_FF) or os.path.exists(_FF))
except Exception:
    HAS_FF = False


def _sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode: raise RuntimeError(r.stderr[-600:])


@unittest.skipUnless(HAS_FF, '需要 ffmpeg')
class RenderWarnings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='exp0_'); cls.a = os.path.join(cls.tmp, 'a.mp4')
        _sh([_FF, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0x2040a0:s=1280x720:r=30:d=4', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', cls.a])
    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_render(self, name, n, w, h, fps, preset='ig'):
        d = os.path.join(self.tmp, name); os.makedirs(os.path.join(d, 'reel'))
        W = lambda o, *p: json.dump(o, open(os.path.join(d, *p), 'w', encoding='utf-8'))
        W({'name': name, 'output': {'width': w, 'height': h, 'fps_num': fps, 'fps_den': 1}}, 'project.json')
        story = [{'id': 's%d' % i, 'media': 'ma', 'in_s': 0, 'out_s': 4, 'speed': 1.0, 'mute': True, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1.0}, 'caption': '', 'kb': {'mode': 'none'}} for i in range(n)]
        W({'version': 1, 'fps': fps, 'story': story, 'media': [{'id': 'ma', 'rel': 'a.mp4', 'abs': self.a, 'kind': 'video'}]}, 'reel', 'story.json')
        W({'captions': {'enabled': False}, 'audio': {'loudnorm': False, 'duck': False}, 'export': {'preset': preset}}, 'reel', 'settings.json')
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_render.py'), '--project', d], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=900)
        j = json.loads([l for l in r.stdout.splitlines() if l.startswith('{')][-1]); self.assertTrue(j.get('ok'), r.stdout[-800:] + r.stderr[-400:]); return j

    def test_fps_not_nagged_size_is(self):
        j = self.run_render('fps24', 1, 1080, 1920, 24)
        self.assertFalse([w for w in j.get('warnings', []) if '建議' in w], j)              # K13：1080×1920 非 30fps 不提醒
        j = self.run_render('small', 1, 540, 960, 30)
        ws = [w for w in j.get('warnings', []) if '建議' in w]; self.assertTrue(ws and 'fps' not in ws[0] and '30' not in ws[0], j)

    def test_length_warning_uses_table(self):
        j = self.run_render('long', 46, 270, 480, 30)                                        # 184 秒：IG 上限 180 秒（舊值 90 秒會在 100 秒就提醒）
        self.assertTrue([w for w in j.get('warnings', []) if '超過 IG Reels 建議長度 180 秒' in w], j)   # exp12：IG 180 秒是建議長度（上限 20 分鐘）
        j = self.run_render('mid', 26, 270, 480, 30)                                         # 104 秒：舊值會提醒、現在不該
        self.assertFalse([w for w in j.get('warnings', []) if '超過' in w], j)
        j = self.run_render('shorts', 46, 270, 480, 30, 'shorts')
        self.assertTrue([w for w in j.get('warnings', []) if '超過 YouTube Shorts 上限 180 秒' in w], j)


if __name__ == '__main__': unittest.main()
