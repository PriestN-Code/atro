"""N4：訪談家族素材重新連結的改寫（不需要影音）：多支一起換、相對路徑與改名、子專案素材 id、快取簽章保留聲道參數、mpv EDL 長度重算、代理檔改名。"""
import hashlib, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'core'))
import common


def mid(r): return 'm' + hashlib.sha1(r.encode('utf-8')).hexdigest()[:8]
def hk(p): return hashlib.sha1(os.path.normcase(os.path.abspath(p)).replace('\\', '/').encode('utf-8')).hexdigest()[:8]


class MediaRelink(unittest.TestCase):
    def test_apply(self):
        with tempfile.TemporaryDirectory() as d:
            d = os.path.realpath(d); old = os.path.join(d, 'old'); new = os.path.join(d, '外接碟', '素材'); P = os.path.join(d, 'proj'); C = os.path.join(P, '子專案', '正片')
            for x in (os.path.join(new, 'rec'), os.path.join(P, 'talk'), os.path.join(P, 'proxy'), os.path.join(P, 'preview'), os.path.join(C, '專案檔')): os.makedirs(x)
            for f in ('改名.MP4', 'B.MP4', 'rec/mix.wav'): open(os.path.join(new, f), 'w').write('x' * 10)
            oA, oB, oM = os.path.join(old, 'A.MP4'), os.path.join(old, 'B.MP4'), os.path.join(old, 'rec', 'mix.wav')
            nA, nB, nM = os.path.join(new, '改名.MP4'), os.path.join(new, 'B.MP4'), os.path.join(new, 'rec', 'mix.wav')
            spec = {'name': 'p', 'media': {'dir': old, 'audio_check': {'rec/mix.wav': {'silent': [-1]}}}, 'podcast': {'speakers': [{'name': 'K', 'camera': 'A.MP4', 'audio': {'file': oM}}], 'wide': {'camera': 'B.MP4'}, 'main_audio': {'file': oM}}}
            json.dump(spec, open(os.path.join(P, 'project.json'), 'w'))
            json.dump(dict(spec, parent={'root': '../..'}), open(os.path.join(C, 'project.json'), 'w'))
            json.dump({'clips': [{'media': mid('A.MP4'), 'abs': oA}]}, open(os.path.join(C, '專案檔', 'story.json'), 'w'))
            open(os.path.join(P, 'talk', 'lv_sync_cam_K.json.src'), 'w').write(oA + '|10|5|ch=|st=0')
            open(os.path.join(P, 'talk', 'lv_main.json.src'), 'w').write(oM + '|10|5')
            px = 'A_%s_p3.mp4' % hk(oA); open(os.path.join(P, 'proxy', px), 'w').write('v')
            json.dump({'cams': [{'source': 'A.MP4', 'proxy': 'proxy/' + px}]}, open(os.path.join(P, 'proxy', 'proxies.json'), 'w'))
            line = os.path.join(P, 'proxy', px).encode('utf-8'); mixb = oM.encode('utf-8')
            open(os.path.join(P, 'preview', 'cam_1.edl'), 'wb').write(b'# mpv EDL v0\n%' + str(len(line)).encode() + b'%' + line + b',0.86,10\n!new_stream\n%' + str(len(mixb)).encode() + b'%' + mixb + b',0,10\n')
            r = common.relink_apply(P, [{'old': oA, 'new': nA}, {'old': oB, 'new': nB}, {'old': oM, 'new': nM}])
            self.assertTrue(r['ok']); self.assertEqual(r['media_dir'], new)
            for pp in (P, C):
                j = json.load(open(os.path.join(pp, 'project.json')))
                self.assertEqual(j['media']['dir'], new); self.assertEqual(j['podcast']['speakers'][0]['camera'], '改名.MP4'); self.assertEqual(j['podcast']['main_audio']['file'], nM)
                self.assertIn('rec/mix.wav', j['media']['audio_check']); self.assertTrue(os.path.exists(os.path.join(pp, 'project.json.bak')))
            st = json.load(open(os.path.join(C, '專案檔', 'story.json')))['clips'][0]; self.assertEqual(st['media'], mid('改名.MP4')); self.assertEqual(st['abs'], nA)
            self.assertEqual(open(os.path.join(P, 'talk', 'lv_sync_cam_K.json.src')).read(), common.file_sig(nA) + '|ch=|st=0')   # 聲道參數留著＝快取照用
            npx = '改名_%s_p3.mp4' % hk(nA); self.assertTrue(os.path.exists(os.path.join(P, 'proxy', npx)))
            self.assertEqual(json.load(open(os.path.join(P, 'proxy', 'proxies.json')))['cams'][0], {'source': '改名.MP4', 'proxy': 'proxy/' + npx})
            e = open(os.path.join(P, 'preview', 'cam_1.edl'), 'rb').read().decode('utf-8')
            for p_ in (os.path.join(P, 'proxy', npx), nM): self.assertIn('%%%d%%%s,' % (len(p_.encode('utf-8')), p_), e)
            self.assertEqual([i for i in common.relink_items(P) if not i['exists']], [])

    def test_wrong_file_drops_cache(self):
        with tempfile.TemporaryDirectory() as d:
            d = os.path.realpath(d); P = os.path.join(d, 'p'); os.makedirs(os.path.join(P, 'talk')); n = os.path.join(d, 'other.wav'); open(n, 'w').write('y')
            o = os.path.join(d, 'gone', 'mix.wav'); json.dump({'media': {'dir': ''}, 'podcast': {'main_audio': {'file': o}}}, open(os.path.join(P, 'project.json'), 'w'))
            open(os.path.join(P, 'talk', 'lv_main.json.src'), 'w').write(o + '|3|4')
            r = common.relink_apply(P, [{'old': o, 'new': n, 'same': False}])
            self.assertTrue(r['ok']); self.assertFalse(os.path.exists(os.path.join(P, 'talk', 'lv_main.json.src')))
            self.assertEqual(json.load(open(os.path.join(P, 'project.json')))['podcast']['main_audio']['file'], n)

    def test_all_offline_keeps_story_and_shell_skips_onboard(self):
        """offblank：子專案素材全離線 → reel_data 回 media 空、story 還在（不是新專案）；shell.js 只有「素材和故事都空」才顯示新手空白頁。"""
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            d = os.path.realpath(d); C = os.path.join(d, 'c'); os.makedirs(os.path.join(C, '專案檔'))
            json.dump({'name': 'c', 'media': {'dir': os.path.join(d, 'gone'), 'glob': '*.MP4'}, 'output': {'width': 1920, 'height': 1080, 'fps_num': 30, 'fps_den': 1}}, open(os.path.join(C, 'project.json'), 'w'))
            json.dump({'version': 1, 'fps': 30, 'story': [{'id': 's1', 'media': mid('A.MP4'), 'source': 'A.MP4', 'in_s': 0, 'out_s': 2, 'speed': 1}]}, open(os.path.join(C, '專案檔', 'story.json'), 'w'))
            r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'core', 'reel_data.py'), '--project', C, '--no-thumbs'], capture_output=True, text=True, encoding='utf-8')
            j = json.loads(r.stdout); self.assertEqual(j['media'], []); self.assertEqual(len(j['story']), 1)
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'desktop', 'reel', 'shell.js'), encoding='utf-8').read()
        self.assertIn("if (!j.media.length && !j.story.length) { overlaySpan(true); setDrawer('bin');", src)


if __name__ == '__main__': unittest.main()
