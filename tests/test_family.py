# -*- coding: utf-8 -*-
"""專案＋子專案資料層（F1，knowledge/設計_專案與子專案_2026-12-04.md）。
夾具全部用 ffmpeg 現做：訪談母專案（全景＋兩台特寫，聲音 200 Hz；主混音是雙聲道錄音檔，指定右聲道＝1000 Hz → 要走 talk/main_aligned.wav）、對時偏移、剪輯清單（第一段黑畫面）。
  1. CLI 建直式子專案：資料夾結構、parent／family、共用段、時間軸轉換；母專案只多 family、先留備份
  2. 子專案跑 reel_data／reel_edit validate／reel_render／reel_xml／make_proxies --reel／run_pipeline --list／build_logic_page：
     素材與對時用母專案的、代理檔與主混音對齊檔在母專案、子專案沒有自己的 talk/ proxy/；成片聲音是主混音的 1000 Hz
  3. 母專案改對時 → family_sync 重抄（先備份），子專案自己加的素材保留；重新掃描／改講話者在子專案裡被擋
  4. 從子專案建子專案、同名加序號、列出（來源改過＝changed）、刪除（移垃圾桶；裡面有素材＝拒絕）
  5. 舊專案：沒有子專案的專案 parent_root＝自己、同步／列出不寫任何檔、主混音對齊檔照舊在自己的 talk/
執行：~/venvs/editdesk/bin/python -I tests/test_family.py（要 ffmpeg、numpy、Pillow）"""
import hashlib, json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C
try:
    import numpy as np
    from PIL import Image
    FF = C.load_tools()['ffmpeg']; HAS = bool(shutil.which(FF) or os.path.exists(FF))
except Exception:
    HAS = False


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
    if r.returncode != 0: raise RuntimeError(' '.join(map(str, cmd[:8])) + '\n' + r.stdout[-1000:] + r.stderr[-1000:])
    return r.stdout


def core(script, *args, ok=True, env=None):
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', script)] + list(args), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=900,
                       env=dict(os.environ, **(env or {})))
    if ok and r.returncode != 0: raise RuntimeError(script + ' ' + ' '.join(args) + '\n' + r.stdout[-1500:] + r.stderr[-1500:])
    return r


def last(r):
    return json.loads([l for l in r.stdout.splitlines() if l.startswith('{')][-1])


def rj(*p):
    with open(os.path.join(*p), encoding='utf-8') as f: return json.load(f)


def wj(obj, *p):
    f = os.path.join(*p); os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f, 'w', encoding='utf-8') as h: json.dump(obj, h, ensure_ascii=False, indent=1)


def tree(d):
    out = {}
    for root, _, files in os.walk(d):
        for n in files:
            p = os.path.join(root, n)
            with open(p, 'rb') as f: out[os.path.relpath(p, d)] = hashlib.md5(f.read()).hexdigest()
    return out


def peak_hz(path):
    raw = subprocess.run([FF, '-v', 'error', '-i', path, '-map', '0:a:0', '-ac', '1', '-ar', '8000', '-f', 's16le', '-'], capture_output=True, timeout=120).stdout
    x = np.frombuffer(raw, np.int16).astype(float)
    s = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return float(np.argmax(s) * 8000 / len(x))


