"""ivfix（2026-12-03，依 knowledge/研究_訪談實用化與交給一般時間軸_2026-12-03.md §二 卡點 3、4）。
python -I -X utf8 tests/test_ivfix.py   （需要 numpy：~/venvs/editdesk/bin/python；介面那兩項需要 node）
夾具全合成（60 秒）：主混音、兩軌講話者、全景 640×360 30 格（有聲）、特寫 A 1280×720 23.976（有聲）、特寫 B（沒有音軌）。
- 3 機位影片沒有音軌：影音對齊停在「請你決定」（結束碼 3、reason=no_audio），不丟程式錯誤、不寫任何偏移；忽略／手動偏移可以繼續；
  選時間碼但沒有時間碼＝再問；沒有音軌的全景（含自動混音）不掛；唯一的聲音來源沒有音軌＝白話訊息；機位判斷跳過那台
- 4 新訪談專案輸出規格照全景機，規格不一樣的機位記一行；空白專案第一次指定機位也照做、改過規格的不動；
  切版面／重開專案不把它改回 4K 23.976（desktop/main.js outSync）；確認視窗標黃那一行
- 字幕專案（直式 30 格、橫式 30 格、4K 23.976；新舊）：開專案不動輸出規格，切去短片再回來照素材還原"""
import json, os, shutil, subprocess, sys, tempfile, unittest, wave
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import pubtree
import common as C
FF = C.load_tools().get('ffmpeg', 'ffmpeg')
CORE = os.path.join(ROOT, 'core'); PY = sys.executable; SR = 16000; DUR = 60


def voice(seed):
    """像輪流講話：隨機長短的發聲段（起伏音調＋雜訊），其他是底噪"""
    rng = np.random.default_rng(seed); x = rng.normal(0, 10 ** (-75 / 20), DUR * SR); t = rng.uniform(0.2, 1.5)
    while t < DUR - 0.5:
        d = rng.uniform(0.3, 2.0); i, j = int(t * SR), int(min(DUR, t + d) * SR); k = np.arange(j - i)
        x[i:j] += (0.1 * np.sin(2 * np.pi * (140 + 70 * seed) * k / SR) + rng.normal(0, 0.03, j - i)) * rng.uniform(0.4, 1.4)
        t += d + rng.uniform(0.4, 2.2)
    return x


def wav(path, x):
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(x, -1, 1) * 32767).astype('<i2').tobytes())


def video(path, size, rate, sound=None):
    cmd = [FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=%s:r=%s:d=%d' % (size, rate, DUR)]
    if sound: cmd += ['-i', sound, '-c:a', 'aac', '-shortest']
    subprocess.run(cmd + ['-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', path], check=True)


def run(script, *a, home):
    env = dict(os.environ, EDITDESK_HOME=home, HOME=home)
    return subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(CORE, script)] + list(a), capture_output=True, text=True, encoding='utf-8', cwd=ROOT, env=env)


def row(rel, role, speaker=''): return {'rel': rel, 'role': role, 'speaker': speaker, 'channel': None}


OUTSYNC_JS = r"""
const fs=require('fs'),path=require('path'),ZONE=process.argv[1],P=process.argv[2];
const src=fs.readFileSync(path.join(ZONE,'desktop/main.js'),'utf8');
const a=src.indexOf('const OUT_GROUPS'),b=src.indexOf('function outNow(');
const readJson=f=>{try{return JSON.parse(fs.readFileSync(f,'utf8'))}catch(e){return null}},log=()=>{};
const outSync=new Function('fs','path','ZONE','readJson','log','AS',src.slice(a,b)+';return outSync')(fs,path,ZONE,readJson,log,require(path.join(ZONE,'desktop','autosave.js')));
console.log(JSON.stringify(JSON.parse(process.argv[3]).map(([m,w])=>{outSync(P,m,w);const o=readJson(path.join(P,'project.json')).output;return [o.width,o.height,o.fps_num,o.fps_den].join()})));
"""


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='ivfix_'); m = cls.media = os.path.join(cls.tmp, 'media'); os.makedirs(m)
        a, b = voice(1), voice(2); p = lambda n: os.path.join(m, n)
        wav(p('master_mix.wav'), a + b); wav(p('track_a.wav'), a); wav(p('track_b.wav'), b)
        video(p('wide.mp4'), '640x360', '30', p('master_mix.wav')); video(p('camA.mp4'), '1280x720', '24000/1001', p('track_a.wav'))
        video(p('camB.mp4'), '640x360', '30'); video(p('mutewide.mp4'), '640x360', '30'); video(p('camC.mp4'), '640x360', '30', p('track_b.wav'))

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def make(self, items, name):
        f = os.path.join(self.tmp, name + '.json'); json.dump({'items': items}, open(f, 'w'))
        r = run('new_project.py', '--media', self.media, '--mode', 'talk', '--name', name, '--dir', os.path.join(self.tmp, 'projects'), '--assign', f, home=self.tmp)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr); res = json.loads(r.stdout.strip().splitlines()[-1])
        return res['project'], res

    def spec(self, p): return C.load_json(os.path.join(p, 'project.json'))

    def sync(self, p, fix=None):
        if fix is not None:
            s = self.spec(p); s['podcast']['sync_fix'] = fix; C.save_json(os.path.join(p, 'project.json'), s)
        return run('av_sync.py', '--project', p, '--write', home=self.tmp)

    def std(self, name, wide='wide.mp4', main=True, extra=()):
        its = [row(wide, 'wide'), row('camA.mp4', 'close', '甲'), row('camB.mp4', 'close', '乙'), row('track_a.wav', 'speaker', '甲'), row('track_b.wav', 'speaker', '乙')]
        if main: its.append(row('master_mix.wav', 'main'))
        return self.make(its + list(extra), name)


