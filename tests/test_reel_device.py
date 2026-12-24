# -*- coding: utf-8 -*-
"""拍攝裝置（grp88，core/reel_data.py）：read_device／device_name 純函式，ffmpeg 合成帶 metadata 的小檔（iPhone QuickTime 標籤、
GoPro 編碼器名、Sony NRT 旁檔、無標籤），probe 讀出 make／model，舊快取缺欄位時 backfill_devices 只補缺的。
執行：python -I tests/test_reel_device.py（合成那幾項要 ffmpeg，沒有就略過）。"""
import json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_data as R  # noqa: E402


def have_ff():
    try: ff, fp = R.tools(); return bool(shutil.which(ff) or os.path.exists(ff)) and bool(shutil.which(fp) or os.path.exists(fp))
    except Exception: return False


def synth(path, meta=None, handler=None):
    ff = R.tools()[0]
    cmd = [ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=64x64:r=10:d=1']
    for k, v in (meta or {}).items(): cmd += ['-metadata', '%s=%s' % (k, v)]
    if handler: cmd += ['-metadata:s:v:0', 'handler_name=' + handler]
    subprocess.run(cmd + ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-movflags', 'use_metadata_tags', path], check=True)


class Pure(unittest.TestCase):
    def test_tags(self):
        self.assertEqual(R.read_device('x.mov', {'com.apple.quicktime.make': 'Apple', 'com.apple.quicktime.model': 'iPhone 15 Pro'}, []), ('Apple', 'iPhone 15 Pro'))
        self.assertEqual(R.read_device('x.mp4', {'Make': 'Canon', 'Model': 'Canon EOS R5'}, []), ('Canon', 'Canon EOS R5'))
        self.assertEqual(R.read_device('x.mp4', {}, [{'tags': {'handler_name': '\x0bGoPro H.265'}}])[0], 'GoPro')
        self.assertEqual(R.read_device('x.mp4', {'encoder': 'Lavf'}, []), ('', ''))

    def test_name(self):
        self.assertEqual(R.device_name('Apple', 'iPhone 15 Pro'), 'Apple iPhone 15 Pro')
        self.assertEqual(R.device_name('Sony', 'ILME-FX3'), 'Sony ILME-FX3')
        self.assertEqual(R.device_name('Canon', 'Canon EOS R5'), 'Canon EOS R5')
        self.assertEqual(R.device_name('NIKON CORPORATION', 'NIKON Z 6'), 'NIKON Z 6')
        self.assertEqual(R.device_name('GoPro', ''), 'GoPro')
        self.assertEqual(R.device_name('', ''), '')


@unittest.skipUnless(have_ff(), '沒有 ffmpeg')
class Synth(unittest.TestCase):
    def test_probe_and_backfill(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        media = os.path.join(d, 'media'); os.makedirs(media)
        synth(os.path.join(media, 'a_iphone.mov'), {'com.apple.quicktime.make': 'Apple', 'com.apple.quicktime.model': 'iPhone 15 Pro'})
        synth(os.path.join(media, 'b_gopro.mp4'), handler='GoPro H.265')
        synth(os.path.join(media, 'c_plain.mp4'))
        synth(os.path.join(media, 'C0001.mp4'))
        open(os.path.join(media, 'C0001M01.XML'), 'w').write('<NonRealTimeMeta><Device manufacturer="Sony" modelName="ILME-FX3" serialNo="1"/></NonRealTimeMeta>')
        FP = R.tools()[1]
        got = {n: R.probe(os.path.join(media, n), 'video', FP) for n in os.listdir(media) if n.endswith(('.mov', '.mp4'))}
        self.assertEqual((got['a_iphone.mov']['make'], got['a_iphone.mov']['model']), ('Apple', 'iPhone 15 Pro'))
        self.assertEqual(got['b_gopro.mp4']['make'], 'GoPro')
        self.assertEqual((got['c_plain.mp4']['make'], got['c_plain.mp4']['model']), ('', ''))
        self.assertEqual((got['C0001.mp4']['make'], got['C0001.mp4']['model']), ('Sony', 'ILME-FX3'))
        self.assertIn('make', R.PROBE_KEYS)
        # 舊專案：cache.json 沒有 make 欄位 → backfill 只補這欄，其他欄位（含縮圖狀態）不動
        proj = os.path.join(d, 'proj'); os.makedirs(os.path.join(proj, 'reel'))
        spec = {'media': {'dir': media, 'glob': '*.m*'}}
        files, _ = R.list_files(spec)
        cache = {'_ver': R.CACHE_VER}
        for rel, ab, kind in files:
            c = dict(got[os.path.basename(ab)]); c.pop('make'); c.pop('model'); c['key'] = R._key(ab); c['thumb_key'] = 'KEEP'; c['strip_key'] = ''
            cache[rel] = c
        json.dump(cache, open(os.path.join(proj, 'reel', 'cache.json'), 'w'))
        out = R.backfill_devices(proj, spec)
        self.assertTrue(out['ok']); self.assertEqual(out['n'], 4)
        dev = {R.media_id(rel): None for rel, _, _ in files}
        self.assertEqual(out['devices'][R.media_id('a_iphone.mov')]['device'], 'Apple iPhone 15 Pro')
        self.assertEqual(out['devices'][R.media_id('C0001.mp4')]['device'], 'Sony ILME-FX3')
        self.assertEqual(out['devices'][R.media_id('c_plain.mp4')]['device'], '')           # 讀過但讀不到＝''（前端歸「未知裝置」）
        disk = json.load(open(os.path.join(proj, 'reel', 'cache.json')))
        self.assertEqual(disk['a_iphone.mov']['thumb_key'], 'KEEP')
        self.assertEqual(R.backfill_devices(proj, spec)['n'], 0)                             # 補過就不再補


if __name__ == '__main__':
    unittest.main()