def make_media(d):
    os.makedirs(d)
    for name, col in (('wide.mp4', '0x303030'), ('camA.mp4', '0x2040a0'), ('camB.mp4', '0x208040')):
        sh([FF, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=%s:s=640x360:r=30:d=12' % col, '-f', 'lavfi', '-i', 'sine=f=200:d=12:sample_rate=48000',
            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', os.path.join(d, name)])
    sh([FF, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=mono', '-f', 'lavfi', '-i', 'sine=f=1000:d=12:sample_rate=48000',
        '-filter_complex', '[0][1]join=inputs=2:channel_layout=stereo', '-t', '12', '-c:a', 'pcm_s16le', os.path.join(d, 'REC.wav')])


def make_parent(d, media):
    """訪談母專案（手寫 project.json：輸出 1280×720、30 fps）。"""
    spec = rj(ROOT, 'core', 'project_template_talk.json'); spec.pop('_template', None)
    spec.update(name='小美訪談', mode='訪談長片', language='zh')
    spec['output'].update(width=1280, height=720, fps_num=30, fps_den=1); spec['output_talk'] = {'width': 1280, 'height': 720, 'fps_num': 30, 'fps_den': 1}
    spec['media'] = {'dir': media.replace('\\', '/'), 'glob': '*.mp4'}
    spec['podcast']['speakers'] = [{'name': '甲', 'audio': {'file': ''}, 'camera': 'camA.mp4', 'camera_offset_s': 1.0},
                                   {'name': '乙', 'audio': {'file': ''}, 'camera': 'camB.mp4', 'camera_offset_s': 0.75}]
    spec['podcast']['wide'] = {'camera': 'wide.mp4', 'offset_s': 0.5}
    spec['podcast']['main_audio'] = {'file': os.path.join(media, 'REC.wav').replace('\\', '/'), 'channels': [1]}
    spec.setdefault('captions', {})['glossary'] = ['小美']
    wj(spec, d, 'project.json'); wj({'params': {}, 'modules': {}}, d, 'logic.json')
    clips = [{'id': 1, 'source': None, 'in_s': 0.0, 'frames': 15, 'camera': 'blank'},
             {'id': 2, 'source': 'camA.mp4', 'in_s': 2.0, 'frames': 60, 'camera': '甲', 'speaker': '甲'},
             {'id': 3, 'source': 'wide.mp4', 'in_s': 3.5, 'frames': 60, 'camera': 'wide'},
             {'id': 4, 'source': 'camB.mp4', 'in_s': 5.75, 'frames': 60, 'camera': '乙', 'speaker': '乙'}]
    wj({'version': 1, 'start_s': 0.0, 'clips': clips}, d, 'speaker_switch', 'cutlist_final.json')
    # 訪談流程做好的代理檔（拿原檔當代理）＋逐字稿
    os.makedirs(os.path.join(d, 'proxy')); shutil.copy(os.path.join(media, 'camA.mp4'), os.path.join(d, 'proxy', 'camA.mp4'))
    wj({'spec': 1, 'cams': [{'key': '甲', 'source': 'camA.mp4', 'proxy': 'proxy/camA.mp4'}]}, d, 'proxy', 'proxies.json')
    wj([{'s': 0.0, 'e': 1.0, 'text': '你好'}], d, 'talk', 'transcript_mix.json')


@unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
class Family(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = os.path.realpath(tempfile.mkdtemp(prefix='family_'))
        cls.media = os.path.join(cls.tmp, '素材'); make_media(cls.media)
        cls.root = os.path.join(cls.tmp, '20261204_小美訪談'); make_parent(cls.root, cls.media)
        cls.media_before = tree(cls.media); cls.parent_pj = rj(cls.root, 'project.json')
        cls.res = last(core('new_project.py', '--family-create', '--project', cls.root, '--name', 'IG_金句01', '--size', '1080x1920', '--fps', '30'))
        cls.child = os.path.normpath(cls.res['project'])

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_1_structure(self):
        self.assertEqual(self.child, os.path.join(self.root, '子專案', 'IG_金句01'))
        pj = rj(self.child, 'project.json')
        self.assertEqual((pj['output']['width'], pj['output']['height'], pj['output']['fps_num'], pj['output']['target_enabled']), (1080, 1920, 30, False))
        self.assertIn('REEL', pj['mode']); self.assertEqual(pj['parent']['root'], '../..'); self.assertEqual(pj['parent']['from'], 'talk')
        self.assertEqual(pj['podcast'], self.parent_pj['podcast']); self.assertEqual(pj['media']['dir'], self.parent_pj['media']['dir'])
        self.assertEqual(pj['captions'], {'glossary': ['小美']}); self.assertNotIn('sub', pj)
        st = rj(self.child, '專案檔', 'story.json')['story']
        self.assertEqual([(s['source'], s['in_s'], s['out_s']) for s in st], [('camA.mp4', 2.0, 4.0), ('wide.mp4', 3.5, 5.5), ('camB.mp4', 5.75, 7.75)])
        self.assertEqual((self.res['clips'], self.res['skipped']), (3, 1))
        now = rj(self.root, 'project.json')
        self.assertEqual(now.pop('family'), {'v': 1, 'last': 'IG_金句01'}); self.assertEqual(now, self.parent_pj)
        self.assertEqual(rj(self.root, 'project.before_family.json'), self.parent_pj)
        self.assertEqual(C.parent_root(self.child), self.root); self.assertEqual(C.parent_root(self.root), self.root)
        self.assertEqual(C.export_base(self.child), '小美訪談_IG_金句01'); self.assertEqual(C.export_base(self.root), '小美訪談')

    def test_2_child_runs_with_parent_resources(self):
        d = last(core('reel_data.py', '--project', self.child, '--no-thumbs'))
        by = {os.path.basename(m['rel']): m for m in d['media']}
        self.assertEqual(sorted(by), ['camA.mp4', 'camB.mp4', 'wide.mp4'])
        self.assertEqual(os.path.normpath(by['camA.mp4']['proxy']), os.path.join(self.root, 'proxy', 'camA.mp4'))
        self.assertEqual([by[n]['cam_offset'] for n in ('camA.mp4', 'wide.mp4', 'camB.mp4')], [1.0, 0.5, 0.75])
        aligned = os.path.join(self.root, 'talk', 'main_aligned.wav')
        self.assertEqual(os.path.normpath(d['main_audio']['file']), aligned); self.assertTrue(os.path.isfile(aligned))
        self.assertEqual(len(d['story']), 3); self.assertFalse([w for w in d['warnings'] if '目標' in w], d['warnings'])
        self.assertEqual(d['target']['seconds'], 0)
        tq = os.path.join(self.tmp, 't.json'); wj({'op': 'target', 'seconds': 30}, tq)
        keep = rj(self.child, 'project.json')
        self.assertTrue(last(core('reel_edit.py', '--project', self.child, '--file', tq))['ok'])
        self.assertEqual(last(core('reel_data.py', '--project', self.child, '--no-thumbs'))['target']['seconds'], 30)
        wj(keep, self.child, 'project.json')
        core('make_proxies.py', '--project', self.child, '--reel', '--auto', env={'EDITDESK_DECODE_MAX': '1'})
        self.assertNotIn(by['camA.mp4']['id'] + '.mp4', os.listdir(os.path.join(self.child, '暫存', 'proxy')))     # 母專案做過的機位不重做
        req = os.path.join(self.tmp, 'v.json'); wj({'op': 'validate', 'story': d['story']}, req)
        self.assertTrue(last(core('reel_edit.py', '--project', self.child, '--file', req))['ok'])
        out = last(core('reel_render.py', '--project', self.child, env={'EDITDESK_REEL_ENC': 'cpu'}))
        self.assertTrue(out['ok'], out)
        mp4 = [f for f in os.listdir(os.path.join(self.child, 'exports')) if f.endswith('_reel.mp4')]
        self.assertEqual(len(mp4), 1); self.assertAlmostEqual(peak_hz(os.path.join(self.child, 'exports', mp4[0])), 1000, delta=5)   # 主混音，不是機內聲 200 Hz
        xml = last(core('reel_xml.py', '--project', self.child, '--format', 'both'))
        self.assertTrue(xml['ok']); base = '小美訪談_IG_金句01'                                   # 匯出檔名＝母_子（影片、XML、FCPXML、輸出視窗預設檔名）
        self.assertEqual(mp4, [base + '_reel.mp4'])
        for n in (base + '_reel_premiere.xml', base + '_reel.fcpxml'): self.assertTrue(os.path.isfile(os.path.join(self.child, 'exports', n)), n)
        self.assertEqual(last(core('export_info.py', '--project', self.child, '--layout', 'reel'))['base'], base)
        core('run_pipeline.py', '--project', self.child, '--list'); core('build_logic_page.py', '--project', self.child)
        self.assertTrue(os.path.isfile(os.path.join(self.child, 'logic_console.html')))
        for n in ('talk', 'proxy', '子專案'): self.assertFalse(os.path.exists(os.path.join(self.child, n)), n)
        self.assertEqual({k: v for k, v in tree(self.media).items() if not k.endswith('.xmp')}, self.media_before)      # 原始素材沒動

    def test_3_sync_and_locks(self):
        self.assertEqual(C.family_sync(self.child), {'member': True, 'found': True, 'changed': False})
        extra = os.path.join(self.tmp, 'intro.mp4'); shutil.copy(os.path.join(self.media, 'wide.mp4'), extra)
        core('cam_override.py', '--project', self.child, '--add-media', json.dumps([extra]))
        before = rj(self.root, 'project.json')
        keepf = {f: rj(self.root, f) for f in ('speaker_switch/cutlist_final.json', 'proxy/proxies.json')}      # 母專案改名會改到的檔，測完放回
        try:
            p = json.loads(json.dumps(before)); p['podcast']['wide']['offset_s'] = 0.9; p['captions']['glossary'] = ['小美', '小安']; wj(p, self.root, 'project.json')
            self.assertTrue(C.family_sync(self.child)['changed'])
            c = rj(self.child, 'project.json')
            self.assertEqual(c['podcast']['wide']['offset_s'], 0.9); self.assertEqual(c['captions']['glossary'], ['小美', '小安']); self.assertEqual(c['media']['extra'], [extra.replace('\\', '/')])
            self.assertTrue(os.path.isfile(os.path.join(self.child, 'project.before_family_sync.json')))
            keep = rj(self.child, 'project.json')
            r = last(core('new_project.py', '--project', self.child, '--rescan')); self.assertTrue(r['skipped'])
            af = os.path.join(self.tmp, 'assign.json'); wj({'items': []}, af)
            self.assertIn('子專案', last(core('new_project.py', '--project', self.child, '--rescan', '--assign', af))['error'])
            self.assertFalse(last(core('cam_override.py', '--project', self.child, '--add-speaker', '丙'))['ok'])
            self.assertFalse(last(core('rename_speaker.py', '--project', self.child, '--from', '甲', '--to', '丙', ok=False))['ok'])
            self.assertEqual(rj(self.child, 'project.json'), keep)
            core('rename_speaker.py', '--project', self.root, '--from', '甲', '--to', '丙')
            self.assertEqual(rj(self.child, 'project.json'), keep)                                     # 改名不直接寫子專案…
            self.assertTrue(C.family_sync(self.child)['changed']); self.assertEqual(rj(self.child, 'project.json')['podcast']['speakers'][0]['name'], '丙')   # …開啟時重抄
        finally:
            wj(before, self.root, 'project.json'); C.family_sync(self.child)
            for f, v in keepf.items(): wj(v, self.root, f)

    def test_4_from_child_list_delete(self):
        wj({'audio': {'loudnorm': False}, 'captions': {'enabled': False}}, self.child, '專案檔', 'settings.json')
        a = C.family_create(self.child, name='IG_金句01')                                              # 來源＝目前這個子專案、同名加序號
        b = C.family_create(self.root, source='talk')                                                   # 沒給名稱／格式＝正片、照訪談
        try:
            self.assertEqual((a['folder'], a['from'], b['folder'], b['name']), ('IG_金句01 2', 'IG_金句01', '正片', '正片'))
            o = rj(b['project'], 'project.json')['output']; self.assertEqual((o['width'], o['height'], o['fps_num']), (1280, 720, 30))
            self.assertEqual(rj(a['project'], '專案檔', 'settings.json'), {'audio': {'loudnorm': False}})        # 聲音帶過去、字幕樣式不帶
            w = C.family_create(a['project'], name='橫版', size=(1920, 1080))
            self.assertEqual(w['from'], 'IG_金句01 2')
            lst = last(core('new_project.py', '--family-list', '--project', a['project']))
            self.assertEqual(lst['root'], self.root)
            m = {x['folder']: x for x in lst['members']}; self.assertEqual(sorted(m), sorted(['IG_金句01', 'IG_金句01 2', '正片', '橫版']))
            self.assertEqual([m[k]['changed'] for k in sorted(m)], [False] * 4)
            cl = os.path.join(self.root, 'speaker_switch', 'cutlist_final.json'); orig = rj(cl)
            wj(dict(orig, edited='x'), cl)
            self.assertTrue({x['folder']: x for x in C.family_list(self.root)['members']}['正片']['changed']); wj(orig, cl)

            gone = os.path.join(self.tmp, 'trash'); os.makedirs(gone, exist_ok=True)
            fake = lambda p: shutil.move(p, os.path.join(gone, os.path.basename(p)))
            for bad in (self.root, self.media, self.tmp): self.assertRaises(C.FamilyError, C.family_delete, bad, fake)
            pj = rj(w['project'], 'project.json'); keep = json.loads(json.dumps(pj))
            raw = os.path.join(w['project'], 'raw.mp4'); shutil.copy(os.path.join(self.media, 'wide.mp4'), raw)
            pj['media']['extra'] = [raw]; wj(pj, w['project'], 'project.json')
            self.assertRaises(C.FamilyError, C.family_delete, w['project'], fake); self.assertTrue(os.path.isfile(raw))
            wj(keep, w['project'], 'project.json')

            def broken(p): raise C.FamilyError('垃圾桶壞了')
            self.assertRaises(C.FamilyError, C.family_delete, w['project'], broken); self.assertTrue(os.path.isdir(w['project']))
            C.family_delete(w['project'], fake)
            self.assertFalse(os.path.exists(w['project'])); self.assertEqual(rj(self.root, 'project.json')['family']['last'], '')
        finally:
            for x in (a, b): shutil.rmtree(x['project'], ignore_errors=True)

    def test_5_old_project_unchanged(self):
        old = os.path.join(self.tmp, '20261101_舊訪談'); make_parent(old, self.media)
        before = tree(old)
        self.assertEqual(C.parent_root(old), old); self.assertEqual(C.family_locked(old), '')
        self.assertEqual(C.family_sync(old), {'member': False, 'found': False, 'changed': False}); self.assertEqual(C.family_list(old)['members'], [])
        self.assertRaises(C.FamilyError, C.family_delete, old, lambda p: self.fail('不該刪'))
        self.assertEqual(tree(old), before)
        self.assertEqual(C.main_audio(C.load_spec(old), old), os.path.join(old, 'talk', 'main_aligned.wav'))
        self.assertTrue(os.path.isfile(os.path.join(old, 'talk', 'main_aligned.wav')))
        self.assertEqual(C.export_base(old), '舊訪談')

    def test_6_orphan_and_errors(self):
        alone = os.path.join(self.tmp, '搬走的'); shutil.copytree(self.child, alone)
        self.assertEqual(C.parent_root(alone), alone); self.assertEqual(C.family_sync(alone), {'member': True, 'found': False, 'changed': False})
        self.assertRaises(C.FamilyError, C.family_create, alone)
        self.assertEqual(len(last(core('reel_data.py', '--project', alone, '--no-thumbs'))['story']), 3)      # 單獨拿走仍是能開的影片剪輯專案
        nocut = os.path.join(self.tmp, '20261101_沒清單'); make_parent(nocut, self.media); os.remove(os.path.join(nocut, 'speaker_switch', 'cutlist_final.json'))
        before = tree(nocut)
        r = core('new_project.py', '--family-create', '--project', nocut, ok=False); self.assertEqual(r.returncode, 1); self.assertIn('剪輯清單', last(r)['error'])
        self.assertEqual(tree(nocut), before); self.assertFalse(os.path.exists(os.path.join(nocut, '子專案')))
        self.assertIn('格式', last(core('new_project.py', '--family-create', '--project', nocut, '--size', 'abc', ok=False))['error'])

    def test_7_scan_skips_family_dir(self):
        self.assertFalse(C.scan_dir_ok(['子專案'], True)); self.assertTrue(C.scan_dir_ok(['子專案'], False))


if __name__ == '__main__':
    unittest.main(verbosity=2)