class MuteCamera(Base):
    def test_goes_on_then_choices(self):
        p, _ = self.std('mute'); un = lambda: self.spec(p)['podcast'].get('sync_unsure') or {}
        r = self.sync(p); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertNotIn('Traceback', r.stderr)
        self.assertEqual([(k, x['why'], x['file']) for k, x in un().items()], [('乙', 'no_audio', 'camB.mp4')])
        r = self.sync(p, {'乙': {'mode': 'tc'}}); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertEqual(un()['乙']['why'], 'tc_unsynced')      # 沒有時間碼 → 還是待確認
        r = self.sync(p, {'乙': {'mode': 'ignore'}}); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertEqual(un(), {})
        res = C.load_json(os.path.join(p, 'talk', 'av_sync.json')); self.assertTrue(res['乙']['ignored']); self.assertTrue(res['甲']['reliable'] and res['wide']['reliable'])
        r = self.sync(p, {'乙': {'mode': 'offset', 'offset_s': -0.4}}); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertEqual(un(), {})
        self.assertEqual(next(s for s in self.spec(p)['podcast']['speakers'] if s['name'] == '乙')['camera_offset_s'], -0.4)

    @unittest.skipUnless(C.am_available(), '略過：沒有自動混音引擎')
    def test_mute_wide_and_automix(self):
        for name, main in (('mw', True), ('mwauto', False)):
            p, _ = self.std(name, wide='mutewide.mp4', main=main)
            r = self.sync(p); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertNotIn('Traceback', r.stderr)
            self.assertEqual(sorted(self.spec(p)['podcast']['sync_unsure']), sorted(['wide', '乙']))
            r = self.sync(p, {'wide': {'mode': 'ignore'}, '乙': {'mode': 'ignore'}}); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_only_sound_source_is_mute(self):
        p, _ = self.make([row('mutewide.mp4', 'wide')], 'nosound')
        r = self.sync(p); self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertNotIn('Traceback', r.stderr); self.assertIn('沒有聲音軌', r.stderr)

    @pubtree.skip_if_missing('core/cam_assign.py')      # 保密模組，公開樹沒有（公開版走 atro-alg，由 test_alg_prepare／algcmp 管）
    def test_cam_check_skips_mute(self):
        p, _ = self.std('cc', extra=[row('camC.mp4', 'close', '')])
        self.assertEqual(self.sync(p, {'乙': {'mode': 'ignore'}}).returncode, 0)
        r = run('cam_assign.py', '--project', p, '--write', home=self.tmp)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertIn('camB.mp4', r.stderr); self.assertNotIn('Traceback', r.stderr)
        self.assertEqual(next(s for s in self.spec(p)['podcast']['speakers'] if s['name'] == '乙')['camera'], 'camB.mp4')
        p, _ = self.std('cc3', extra=[row('camC.mp4', 'close', '丙'), row('master_mix.wav', 'speaker', '丙')])     # 剩兩位、兩台有聲 → 照樣判斷
        self.assertEqual(self.sync(p, {'乙': {'mode': 'ignore'}}).returncode, 0)
        r = run('cam_assign.py', '--project', p, '--write', home=self.tmp); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = C.load_json(os.path.join(p, 'talk', 'cam_assign.json')); self.assertEqual(sorted(out['best']), ['丙', '甲']); self.assertNotIn('camB.mp4', out['best'].values())
        self.assertEqual(next(s for s in self.spec(p)['podcast']['speakers'] if s['name'] == '乙')['camera'], 'camB.mp4')


