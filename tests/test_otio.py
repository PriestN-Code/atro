"""驗證 core/export_otio.py（2026-11-06）：匯出 .otio → opentimelineio 套件讀回 → 與 premiere_stack.xml 逐段比對。
python -I -X utf8 tests/test_otio.py [專案資料夾，預設 _build/home_xmlchk/proj（有素材的副本）]
opentimelineio 只給測試用：pip install --target _build/otio_lib opentimelineio（執行期不需要）；沒裝或沒素材就跳過。"""
import os, subprocess, sys, tempfile, unittest
import xml.etree.ElementTree as ET
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(R, '_build', 'otio_lib')); sys.path.insert(0, os.path.join(R, 'core'))
import common
try: import opentimelineio as otio
except ImportError: otio = None
PROJ = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]) else os.path.join(R, '_build', 'home_xmlchk', 'proj')
OUT = tempfile.mkdtemp(prefix='otio_t_')


def run(script, *a):
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(R, 'core', script), '--project', PROJ] + list(a), capture_output=True, encoding='utf-8', errors='replace')
    assert r.returncode == 0, r.stdout[-500:] + r.stderr[-500:]


@unittest.skipUnless(otio and os.path.isdir(PROJ), '沒有 opentimelineio 或測試專案')
class Otio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = os.path.join(OUT, 'x.otio'); cls.x = os.path.join(OUT, 'p.xml')
        run('export_otio.py', '--out', cls.f); run('export_pr_stack.py', '--out', cls.x, '--cutlist', os.path.join(PROJ, 'speaker_switch', 'cutlist_final.json'))
        cls.tl = otio.adapters.read_from_file(cls.f)
        cls.cut = common.load_json(os.path.join(PROJ, 'speaker_switch', 'cutlist_final.json'))
        cls.xml = ET.parse(cls.x).getroot()
        cls.spec = common.load_spec(PROJ); cls.fps = common.fps_q(cls.spec)

    def test_counts(self):
        vt = [t for t in self.tl.tracks if t.kind == 'Video']; at = [t for t in self.tl.tracks if t.kind == 'Audio']
        xv = self.xml.findall('./sequence/media/video/track'); self.assertEqual(len(vt), len(xv))
        self.assertEqual(len(self.tl.tracks.markers), len(self.xml.findall('./sequence/marker')))
        for t, xt in zip(vt, xv): self.assertEqual(len([c for c in t if isinstance(c, otio.schema.Clip)]), len(xt.findall('clipitem')))
        self.assertEqual(len(at), 1)

    def test_total(self):
        total = sum(int(c['frames']) for c in self.cut['clips'])
        for t in self.tl.tracks: self.assertEqual(round(t.duration().to_frames() if False else t.duration().value), total)
        self.assertAlmostEqual(self.tl.duration().rate, float(self.fps), places=6)
        self.assertEqual(int(self.xml.find('./sequence/duration').text), total)

    def test_clips_vs_xml(self):
        vt = [t for t in self.tl.tracks if t.kind == 'Video']; xv = self.xml.findall('./sequence/media/video/track'); n = 0
        for t, xt in zip(vt, xv):
            want = [(int(ci.find('start').text), int(ci.find('end').text) - int(ci.find('start').text), int(ci.find('in').text), ci.find('enabled').text == 'TRUE') for ci in xt.findall('clipitem')]
            got = []
            for c in t:
                if isinstance(c, otio.schema.Clip):
                    st = t.range_of_child(c).start_time.value; tc0 = c.media_reference.available_range.start_time.value
                    got.append((int(st), int(c.source_range.duration.value), int(c.source_range.start_time.value - tc0), c.enabled))
            self.assertEqual(got, want); n += len(got)
        self.assertGreater(n, 0)

    def test_metadata_markers(self):
        k = self.tl.metadata['kacha']; self.assertEqual(k['fps']['num'], int(self.spec['output']['fps_num'])); self.assertIn('cutlist', k)
        m = self.tl.tracks.markers[0]; self.assertIn('kind', m.metadata['kacha']); self.assertIn(m.color, ('RED', 'BLUE', 'GREEN', 'ORANGE'))
        c = next(c for c in self.tl.tracks[0] if isinstance(c, otio.schema.Clip)); self.assertIn('reason', c.metadata['kacha'])

    def test_fcp7_adapter(self):                       # OTIO 自己轉 FCP7 XML 後與 premiere_stack.xml 比（僅供參考：enabled 差異允許）
        p = os.path.join(OUT, 'o.xml')
        try: otio.adapters.write_to_file(self.tl, p, 'fcp_xml')
        except Exception as e: self.skipTest('fcp_xml adapter 失敗：%s' % e)
        r = ET.parse(p).getroot(); a = r.findall('.//sequence/media/video/track'); b = self.xml.findall('./sequence/media/video/track')
        diff = 0
        for ta, tb in zip(a, b):
            sa = [(int(c.find('start').text), int(c.find('end').text)) for c in ta.findall('clipitem')]      # fcp_xml adapter 不輸出 enabled，所以比全部片段
            sb = [(int(c.find('start').text), int(c.find('end').text)) for c in tb.findall('clipitem')]
            diff += len(set(sa) ^ set(sb))
        print('\nFCP7 adapter 與 premiere_stack.xml 全部片段 start/end 差異（adapter 不輸出 enabled，不比啟用）：%d 段（adapter 軌數 %d vs %d）' % (diff, len(a), len(b)))


if __name__ == '__main__':
    try: unittest.main(argv=[sys.argv[0]], verbosity=2)
    finally:
        import shutil; shutil.rmtree(OUT, ignore_errors=True)