class OutputSpec(Base):
    def test_follows_wide(self):
        p, res = self.std('spec'); s = self.spec(p); o = s['output']
        self.assertEqual((o['width'], o['height'], o['fps_num'], o['fps_den']), (640, 360, 30, 1))
        self.assertEqual(s['output_talk']['src'], 'wide.mp4')
        n = [x for x in res['notes'] if '機位規格不一致' in x]; self.assertEqual(len(n), 1); self.assertIn('camA.mp4（1280×720、23.976 fps）', n[0]); self.assertNotIn('camB', n[0]); self.assertIn(n[0], s['notes'])

    def test_ntsc_close_without_wide_and_no_video(self):
        p, res = self.make([row('camA.mp4', 'close', '甲'), row('track_a.wav', 'speaker', '甲')], 'close'); o = self.spec(p)['output']
        self.assertEqual((o['width'], o['height'], o['fps_num'], o['fps_den']), (1280, 720, 24000, 1001))
        self.assertFalse([x for x in res['notes'] if '機位規格不一致' in x])
        p, _ = self.make([row('track_a.wav', 'speaker', '甲')], 'audio'); s = self.spec(p)
        self.assertEqual((s['output']['width'], s['output']['fps_num']), (3840, 24000)); self.assertNotIn('output_talk', s)

    def test_blank_project_first_assign(self):
        for name, edit, want in (('blank', False, (640, 30)), ('blankedit', True, (1920, 24000))):
            p, _ = self.make([row('track_a.wav', 'speaker', '甲')], name)
            if edit: s = self.spec(p); s['output'].update(width=1920, height=1080); C.save_json(os.path.join(p, 'project.json'), s)
            f = os.path.join(self.tmp, name + '2.json'); json.dump({'items': [row('wide.mp4', 'wide'), row('track_a.wav', 'speaker', '甲')]}, open(f, 'w'))
            r = run('new_project.py', '--rescan', '--project', p, '--assign', f, home=self.tmp); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            o = self.spec(p)['output']; self.assertEqual((o['width'], o['fps_num']), want)

    @unittest.skipUnless(shutil.which('node'), '需要 node')
    def test_layout_switch_keeps_source_spec(self):
        p, _ = self.std('sw')
        self.assertEqual(self.switches(p, [['talk', 'open'], ['reel', 'switch'], ['talk', 'switch'], ['talk', 'open']]), ['640,360,30,1', '1080,1920,30,1', '640,360,30,1', '640,360,30,1'])

    @unittest.skipUnless(shutil.which('node'), '需要 node')
    def test_subtitle_project_keeps_source_spec(self):
        steps = [['reel', 'open'], ['talk', 'open'], ['reel', 'switch'], ['reel', 'open'], ['talk', 'switch'], ['talk', 'open']]
        cases = (('vert30', '1080x1920', '30', '1080,1920,30,1'), ('wide30', '1920x1080', '30', '1920,1080,30,1'), ('uhd', '3840x2160', '24000/1001', '3840,2160,24000,1001'))
        sound = os.path.join(self.media, 'track_a.wav')
        for name, size, rate, want in cases:
            src = os.path.join(self.tmp, name + '.mp4'); video(src, size, rate, sound)
            r = run('new_project.py', '--sub', src, '--dir', os.path.join(self.tmp, 'subs'), home=self.tmp); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            p = json.loads(r.stdout.strip().splitlines()[-1])['project']
            for old in (False, True):                                       # old＝這次修之前建的字幕專案（沒有 output_talk）
                s = self.spec(p); s['output'] = dict(s['output'], **dict(zip(('width', 'height', 'fps_num', 'fps_den'), map(int, want.split(',')))))
                if old: s.pop('output_talk', None)
                C.save_json(os.path.join(p, 'project.json'), s)
                got = self.switches(p, steps); reel = got[2]
                self.assertEqual(got, [want, want, reel, reel, want, want], (name, old))
                if old:                                                     # 沒記過素材規格又沒去過短片：切回訪談／字幕版面也不動
                    s = self.spec(p); s.pop('output_talk', None); C.save_json(os.path.join(p, 'project.json'), s)
                    self.assertEqual(self.switches(p, [['talk', 'switch'], ['talk', 'open']]), [want, want])
        src_js = open(os.path.join(ROOT, 'desktop', 'main.js'), encoding='utf-8').read()
        self.assertIn("(!sub || subSpec(PROJECT)) && /^(console|page|menu)$/", src_js)           # 短片切回字幕版面也要還原

    def switches(self, p, steps):
        r = subprocess.run(['node', '-e', OUTSYNC_JS, ROOT, p, json.dumps(steps)], capture_output=True, text=True, encoding='utf-8'); self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    @unittest.skipUnless(shutil.which('node'), '需要 node')
    def test_confirm_window_warning(self):
        js = r"""
const s=require('fs').readFileSync(process.argv[1],'utf8'),a=s.indexOf('function specWarn()'),b=s.indexOf('\n}\n',a)+3;
const LC={t:k=>k==='shared.x.sepList'?'、':k};
const f=new Function('MODE','EDIT','ROWS','TX','LC',s.slice(a,b)+';return specWarn()');
const TX={specOdd:l=>'old:'+l,specOddNew:(x,l)=>x+'|'+l},v=(name,role,w,h,fps)=>({kind:'video',name,role,w,h,fps});
const W=v('w','wide',640,360,30),A=v('a','close',1280,720,23.976),S=v('s','close',640,360,30),U=v('u','unused',320,240,25);
console.log(JSON.stringify([f('talk',false,[A,W,U],TX,LC),f('talk',true,[W,A],TX,LC),f('talk',false,[W,S,U],TX,LC),f('reel',false,[W,A],TX,LC)]));
"""
        r = subprocess.run(['node', '-e', js, os.path.join(ROOT, 'desktop', 'mediamap.html')], capture_output=True, text=True, encoding='utf-8'); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), ['640×360 30fps|a 1280×720 23.976fps', 'old:a 1280×720 23.976fps', '', ''])


if __name__ == '__main__': unittest.main(verbosity=2, warnings='ignore')
