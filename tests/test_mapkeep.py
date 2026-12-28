"""確認素材對應重開：沒有改就按確定＝什麼都不動；自動人物對應、時間軸拖放／刪軌之後視窗看到的是現況；只改一列時其他的不壞。
python -I -X utf8 tests/test_mapkeep.py   （需要 numpy、ffmpeg、node；不載辨識模型、不開 App。視窗跑的是真的 desktop/mediamap.html 腳本）"""
import hashlib, itertools, json, os, random, shutil, subprocess, sys, tempfile, unittest
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import common as C
import alg_prepare as AP
from test_rec_join import wav, noise, run_np
from test_ivp3 import Base, camera, DUR, A, B, ROOM

WIN = r"""
const fs=require('fs'),vm=require('vm'),path=require('path'),html=process.argv[1],src=fs.readFileSync(html,'utf8'),LD=path.join(path.dirname(html),'..','locales');
const M={exports:{}};new Function('module','exports',fs.readFileSync(path.join(LD,'i18n.js'),'utf8')).call(M.exports,M,M.exports);const J=f=>JSON.parse(fs.readFileSync(path.join(LD,f),'utf8')),L=M.exports.create({zh:J('zh-TW.json'),en:J('en.json')},{lang:'zh',names:{},user:[]});
const el=()=>new Proxy({textContent:'',innerHTML:'',dataset:{},style:{},classList:{add(){},remove(){},toggle(){},contains(){return false}}},{get(t,k){if(k in t)return t[k];if(k==='querySelectorAll')return()=>[];if(typeof k==='symbol')return undefined;return()=>null},set(t,k,v){t[k]=v;return true}});
(async()=>{const {sg,act,dups}=JSON.parse(fs.readFileSync(0,'utf8')),els={};let done=null,prev=0;
const document={getElementById:i=>els[i]||(els[i]=el()),querySelector:()=>null,querySelectorAll:()=>[],addEventListener(){},documentElement:el(),body:el(),createElement:el,activeElement:null};
const APP={locale:{t:(k,p,l)=>L.t(k,p,l),has:k=>L.has(k),supports:l=>L.supports(l),group:(p,l)=>L.group(p,l),lang:'zh',names:{},user:[]},on(){},call:async(c,a)=>{if(c==='mm_get')return{kind:sg.project?'edit':'new',sg};if(c==='mm_done'){done=a;return{ok:true}}if(c==='mm_mixprev'){prev++;return{dups:dups||[]}}return{}}};
const win={APP,addEventListener(){},matchMedia:()=>({matches:false,addEventListener(){}}),requestAnimationFrame:()=>0,innerWidth:1100,innerHeight:760},O=function(){return{observe(){},disconnect(){},unobserve(){}}};
const ctx={window:win,document,APP,console:{log(){},warn(){},error(){}},setTimeout:()=>0,clearTimeout(){},setInterval:()=>0,clearInterval(){},requestAnimationFrame:()=>0,Audio:el,Image:el,navigator:{platform:'MacIntel',userAgent:''},localStorage:{getItem:()=>null,setItem(){}},URL,location:{search:'',hash:''},performance:{now:()=>0},IntersectionObserver:O,ResizeObserver:O,getComputedStyle:()=>({})};
win.window=win;win.document=document;vm.createContext(ctx);new vm.Script(src.slice(src.indexOf('<script>')+8,src.lastIndexOf('</script>'))).runInContext(ctx);const tick=async()=>{for(let k=0;k<50;k++)await new Promise(r=>setImmediate(r))};await tick();
const mm=win.__mm;if(!mm)throw new Error('視窗沒有載入');if(act)new Function('mm','R',act)(mm,mm.rows());mm.render(true);await tick();await mm.ok();
console.log(JSON.stringify({done,prev,err:(els.err||{}).textContent||'',rows:mm.rows()}))})().catch(e=>{console.error(e.stack);process.exit(1)});
"""


BAD_REC = [{'gaps': 'x'}, {'gaps': ['10']}, {'gaps': [True]}, {'gaps': [None]}, {'gaps': [float('nan')]}, {'gaps': {'0': 1}}, {'gaps': []}, {'heard': 3}, {'heard': ['y']}, {'heard': []}, {'by': 5}, {'by': [1]}, {'by': {'a': 1}}, {'unread': 7}, {'unread': [None]}, {'votes': 3}, {'votes': [3]}, {'votes': [{'a': 'x'}]}, {'votes': []}, {'kept': 3}, {'kept': []}, {'kept': [5]}, {'kept': [[5]]}, {'held': 3}, {'held': []}, {'held': [5]}, {'held': [[5]]}, {'held': [['x', []]]}, {'held': [[5, 'x']]}, {'sig': 9}, {'sig': None}, lambda m: [m], lambda m: 'x', lambda m: None]      # 接縫紀錄壞掉的樣子


class MapKeep(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass(); d = cls.m = os.path.join(cls.d, 'media').replace('\\', '/'); os.makedirs(d); mono = lambda n, x: wav(os.path.join(d, n), [x])
        camera(d + '/cam_wide.mp4', [[ROOM]]); camera(d + '/cam_a.mp4', [[A * .5]]); camera(d + '/cam_b.mp4', [[B * .5]]); camera(d + '/cam_c.mp4', [[ROOM * .5]]); camera(d + '/cam_c2.mp4', [[ROOM * .4]]); camera(d + '/cam_lr.mp4', [[A, B]])
        mono('Track1.wav', A); mono('Track2.wav', B); mono('MIX.wav', (A + B) * .6); wav(d + '/POLY.wav', [A, B, (A + B) * .5]); wav(d + '/POLY_fix.wav', [A * .7, B * .7, (A + B) * .3])
        cls.rows = run_np('--suggest', '--media', d, '--mode', 'talk')[0]['rows']

    def start(self, name, video=None, audio=None):
        """甲＝Track1＋cam_a、乙＝Track2＋cam_b、cam_c 沒指定給誰（cam_c2 接在它後面）、cam_wide 全景；對齊過、調音過"""
        V = dict({'cam_wide': ('wide', ''), 'cam_a': ('close', '甲'), 'cam_b': ('close', '乙'), 'cam_c': ('close', ''), 'cam_c2': ('more', '', 'cam_c.mp4')}, **(video or {})); S = dict({'MIX': ('main', ''), 'Track1': ('speaker', '甲'), 'Track2': ('speaker', '乙')}, **(audio or {})); its = []
        for r in self.rows:
            b = os.path.splitext(r['rel'])[0]; k = b if r['kind'] == 'video' or r.get('channel') is None else '%s__%s' % (b, r['channel']); v = (V if r['kind'] == 'video' else S).get(k, ('unused', '')); x = {q: r.get(q) for q in ('rel', 'channel', 'stream')}
            x.update(role=v[0], speaker=v[1], **({'of': v[2]} if len(v) > 2 and v[0] == 'more' else {'vs': v[2]} if len(v) > 2 else {})); its.append(x)
        res, s = self.build(self.m, name, its); self.p = res['project']; self.addCleanup(shutil.rmtree, self.p, True); pc = s['podcast']; off = {c: 1.0 + n / 10 for n, c in enumerate(('cam_wide.mp4', 'cam_a.mp4', 'cam_b.mp4', 'cam_c.mp4', 'cam_c2.mp4', 'cam_lr.mp4'))}
        for x in pc['speakers']: x.update(camera_offset_s=off.get(x['camera'], 0.0), audio_fx={'gain_db': 3}); x['audio'].update(offset_s=-0.5, drift_ppm=4.0)
        for c in pc['cameras']: c['offset_s'] = off[c['file']]
        pc['wide']['offset_s'] = off['cam_wide.mp4']; pc['main_audio']['offset_s'] = 0.0; self.write(s); return self

    def write(self, s): C.save_json(os.path.join(self.p, 'project.json'), s, ensure_ascii=False, indent=1)
    def spec(self): return C.load_json(os.path.join(self.p, 'project.json'))
    def pc(self): return self.spec()['podcast']
    def raw(self): return {f: open(os.path.join(self.p, f), 'rb').read() for f in ('project.json', 'logic.json')}
    def who(self): return {x['name']: x.get('camera') or '' for x in self.pc()['speakers']}

    def cam(self, *a):
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'cam_override.py'), '--project', self.p] + [x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in a], capture_output=True, text=True, encoding='utf-8')
        j = json.loads(r.stdout.strip().splitlines()[-1]); self.assertTrue(j.get('ok'), r.stdout[-400:] + r.stderr[-600:]); return j

    def track(self, role, f, sp=''): return self.cam('--set-track', {'role': role, 'speaker': sp, 'file': self.m + '/' + f, 'reuse': False})
    def auto(self, **best): os.makedirs(self.p + '/talk', exist_ok=True); AP.cam_apply_auto(self.p, best, {c: o for c, o in C.closeup_cams(self.pc()).items()})

    def window(self, act='', dups=None):
        """重開視窗（真的腳本）→ 照 act 改 → 按確定，跟主程序一樣：沒改（same）＝不碰專案，有改＝重建。回 (視窗送出的, 視窗的列, 視窗問了幾次兩份收音)"""
        sg = run_np('--suggest', '--project', self.p)[0]; r = subprocess.run(['node', '-e', WIN, os.path.join(ROOT, 'desktop', 'mediamap.html')], input=json.dumps({'sg': sg, 'act': act, 'dups': dups}), capture_output=True, text=True, encoding='utf-8'); self.assertEqual(r.returncode, 0, r.stderr[-800:])
        j = json.loads(r.stdout); self.assertEqual(j['err'], ''); self.assertTrue(j['done'], '按不了確定')
        if not j['done'].get('same'):
            f = os.path.join(self.d, 'win.json'); json.dump({k: j['done'][k] for k in ('items', 'mix') if k in j['done']}, open(f, 'w', encoding='utf-8')); run_np('--project', self.p, '--rescan', '--assign', f)
        return j['done'], j['rows'], j['prev']

    def shown(self, rows):
        see = {n: r['rel'] for r in rows if r['kind'] == 'video' and r['role'] == 'close' for n in [r['speaker']] + list(r.get('also') or []) if n}
        return dict(see, wide=next((r['rel'] for r in rows if r['kind'] == 'video' and r['role'] == 'wide'), ''))

    OTHER = "const i=R.findIndex(r=>r.rel==='POLY.wav'&&r.channel===0);mm.setRole(i,'speaker');R[i].speaker='丙';"      # 只改別的一列：多一位丙

    def check(self, gone=()):
        """不改按確定＝兩個檔逐位元不變；視窗＝現況；只改別的一列再按確定＝機位、全景、每人的調音與對時照舊"""
        b = self.raw(); pc = self.pc(); now = dict({k: v for k, v in self.who().items() if v}, wide=(pc.get('wide') or {}).get('camera') or '')
        done, rows, _ = self.window(); self.assertTrue(done.get('same')); self.assertEqual(self.raw(), b); self.assertEqual(self.shown(rows), now)
        self.window(self.OTHER); q = self.pc(); self.assertEqual(dict({k: v for k, v in self.who().items() if v}, wide=q['wide'].get('camera') or ''), now); new = {x['name']: x for x in q['speakers']}; self.assertIn('丙', new)
        for x in pc['speakers']:
            if x['name'] in gone: continue
            y = new[x['name']]; self.assertEqual((y.get('audio_fx'), y['audio']), (x.get('audio_fx'), x['audio']), x['name'])
            if x.get('camera'): self.assertEqual(y['camera_offset_s'], x['camera_offset_s'], x['name'])
        return q

    def test_auto_cams(self): self.start('a').auto(甲='cam_b.mp4', 乙='cam_a.mp4'); self.assertEqual(self.who(), {'甲': 'cam_b.mp4', '乙': 'cam_a.mp4'}); self.check()
    def test_auto_shared(self): self.start('a2').auto(甲='cam_a.mp4', 乙='cam_a.mp4'); self.check()

    def test_drag_wide(self):
        self.start('b').track('wide', 'cam_c.mp4'); q = self.check(); self.assertEqual(q['wide']['camera'], 'cam_c.mp4'); self.assertEqual([c['file'] for c in q['cameras'] if C.cam_role(c) == 'more'], ['cam_c2.mp4'])

    def test_drag_close(self): self.start('b2').track('cam', 'cam_c.mp4', '乙'); self.check(); self.assertEqual(self.who()['乙'], 'cam_c.mp4')

    def test_drag_file_not_confirmed(self):
        """拖進去的檔不在確認過的對應裡：補一筆，改別的也不會掉"""
        self.start('b3'); s = self.spec(); s['media_map']['items'] = [i for i in s['media_map']['items'] if i['rel'] != 'cam_lr.mp4']; self.write(s); self.track('cam', 'cam_lr.mp4', '乙'); self.check()

    def test_clear_tracks(self):
        """刪掉特寫、全景；主檔刪掉的續錄段不能讓視窗按不了確定；復原後續錄段也回來"""
        self.start('c', {'cam_c': ('close', '乙'), 'cam_b': ('close', '')}).cam('--clear-track', {'role': 'cam', 'speaker': '乙'}); self.assertEqual(self.who()['乙'], ''); self.check()
        self.start('c2'); b = self.spec()['media_map']['items']; self.track('wide', 'cam_c.mp4'); self.cam('--clear-track', {'role': 'wide'}); self.check()
        self.start('c3', {'cam_c': ('wide', ''), 'cam_wide': ('unused', '')}); b = self.spec()['media_map']['items']; j = self.cam('--clear-track', {'role': 'wide'}); self.assertNotEqual(self.spec()['media_map']['items'], b); self.track('wide', os.path.basename(j['cleared'][0]['file']))
        key = lambda L: [(i['rel'], i.get('stream'), i.get('channel'), i['role'], i['speaker'], i.get('of') if i['role'] == 'more' else None) for i in L]; self.assertEqual(key(self.spec()['media_map']['items']), key(b)); self.check()

    def test_clear_camera_still_heard(self):
        """左右聲道各一人的相機：畫面那軌刪掉了，改別的一列，那兩位的聲音還在"""
        self.start('d', {'cam_lr': ('close', '丁', {'on': True, 'L': '丁', 'R': '戊'})}); self.cam('--clear-track', {'role': 'cam', 'speaker': '丁'}); q = self.check(); self.assertEqual([(x['name'], x['audio']['channel']) for x in q['speakers'] if x['name'] in '丁戊'], [('丁', 0), ('戊', 1)])

    def test_old_project_already_changed(self):
        """之前的版本自動換過機位、對應表沒跟著改的專案：視窗也要看到現況"""
        self.start('k'); b = self.spec()['media_map']; self.auto(甲='cam_b.mp4', 乙='cam_a.mp4'); s = self.spec(); s['media_map'] = b; self.write(s); self.check()
        self.start('k2'); b = self.spec()['media_map']; self.auto(甲='cam_b.mp4', 乙='cam_a.mp4'); s = self.spec(); s['media_map'] = b; self.write(s); w = self.who(); run_np('--project', self.p, '--rescan'); self.assertEqual(self.who(), w)

    def test_deleted_audio_comes_back(self):
        """時間軸刪掉主混音或某人的收音：視窗還顯示在用，按確定照舊放回來；換過麥、合併成別人的備援＝不動"""
        for n, t in (('m', {'role': 'mix'}), ('m2', {'role': 'audio', 'speaker': '乙'})):
            self.start(n); f = lambda: [os.path.basename((a or {}).get('file') or '') for a in [self.pc()['main_audio']] + [x.get('audio') for x in self.pc()['speakers']]]; b = f(); self.cam('--clear-track', t); self.assertNotEqual(f(), b); self.assertFalse(self.window()[0].get('same')); self.assertEqual(f(), b); self.assertTrue(self.window()[0].get('same'))
        self.start('m6', audio={'MIX': ('unused', ''), 'Track2': ('unused', '')}); s = self.spec(); s['podcast']['speakers'].append({'name': '乙', 'audio': {'file': self.m + '/Track2.wav'}, 'camera': ''}); self.write(s); b = self.raw(); self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.raw(), b)      # 視窗只有一位＝沒有寫會自動混音：不送
        self.start('m3').cam('--set-audio', {'乙': self.m + '/POLY.wav'}); b = self.raw(); self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.raw(), b)
        self.start('m4').cam('--set-audio', {'乙': {'backup_of': '甲'}}); b = self.raw(); self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.raw(), b)
        self.start('m5', {'cam_lr': ('close', '丁', {'on': True, 'L': '丁', 'R': '戊'})}).cam('--set-audio', {'戊': {'backup_of': '乙'}}); b = self.raw(); self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.raw(), b)

    def test_mix_strength(self):
        """自動混音只改強度＝有改"""
        self.start('n', audio={'MIX': ('unused', '')}); self.assertFalse(self.window("mm.mix().strength=mm.mix().strengths.find(x=>x!==mm.mix().strength);")[0].get('same')); self.assertNotEqual(self.pc()['main_audio']['automix']['strength'], '標準')

    def test_rename_keeps_tuning(self):
        self.start('o').window("const i=R.findIndex(r=>r.kind==='audio'&&r.speaker==='乙');R[i].speaker='小乙';R.find(r=>r.rel==='cam_b.mp4'&&r.kind==='video').speaker='小乙';"); x = next(x for x in self.pc()['speakers'] if x['name'] == '小乙'); self.assertEqual((x['audio_fx'], x['camera'], x['audio']['offset_s']), ({'gain_db': 3}, 'cam_b.mp4', -0.5))

    def test_two_wides(self):
        """兩支全景、主全景檔名排後面：改別的一列，主全景不換"""
        self.start('e').cam('--set', {'cam_wide.mp4': 'wide', 'cam_b.mp4': 'wide', 'cam_a.mp4': ['甲']}); self.check()

    def test_changed_then_back(self):
        """改了又改回去＝沒改；真的改了才重建"""
        self.start('f'); b = self.raw(); done, _, _ = self.window("const i=R.findIndex(r=>r.rel==='cam_a.mp4'&&r.kind==='video');mm.setRole(i,'wide');mm.setRole(i,'close');R[i].speaker='甲';const k=R.findIndex(r=>r.rel==='POLY.wav');mm.setRole(k,'speaker');mm.setRole(k,'unused');"); self.assertTrue(done.get('same')); self.assertEqual(self.raw(), b)
        done, _, _ = self.window("const i=R.findIndex(r=>r.rel==='cam_a.mp4'&&r.kind==='video');mm.setRole(i,'unused');"); self.assertFalse(done.get('same')); self.assertEqual(self.who()['甲'], '')

    def test_still_rebuilds(self):
        """沒確認過、多了新的檔、專案還是空的：照舊送出重建"""
        self.start('g'); s = self.spec(); keep = json.loads(json.dumps(s)); s.pop('media_map'); self.write(s); self.assertFalse(run_np('--suggest', '--project', self.p)[0]['asis'])
        s = json.loads(json.dumps(keep)); s['media_map']['items'] = [i for i in s['media_map']['items'] if i['rel'] != 'POLY.wav']; s['media_map']['seen'].remove('POLY.wav'); self.write(s); self.assertFalse(self.window()[0].get('same')); self.assertTrue(self.window()[0].get('same'))
        s = json.loads(json.dumps(keep)); s['podcast'].update(speakers=[], cameras=[], wide={'camera': ''}); self.write(s); self.assertFalse(run_np('--suggest', '--project', self.p)[0]['asis']); self.write(keep); self.assertTrue(run_np('--suggest', '--project', self.p)[0]['asis'])

    def test_no_auto_group(self):
        """沒有總混音的專案：確認過、收音沒動＝不自己把兩條收成一組；收音動過才照舊找"""
        self.start('h', audio={'MIX': ('unused', '')}); b = self.raw(); done, _, n = self.window(dups=[[0, 1]]); self.assertTrue(done.get('same')); self.assertEqual((n, self.raw()), (0, b)); self.assertEqual(self.window(self.OTHER)[2], 1)

    def test_reel_project(self):
        """影片剪輯專案（project.json 沒有 podcast）：重開看得到、沒改＝不動；改了照舊套用；直接重新掃描也過"""
        sg = run_np('--suggest', '--media', self.m, '--mode', 'reel')[0]; f = os.path.join(self.d, 'reel.json'); json.dump({'items': [{'rel': r['rel'], 'channel': None, 'role': 'use' if r['kind'] == 'video' else 'unused', 'speaker': ''} for r in sg['rows']]}, open(f, 'w', encoding='utf-8'))
        self.p = run_np('--media', self.m, '--mode', 'reel', '--dir', os.path.join(self.d, 'pj_reel'), '--assign', f)[0]['project']; self.addCleanup(shutil.rmtree, self.p, True); s = self.spec(); s.pop('podcast', None); self.write(s); b = self.raw(); n = len(s['media']['files'])
        done, rows, _ = self.window(); self.assertTrue(done.get('same')); self.assertEqual(self.raw(), b); self.assertEqual(sum(r['role'] == 'use' for r in rows), n)
        self.assertFalse(self.window("R.find(r=>r.role==='use').role='unused';")[0].get('same')); self.assertEqual(len(self.spec()['media']['files']), n - 1); run_np('--project', self.p, '--rescan'); self.assertEqual(len(self.spec()['media']['files']), n - 1)

    def test_intro_stays_off(self):
        self.start('i', {'cam_lr': ('intro', '')}); s = self.spec(); self.assertTrue(s['deliver']['project']['intro_enabled']); s['deliver']['project']['intro_enabled'] = False; self.write(s); self.window(self.OTHER); d = self.spec()['deliver']['project']; self.assertEqual((os.path.basename(d['intro_file']), d['intro_enabled']), ('cam_lr.mp4', False))

    def test_intro_used_as_camera(self):
        """片頭檔又被拖去當全景或某人的機位（一列只能寫一個角色）：跟以前一樣退回原本那支，不能變成沒有全景、沒有機位；片頭還在。拖回別支就恢復照現況"""
        intro = lambda: os.path.basename(self.spec()['deliver']['project'].get('intro_file') or ''); V = {'cam_lr': ('intro', '')}
        for n, do in (('刪收音', lambda: (self.cam('--clear-track', {'role': 'audio', 'speaker': '甲'}), self.window())), ('刪主混音', lambda: (self.cam('--clear-track', {'role': 'mix'}), self.window())), ('改別的', lambda: self.window(self.OTHER)), ('重新掃描', lambda: run_np('--project', self.p, '--rescan'))):
            with self.subTest(n): self.start('i2' + n, V).track('wide', 'cam_lr.mp4'); do(); self.assertEqual((self.pc()['wide']['camera'], intro()), ('cam_wide.mp4', 'cam_lr.mp4'))
            with self.subTest(n + '（機位）'): self.start('i5' + n, V).track('cam', 'cam_lr.mp4', '乙'); do(); self.assertEqual((self.who()['乙'], self.pc()['wide']['camera'], intro()), ('cam_b.mp4', 'cam_wide.mp4', 'cam_lr.mp4'))
        self.start('i6', V).track('wide', 'cam_lr.mp4'); b = self.raw(); self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.raw(), b); self.track('wide', 'cam_c.mp4'); self.check(); self.assertEqual(intro(), 'cam_lr.mp4')

    def test_intro_as_wide_with_more(self):
        """片頭檔又被拖去當全景、後面還接了續錄段（原本的全景，或別支），再刪掉某人收音：跟以前一樣按不了確定、專案不動，不能按下去主全景不見"""
        for n, f in (('別支', 'cam_c2.mp4'), ('原本的全景', 'cam_wide.mp4')):
            with self.subTest(n):
                self.start('i3' + n, {'cam_c': ('intro', ''), 'cam_c2': ('unused', '')}).track('wide', 'cam_c.mp4'); self.cam('--append', [{'file': self.m + '/' + f, 'of': self.m + '/cam_c.mp4'}]); self.cam('--clear-track', {'role': 'audio', 'speaker': '乙'}); b = self.raw(); sg = run_np('--suggest', '--project', self.p)[0]; self.assertFalse(sg['asis'])
                j = json.loads(subprocess.run(['node', '-e', WIN, os.path.join(ROOT, 'desktop', 'mediamap.html')], input=json.dumps({'sg': sg}), capture_output=True, text=True, encoding='utf-8').stdout); self.assertIsNone(j['done']); self.assertIn('eMoreOf', j['err']); self.assertEqual((self.raw(), self.pc()['wide']['camera']), (b, 'cam_c.mp4'))

    def test_intro_on_and_off(self):
        """片頭檔拖去當全景／某人的機位，又換回別支：刪掉收音再按確定、重新掃描，片頭都還在、機位照現況"""
        V = {'cam_lr': ('intro', '')}; got = lambda: (os.path.basename(self.spec()['deliver']['project'].get('intro_file') or ''), self.pc()['wide']['camera'], self.who()['乙'])
        for n, do in (('刪收音', lambda: (self.cam('--clear-track', {'role': 'audio', 'speaker': '甲'}), self.window())), ('重新掃描', lambda: run_np('--project', self.p, '--rescan'))):
            with self.subTest('全景 ' + n): self.start('i7' + n, V).track('wide', 'cam_lr.mp4'); self.track('wide', 'cam_wide.mp4'); do(); self.assertEqual(got(), ('cam_lr.mp4', 'cam_wide.mp4', 'cam_b.mp4'))
            with self.subTest('全景換第三支 ' + n): self.start('i8' + n, V).track('wide', 'cam_lr.mp4'); self.track('wide', 'cam_c.mp4'); do(); self.assertEqual(got(), ('cam_lr.mp4', 'cam_c.mp4', 'cam_b.mp4'))
            with self.subTest('機位 ' + n): self.start('i9' + n, V).track('cam', 'cam_lr.mp4', '乙'); self.track('cam', 'cam_b.mp4', '乙'); do(); self.assertEqual(got(), ('cam_lr.mp4', 'cam_wide.mp4', 'cam_b.mp4'))

    def test_voice_track_in_more(self):
        """丁的收音是相機裡的音軌，那支相機又被接成續錄段：改別的一列跟以前一樣擋住，不能放行後丁整個不見"""
        d = self.d + '/media_two'; shutil.copytree(self.m, d); os.remove(d + '/cam_c2.mp4'); camera(d + '/cam_c2.mp4', [[A * .4, B * .4, ROOM * .1, ROOM * .2]]); self.m = d.replace('\\', '/'); self.addCleanup(shutil.rmtree, d, True); self.rows = run_np('--suggest', '--media', self.m, '--mode', 'talk')[0]['rows']      # 四聲道的相機會各列一列
        t = next(r for r in self.rows if r['rel'] == 'cam_c2.mp4' and r['kind'] == 'audio' and r['channel'] == 2); k = 'cam_c2' if t.get('channel') is None else 'cam_c2__%s' % t['channel']
        self.start('i10', {'cam_c2': ('unused', '')}, {k: ('speaker', '丁')}); self.assertIn('丁', self.who()); self.cam('--append', [{'file': self.m + '/cam_c2.mp4', 'of': self.m + '/cam_c.mp4'}]); b = self.raw(); self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.raw(), b)
        sg = run_np('--suggest', '--project', self.p)[0]; r = subprocess.run(['node', '-e', WIN, os.path.join(ROOT, 'desktop', 'mediamap.html')], input=json.dumps({'sg': sg, 'act': self.OTHER}), capture_output=True, text=True, encoding='utf-8'); j = json.loads(r.stdout); self.assertIsNone(j['done']); self.assertIn('eMoreOf', j['err'])

    def test_other_track_of_file(self):
        """多聲道檔換成單聲道檔：聲道編號不跟著走；同格式的另一份照舊同一軌（人物對應、時間軸拖放）"""
        for n, go in (('j', lambda f: self.cam('--set-audio', {'乙': self.m + '/' + f})), ('j2', lambda f: self.track('audio', f, '乙'))):
            self.start(n, audio={'Track2': ('unused', ''), 'POLY__1': ('speaker', '乙')}); a = lambda: next(x['audio'] for x in self.pc()['speakers'] if x['name'] == '乙'); self.assertEqual(a()['channel'], 1)
            go('POLY_fix.wav'); self.assertEqual((os.path.basename(a()['file']), a()['channel']), ('POLY_fix.wav', 1)); go('Track2.wav'); self.assertEqual((os.path.basename(a()['file']), a().get('channel')), ('Track2.wav', None))

    def test_audio_missing_then_back(self):
        """錄音檔暫時不在時重新掃描（那位整個拿掉，-79 就是這樣）→ 放回來再掃：人、收音、特寫都要回來（-79 會回來，-80 只回來收音）"""
        def gone(*fs):
            for f in fs: os.rename(self.m + '/' + f, self.d + '/' + f); self.addCleanup(lambda f=f: os.path.exists(self.d + '/' + f) and os.rename(self.d + '/' + f, self.m + '/' + f))
        def back(*fs): [os.rename(self.d + '/' + f, self.m + '/' + f) for f in fs]
        scan = lambda: run_np('--project', self.p, '--rescan')
        for fs in (['Track1.wav'], ['Track1.wav', 'Track2.wav'], ['Track1.wav', 'Track2.wav', 'MIX.wav']):
            self.start('w%d' % len(fs)); a = self.who(); gone(*fs); scan(); self.assertNotIn('甲', self.who()); back(*fs); scan(); self.assertEqual(self.who(), a)
        self.start('w4'); a = self.who(); gone('Track1.wav'); scan(); scan(); back('Track1.wav'); self.window(); self.assertEqual(self.who(), a)      # 多掃一次；放回來改開視窗按確定
        self.start('w5').cam('--set', {'cam_a.mp4': ['甲', '乙'], 'cam_b.mp4': []}); a = self.who(); self.assertEqual(a['乙'], 'cam_a.mp4'); gone('Track1.wav'); scan(); self.assertEqual(self.who(), {'乙': 'cam_a.mp4'}); back('Track1.wav'); scan(); self.assertEqual(self.who(), a)      # 一台拍兩個人、只缺一位
        self.start('w6'); gone('Track1.wav'); scan(); self.track('cam', 'cam_c.mp4', '乙'); back('Track1.wav'); scan(); self.assertEqual({k: os.path.basename(v) for k, v in self.who().items()}, {'甲': 'cam_a.mp4', '乙': 'cam_c.mp4'})      # 缺檔時改了別人的相機
        self.start('w7'); gone('Track1.wav'); scan(); self.track('cam', 'cam_a.mp4', '乙'); back('Track1.wav'); scan(); self.assertEqual({k: os.path.basename(v) for k, v in self.who().items()}, {'甲': 'cam_a.mp4', '乙': 'cam_a.mp4'})      # 缺檔時把他的相機給了別人：換的留著，他回來也還在那支
        self.start('w8'); s = self.spec(); s['podcast']['speakers'][0]['name'] = '新名'; self.write(s); b = self.raw(); done, rows, _ = self.window(); self.assertTrue(done.get('same')); self.assertEqual(self.raw(), b); self.assertNotIn('甲', self.shown(rows))      # 改名（對應表還記舊名）不是不在

    def test_mic_off_then_on(self):
        """確認視窗把某人的收音設成不使用、套用，之後再設回來：特寫要跟著回來（-79 會，-80 不會）；一台拍兩個人也一樣"""
        off = "mm.setRole(R.findIndex(r=>r.rel==='Track1.wav'),'unused');"; on = "const i=R.findIndex(r=>r.rel==='Track1.wav');mm.setRole(i,'speaker');R[i].speaker='甲';"
        self.start('y1'); a = self.who(); self.window(off); self.assertNotIn('甲', self.who()); b = self.raw(); done, rows, _ = self.window(); self.assertTrue(done.get('same')); self.assertEqual(self.raw(), b); self.assertEqual(self.shown(rows)['甲'], 'cam_a.mp4'); self.window(on); self.assertEqual(self.who(), a)
        self.start('y2'); a = self.who(); self.window(off); run_np('--project', self.p, '--rescan'); self.window(on); self.assertEqual(self.who(), a)
        self.start('y3').cam('--set', {'cam_a.mp4': ['甲', '乙'], 'cam_b.mp4': []}); a = self.who(); self.window(off); self.assertEqual(self.who(), {'乙': 'cam_a.mp4'}); self.window(on); self.assertEqual(self.who(), a)
        self.start('y4'); self.window(off); self.cam('--set', {'cam_wide.mp4': 'wide', 'cam_a.mp4': 'unused', 'cam_b.mp4': ['乙']}); self.window(on); self.assertEqual(self.who(), {'甲': '', '乙': 'cam_b.mp4'})      # 中間自己把那台設成不使用：照使用者的

    def test_camera_missing_then_back(self):
        """相機檔暫時不在時重新掃描 → 放回來：再掃一次，或直接開視窗按確定，續錄、主全景、特寫都要回來（-79 會，-80 不會）"""
        def gone(f): os.rename(self.m + '/' + f, self.d + '/' + f); self.addCleanup(lambda: os.path.exists(self.d + '/' + f) and os.rename(self.d + '/' + f, self.m + '/' + f))
        def back(f): os.rename(self.d + '/' + f, self.m + '/' + f)
        scan = lambda: run_np('--project', self.p, '--rescan'); two = {'cam_lr': ('wide', '')}; main = {'cam_wide.mp4': 'wide', 'cam_lr.mp4': 'wide', 'cam_a.mp4': ['甲'], 'cam_b.mp4': ['乙'], 'cam_c.mp4': [], 'cam_c2.mp4': {'more_of': 'cam_c.mp4'}}
        see = lambda: (self.who(), self.pc()['wide']['camera'], {c['file']: (c.get('role') or '', c.get('of')) for c in self.pc()['cameras']})
        for n, f in enumerate(('cam_c.mp4', 'cam_wide.mp4', 'cam_a.mp4', 'cam_c2.mp4')):                                     # 後面接了續錄的那支／主全景（另有一支備用全景）／某人的特寫／續錄那支
            for way in ('再掃', '開視窗'):
                with self.subTest(f, way=way):
                    self.start('v%d%s' % (n, 'a' if way == '再掃' else 'b'), video=two); self.cam('--set', main); a = see(); self.assertEqual(a[1], 'cam_wide.mp4'); gone(f); scan(); self.assertNotEqual(see(), a); b = self.raw()
                    self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.raw(), b); back(f)                  # 還沒放回來時不改按確定：不動
                    if way == '再掃': scan()
                    else: self.assertFalse(self.window()[0].get('same')); self.assertEqual(see(), a); self.assertTrue(self.window()[0].get('same'))
                    self.assertEqual(see(), a)
        self.start('v8', video=two).cam('--set', main); gone('cam_wide.mp4'); scan(); self.track('cam', 'cam_a.mp4', '乙'); back('cam_wide.mp4'); scan(); self.assertEqual((self.pc()['wide']['camera'], os.path.basename(self.who()['乙'])), ('cam_wide.mp4', 'cam_a.mp4'))      # 缺檔時改了別人的相機：改的留著、主全景照樣回來
        self.start('v9', video=two).cam('--set', main); gone('cam_c.mp4'); scan(); self.track('wide', 'cam_lr.mp4'); back('cam_c.mp4'); scan(); self.assertEqual(self.pc()['wide']['camera'], 'cam_lr.mp4'); self.assertIn(('more', 'cam_c.mp4'), see()[2].values())      # 缺檔時自己換了主全景：照使用者的

    def test_sound_missing_then_window(self):
        """主混音、某人的收音、備援、空景暫時不在時重新掃描 → 放回來只開視窗按確定：都要回來，再按一次不動"""
        def gone(f): os.rename(self.m + '/' + f, self.d + '/' + f); self.addCleanup(lambda: os.path.exists(self.d + '/' + f) and os.rename(self.d + '/' + f, self.m + '/' + f))
        see = lambda: (self.who(), [os.path.basename((x or {}).get('file') or '') for y in self.pc()['speakers'] for x in (y['audio'], y.get('audio_backup'))], os.path.basename(self.pc()['main_audio'].get('file') or ''), sorted((c['file'], c.get('role') or '') for c in self.pc()['cameras']))
        for n, f in enumerate(('MIX.wav', 'Track1.wav', 'POLY_fix.wav', 'cam_c.mp4')):
            with self.subTest(f):
                self.start('u%d' % n, video={'cam_c': ('broll', ''), 'cam_c2': ('unused', '')}); s = self.spec()
                for i in s['media_map']['items']:
                    if i['rel'] == 'POLY_fix.wav' and i.get('channel') == 0: i.update(role='speaker', speaker='甲', backup=True)
                self.write(s); run_np('--project', self.p, '--rescan'); a = see(); self.assertIn('POLY_fix.wav', a[1]); gone(f); run_np('--project', self.p, '--rescan'); self.assertNotEqual(see(), a); os.rename(self.d + '/' + f, self.m + '/' + f)
                self.assertFalse(self.window()[0].get('same')); self.assertEqual(see(), a); self.assertTrue(self.window()[0].get('same')); self.assertEqual(see(), a)

    def test_change_stays_when_missing(self):
        """使用者自己改的要留著：換過機位才缺檔、自己刪掉的特寫；檔案都在的舊專案（刪了特寫、對應表沒跟著改）不改按確定＝不動"""
        self.start('x0').cam('--set', {'cam_wide.mp4': 'wide', 'cam_a.mp4': ['乙'], 'cam_b.mp4': ['甲']}); a = self.who(); os.rename(self.m + '/Track1.wav', self.d + '/Track1.wav'); self.addCleanup(lambda: os.path.exists(self.d + '/Track1.wav') and os.rename(self.d + '/Track1.wav', self.m + '/Track1.wav')); run_np('--project', self.p, '--rescan'); os.rename(self.d + '/Track1.wav', self.m + '/Track1.wav'); run_np('--project', self.p, '--rescan'); self.assertEqual(self.who(), a)
        self.start('x1').cam('--clear-track', {'role': 'cam', 'speaker': '甲'}); a = self.who(); run_np('--project', self.p, '--rescan'); self.assertEqual(self.who(), a); self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.who(), a)
        self.start('x2'); b = self.spec()['media_map']; self.cam('--clear-track', {'role': 'cam', 'speaker': '甲'}); s = self.spec(); s['media_map'] = b; self.write(s); a = self.raw(); self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.raw(), a)

    def test_replaced_while_missing(self):
        """檔不在的時候使用者自己換了別支 → 原本那支放回來，只開視窗按確定或重新掃描都不搶回去"""
        def away(f): os.rename(self.m + '/' + f, self.d + '/' + f); run_np('--project', self.p, '--rescan'); self.addCleanup(lambda: os.path.exists(self.d + '/' + f) and os.rename(self.d + '/' + f, self.m + '/' + f))
        back = lambda f: os.rename(self.d + '/' + f, self.m + '/' + f)
        main = lambda: os.path.basename(self.pc()['main_audio'].get('file') or ''); aud = lambda: [os.path.basename((s['audio'] or {}).get('file') or '') for s in self.pc()['speakers'] if s['name'] == '甲']; wide = lambda: os.path.basename(self.pc()['wide']['camera'])
        self.start('r1'); away('MIX.wav'); self.track('mix', 'POLY_fix.wav'); back('MIX.wav'); self.window(); self.assertEqual(main(), 'POLY_fix.wav')
        self.start('r2'); away('cam_a.mp4'); self.track('cam', 'cam_c.mp4', '甲'); back('cam_a.mp4'); self.window(); self.assertEqual(self.who()['甲'], 'cam_c.mp4')
        self.start('r3'); away('Track1.wav'); self.track('audio', 'POLY_fix.wav', '甲'); back('Track1.wav'); self.window(); self.assertEqual(aud(), ['POLY_fix.wav'])
        self.start('r4').cam('--set', {'cam_wide.mp4': 'wide', 'cam_c.mp4': 'wide', 'cam_c2.mp4': 'wide', 'cam_a.mp4': ['甲'], 'cam_b.mp4': ['乙']}); away('cam_wide.mp4'); self.track('wide', wide()); n = wide(); back('cam_wide.mp4'); run_np('--project', self.p, '--rescan'); self.assertEqual(wide(), n); self.window(); self.assertEqual(wide(), n)

    # ---- 確認過、檔還在、只是這次讀不到（外接碟斷一下、被別的程式占用）----
    def lock(self, *fs):
        """讓檔案讀不到：Mac 拿掉讀取權限；Windows 先換成讀不出來的內容。回「恢復」的函式"""
        old = {}
        for f in fs:
            p = self.m + '/' + f; old[p] = os.stat(p).st_mode
            if os.name == 'nt': os.rename(p, self.d + '/' + f + '.lock'); open(p, 'wb').write(b'\0' * 4096)
            else: os.chmod(p, 0)
        def free():
            for p, m in list(old.items()):
                if os.name == 'nt': os.replace(self.d + '/' + os.path.basename(p) + '.lock', p)
                else: os.chmod(p, m)
                del old[p]
        self.addCleanup(free); return free

    def all_(self):
        """機位、續錄、對時、每人的收音與調音、主混音、串接：全部都要照舊（丙＝測試自己加的那位）"""
        p = self.pc(); return {'wide': p['wide'], 'cams': p['cameras'], 'sp': [x for x in p['speakers'] if x['name'] != '丙'], 'mix': p['main_audio'], 'joins': p.get('audio_joins') or [], 'intro': ((self.spec().get('deliver') or {}).get('project') or {}).get('intro_file')}

    def test_unreadable_keeps_roles(self):
        """讀不到的時候改別的一列再按套用：那支的角色、接在後面的續錄、對時都照舊；恢復後再開視窗按＝不動"""
        more = {'cam_lr': ('wide', ''), 'POLY': ('unused', '')}
        for n, fs in enumerate((['cam_a.mp4'], ['cam_c.mp4'], ['cam_c2.mp4'], ['cam_wide.mp4'], ['Track1.wav'], ['MIX.wav'], ['Track2.wav', 'cam_b.mp4'], ['cam_c.mp4', 'cam_c2.mp4'])):
            with self.subTest(fs):
                self.doCleanups(); self.start('q%d' % n, video={'cam_lr': more['cam_lr']}); self.window(self.OTHER.replace('丙', '丁')); a = self.all_(); free = self.lock(*fs); b = self.raw()
                self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.raw(), b); self.window(self.OTHER.replace('channel===0', 'channel===1')); self.assertEqual(self.all_(), a); self.assertIn('丙', self.who())
                self.window("mm.setRole(R.findIndex(r=>r.rel==='POLY.wav'&&r.channel===1),'unused');"); self.assertEqual(self.all_(), a); free(); self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.all_(), a)

    def test_unreadable_special_roles(self):
        """一台拍兩個人、左右聲道各一人、備援收音、空景、片頭：讀不到時照舊"""
        def put(rel, ch=None, **kw):
            s = self.spec(); [i.update(kw) for i in s['media_map']['items'] if i['rel'] == rel and i.get('channel') == ch]; self.write(s); run_np('--project', self.p, '--rescan')
        for n, (f, go) in enumerate((('cam_a.mp4', lambda: self.cam('--set', {'cam_a.mp4': ['甲', '乙'], 'cam_b.mp4': []})), ('cam_lr.mp4', lambda: put('cam_lr.mp4', role='close', speaker='左', vs={'on': True, 'L': '左', 'R': '右'})), ('POLY_fix.wav', lambda: put('POLY_fix.wav', 0, role='speaker', speaker='甲', backup=True)), ('cam_c.mp4', lambda: put('cam_c.mp4', role='broll')), ('cam_c.mp4', lambda: put('cam_c.mp4', role='intro')))):
            with self.subTest(f, n=n): self.doCleanups(); self.start('s%d' % n, video={'cam_c2': ('unused', '')}); go(); self.window(self.OTHER.replace('丙', '丁').replace('channel===0', 'channel===1')); a = self.all_(); free = self.lock(f); self.window(self.OTHER); self.assertEqual(self.all_(), a); free(); self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.all_(), a)

    def test_unreadable_new_file_same_ok(self):
        """資料夾多了新檔、又有一支讀不到：什麼都沒改就按套用也不可以掉"""
        self.start('n1'); a = self.all_(); f = self.m + '/later.wav'; shutil.copyfile(self.m + '/MIX.wav', f); self.addCleanup(lambda: os.path.exists(f) and os.remove(f)); self.lock('cam_a.mp4', 'cam_c.mp4'); self.assertFalse(self.window()[0].get('same')); self.assertEqual(self.all_(), a)

    def test_unreadable_user_choice_wins(self):
        """讀不到的時候使用者自己改指別支：照使用者的，原本那支不搶；取消保留＝照舊拿掉"""
        pick = lambda f, how: "const i=R.findIndex(r=>r.rel==='%s');%s" % (f, how)
        self.start('t1'); self.lock('cam_a.mp4'); self.window(pick('cam_c.mp4', "R[i].speaker='';mm.camAssign(i,'甲');")); self.assertEqual(self.who()['甲'], 'cam_c.mp4'); self.assertIn('cam_a.mp4', [c['file'] for c in self.pc()['cameras']]); self.doCleanups()
        self.start('t2'); self.lock('cam_wide.mp4'); self.window(pick('cam_lr.mp4', "mm.setRole(i,'wide');")); self.assertEqual(self.pc()['wide']['camera'], 'cam_lr.mp4'); self.doCleanups()
        self.start('t3'); self.lock('MIX.wav'); self.window("mm.setRole(R.findIndex(r=>r.rel==='POLY_fix.wav'&&r.channel===2),'main');"); self.assertEqual(os.path.basename(self.pc()['main_audio']['file']), 'POLY_fix.wav'); self.doCleanups()
        self.start('t4'); self.lock('cam_a.mp4'); self.window("mm.keepSet('cam_a.mp4',false);"); self.assertEqual(self.who(), {'甲': '', '乙': 'cam_b.mp4'})

    def test_unreadable_rename(self):
        """讀不到的是他的特寫或備援，這時在視窗改他的名字：特寫、備援跟著新名字；反過來錄音檔讀不到，別的檔不能再用同一個名字"""
        ren = "const x=R.find(r=>r.rel==='Track1.wav');mm.rename(R.indexOf(x),'新名');"
        self.start('e1'); self.lock('cam_a.mp4'); self.window(ren); self.assertEqual(self.who(), {'新名': 'cam_a.mp4', '乙': 'cam_b.mp4'}); self.doCleanups()
        self.start('e2'); self.lock('Track1.wav')
        with self.assertRaisesRegex(AssertionError, 'eDup'): self.window(self.OTHER.replace('丙', '甲'))

    def test_unreadable_joined_recording(self):
        """錄音機續錄（兩段接成一支）：其中一段讀不到時，串好的那支、對時都照舊"""
        for n, f in enumerate(('Track1.wav', 'MIX.wav')):
            with self.subTest(f):
                self.doCleanups(); self.start('j%d' % n); s = self.spec(); its = s['media_map']['items']; s['media_map']['items'] = [i for i in its if i['rel'] != 'MIX.wav'] + [{'rel': 'MIX.wav', 'channel': None, 'role': 'more', 'speaker': '', 'of': 'Track1.wav', 'seq': 1}]
                self.write(s); run_np('--project', self.p, '--rescan'); self.window(self.OTHER.replace('丙', '丁')); a = self.all_(); j = a['joins']; self.assertEqual([os.path.basename(x) for x in j[0]['parts']], ['Track1.wav', 'MIX.wav']); h = open(j[0]['file'], 'rb').read()
                free = self.lock(f); self.window(self.OTHER.replace('channel===0', 'channel===1')); self.assertEqual(self.all_(), a); self.assertEqual(open(j[0]['file'], 'rb').read(), h); free(); self.assertTrue(self.window()[0].get('same')); self.assertEqual(self.all_(), a)

    @unittest.skipIf(os.name == 'nt', 'Windows 上模擬不了「大小、時間沒變但讀不到」')
    def test_unreadable_join_reused(self):
        """錄音機切檔（有時間碼）、相機切檔的聲音：其中一段讀不到時重新掃描，串好的那支照用；真的換過檔就不沿用"""
        d = os.path.join(self.d, 'rec').replace('\\', '/'); os.makedirs(d); self.addCleanup(shutil.rmtree, d, True); k = len(A) // 2; T = 10 * 3600 * 48000
        wav(d + '/REC_0001.WAV', [A[:k]], T); wav(d + '/REC_0002.WAV', [A[k:]], T + k); camera(d + '/cam_c.mp4', [[B * .5]]); camera(d + '/cam_c2.mp4', [[ROOM * .5]]); one = lambda rel, role, sp='', **kw: dict({'rel': rel, 'channel': None, 'role': role, 'speaker': sp}, **kw)
        self.p = self.build(d, 'recj', [one('cam_c.mp4', 'wide', vs={'on': True, 'L': '乙', 'R': ''}), one('cam_c2.mp4', 'more', of='cam_c.mp4', seq=1), one('REC_0001.WAV', 'speaker', '甲'), one('REC_0002.WAV', 'more', of='REC_0001.WAV', seq=1)])[0]['project']; self.addCleanup(shutil.rmtree, self.p, True)
        run_np('--project', self.p, '--rescan'); see = lambda: (self.pc().get('audio_joins'), self.pc().get('cam_joins'), [x['audio']['file'] for x in self.pc()['speakers']]); a = see(); self.assertTrue(a[0] and a[1], a)
        for f in ('REC_0001.WAV', 'REC_0002.WAV', 'cam_c.mp4', 'cam_c2.mp4'):
            with self.subTest(f): os.chmod(d + '/' + f, 0); run_np('--project', self.p, '--rescan'); b = see(); os.chmod(d + '/' + f, 0o644); self.assertEqual(b, a); run_np('--project', self.p, '--rescan'); self.assertEqual(see(), a)
        ps = [d + '/REC_0001.WAV', d + '/REC_0002.WAV']; self.assertEqual(C.join_kept(a[0][0]['file'], ps), ''); os.chmod(ps[1], 0); self.assertTrue(C.join_kept(a[0][0]['file'], ps)); os.utime(ps[1], (1, 1)); self.assertEqual(C.join_kept(a[0][0]['file'], ps), ''); os.chmod(ps[1], 0o644)

    def test_unreadable_reel(self):
        """短片專案：確認過「使用」的素材讀不到時，改別的一列再按套用，素材清單不可以少"""
        sg = run_np('--suggest', '--media', self.m, '--mode', 'reel')[0]; f = os.path.join(self.d, 'reel_u.json'); json.dump({'items': [{'rel': r['rel'], 'channel': None, 'role': 'use' if r['kind'] == 'video' else 'unused', 'speaker': ''} for r in sg['rows']]}, open(f, 'w', encoding='utf-8'))
        self.p = run_np('--media', self.m, '--mode', 'reel', '--dir', os.path.join(self.d, 'pj_reel_u'), '--assign', f)[0]['project']; self.addCleanup(shutil.rmtree, self.p, True)
        self.window("mm.setRole(R.findIndex(r=>r.rel==='cam_b.mp4'),'unused');"); a = self.spec()['media']['files']; self.assertIn('cam_a.mp4', a); self.assertNotIn('cam_b.mp4', a)
        self.lock('cam_a.mp4'); self.window("mm.setRole(R.findIndex(r=>r.rel==='cam_c.mp4'),'unused');"); self.assertEqual(self.spec()['media']['files'], [x for x in a if x != 'cam_c.mp4'])

    def test_unreadable_is_told(self):
        """視窗要在按套用之前寫清楚：哪一支、原本做什麼、會保留；沒在用的壞檔、真的不在的檔照舊"""
        self.start('m1'); self.lock('cam_a.mp4', 'POLY.wav'); os.rename(self.m + '/cam_c.mp4', self.d + '/cam_c.mp4'); self.addCleanup(lambda: os.path.exists(self.d + '/cam_c.mp4') and os.rename(self.d + '/cam_c.mp4', self.m + '/cam_c.mp4'))
        sg = run_np('--suggest', '--project', self.p)[0]; u = {x['rel']: x.get('keep') for x in sg['unsupported']}; self.assertEqual([i['speaker'] for i in u['cam_a.mp4']], ['甲']); self.assertFalse(u['POLY.wav']); self.assertNotIn('cam_c.mp4', u)
        r = subprocess.run(['node', '-e', WIN.replace('rows:mm.rows()}', 'rows:mm.rows(),red:els.unsup.innerHTML}').replace("{zh:J(", "{'zh-TW':J("), os.path.join(ROOT, 'desktop', 'mediamap.html')], input=json.dumps({'sg': sg, 'act': '', 'dups': None}), capture_output=True, text=True, encoding='utf-8'); red = json.loads(r.stdout)['red']
        for x in ('cam_a.mp4', '暫時讀不到', '特寫', '甲', 'POLY.wav', '看得到但不能用'): self.assertIn(x, red)
        sg = run_np('--suggest', '--project', self.p, '--mode', 'reel')[0]; self.assertFalse([x for x in sg['unsupported'] if x.get('keep')])      # 換另一種版面＝純建議，不帶

    # ---- 接縫空檔、主全景：別的檔讀不到或不見時照舊（nx-82-seam）----
    CUTS = {'停1秒': ((0, 16), (17, 40)), '停10秒': ((0, 12), (22, 40)), '兩個接縫': ((0, 10), (11, 21), (31, 40))}
    PICK = "const i=R.findIndex(r=>r.rel==='later.wav');mm.setRole(i,'speaker');R[i].speaker='丙';"

    def recorder(self, name, cuts, wide='cam.mp4'):
        """一台錄音機兩支分軌（甲、乙，麥互相收得到對方）、中間停過；相機一直在錄。回素材資料夾"""
        d = os.path.join(self.d, name).replace('\\', '/'); os.makedirs(d); self.addCleanup(shutil.rmtree, d, True); T = 10 * 3600 * 48000; one = lambda rel, role, sp='', **kw: dict({'rel': rel, 'channel': None, 'role': role, 'speaker': sp}, **kw)
        for t, x in (('A', A + B * .6), ('B', B + A * .6)): [wav(d + '/REC_%s_%04d.WAV' % (t, n), [x[a * 48000:b * 48000]], T + a * 48000) for n, (a, b) in enumerate(cuts, 1)]
        camera(d + '/cam.mp4', [[(A + B) * .5]]); wav(d + '/later.wav', [A[:48000]]); its = [one(wide, 'wide'), one('later.wav', 'unused')] + ([one('cam.mp4', 'unused')] if wide != 'cam.mp4' else []); wide == 'odd.mp4' and self.odd(d, cuts[0][1] + 2)
        for t, w in (('A', '甲'), ('B', '乙')): its += [one('REC_%s_0001.WAV' % t, 'speaker', w)] + [one('REC_%s_%04d.WAV' % (t, n), 'more', of='REC_%s_0001.WAV' % t, seq=n - 1) for n in range(2, len(cuts) + 1)]
        self.p = self.build(d, name, its)[0]['project']; self.addCleanup(shutil.rmtree, self.p, True); run_np('--project', self.p, '--rescan'); return d

    def heard(self):
        """{人: (長度秒, 內容)}"""
        out = {}
        for x in self.pc()['speakers']:
            if x['name'] in '甲乙':
                with open(x['audio']['file'], 'rb') as f: out[x['name']] = (round(C.wav_meta(x['audio']['file'])['nsamp'] / 48000, 3), hashlib.md5(f.read()).hexdigest())
        return out

    def hide(self, d, fs, gone):
        """讓 d 裡的 fs 讀不到（檔還在）或整支不見。回「恢復」的函式"""
        if not gone:
            m, self.m = self.m, d
            try: free = self.lock(*fs)
            finally: self.m = m
            return free
        w = tempfile.mkdtemp(dir=self.d); [os.rename(d + '/' + f, w + '/' + f) for f in fs]
        return lambda: [os.rename(w + '/' + f, d + '/' + f) for f in fs]

    def seam_all(self, cut):
        """每一種操作：讀不到／整支不見 × 哪幾支 × 重新掃描／改別的一列套用／沒改就套用／多了新檔套用；接著再掃一次、恢復後不改就套用、恢復後再掃。沒出事的那支分軌逐位元組照舊"""
        for gone in (False, True):
            for fs in (['cam.mp4'], ['cam.mp4', 'REC_B_0002.WAV'], ['cam.mp4', 'REC_A_0002.WAV'], ['REC_B_0002.WAV']):
                for how in ('重新掃描', '改別的一列', '沒改', '新檔'):
                    with self.subTest(cut, gone=gone, fs=fs, how=how):
                        self.doCleanups(); d = self.recorder('sm', self.CUTS[cut]); a = self.heard(); self.assertEqual({k: v[0] for k, v in a.items()}, {'甲': 40.0, '乙': 40.0}); free = self.hide(d, fs, gone)
                        hurt = [w for t, w in (('REC_A', '甲'), ('REC_B', '乙')) if gone and any(t in f for f in fs)]; pick = lambda h: {k: v for k, v in h.items() if k not in hurt}; same = lambda at: self.assertEqual(pick(self.heard()), pick(a), at)      # 自己有一段整支不見的分軌：只剩前面幾段，本來就這樣
                        if how == '新檔': shutil.copyfile(d + '/later.wav', d + '/zz_new.wav')
                        if how == '重新掃描': told = [n for n in run_np('--project', self.p, '--rescan')[0]['notes'] if '沿用' in n]; self.assertEqual(len(told), len(self.CUTS[cut]) - 1 if 'cam.mp4' in fs and (gone or len(fs) > 1) else 0, told)      # 有沿用就要講
                        else: self.window(self.PICK if how == '改別的一列' else '')
                        same('當下'); run_np('--project', self.p, '--rescan'); same('再掃一次'); free(); self.window(); same('恢復後不改就套用'); run_np('--project', self.p, '--rescan'); same('恢復後再掃')
                        if how == '重新掃描': self.assertEqual(self.heard(), a)

    def test_seam_1s(self): self.seam_all('停1秒')
    def test_seam_10s(self): self.seam_all('停10秒')
    def test_seam_two(self): self.seam_all('兩個接縫')

    def seam_unit(self, cut):
        """直接叫 common.rec_seams 用的：(甲的各段, 相機, 量一次的函式, 記錄, 清掉紀錄的函式, 紀錄檔)"""
        d = self.recorder('su', self.CUTS[cut]); w = tempfile.mkdtemp(dir=self.d); out = w + '/x.wav'; log = []; P = [d + '/REC_A_%04d.WAV' % n for n in range(1, len(self.CUTS[cut]) + 1)]
        def go(ps, others, to=out, memo=None, peers=()): log.clear(); return C.rec_seams(ps, [C.rec_info(p) for p in ps], others, to, log=log.append, memo=memo, **({'peers': peers} if peers else {}))
        return P, d + '/cam.mp4', go, log, lambda: [os.remove(w + '/' + f) for f in os.listdir(w)], out

    def test_seam_rules(self):
        """沿用只限各段都沒變：換了內容、增減、換順序＝照舊重新量；沿用要寫一行；舊版留下的紀錄也認得"""
        P, cam, go, log, wipe, out = self.seam_unit('兩個接縫'); js = out + '.seam.json'; kept = lambda: [x for x in log if '沿用' in x]; Q = [p.replace('_A_', '_B_') for p in P]
        def fresh(): wipe(); self.assertEqual(go(P, [cam]), [1.0, 10.0]); self.assertFalse(kept())
        fresh(); self.assertEqual(go(P, []), [1.0, 10.0]); self.assertEqual(len(kept()), 2, log); self.assertEqual(go(P, []), [1.0, 10.0]); self.assertEqual(go(P, [cam]), [1.0, 10.0])
        for ps in (P[:2], P[1:], [P[0], P[2]], [P[1], P[0], P[2]], P + [Q[0]]):
            with self.subTest([os.path.basename(p) for p in ps]): fresh(); g = go(ps, []); self.assertEqual(g, [0.0] * (len(ps) - 1)); self.assertFalse(kept())
        with self.subTest('舊版的紀錄'): fresh(); m = C.load_json(js); C.save_json(js, {'sig': '2|%s|%s' % ('|'.join(C.file_sig(p) for p in P), C.file_sig(cam)), 'gaps': m['gaps']}); self.assertEqual(go(P, []), [1.0, 10.0])
        with self.subTest('舊版：跟另一支分軌共用接縫的那支沒有留紀錄'): fresh(); C.rec_join(P, out, [1.0, 10.0]); os.remove(js); self.assertEqual(go(P, []), [1.0, 10.0])
        with self.subTest('跟另一支分軌共用接縫'): wipe(); memo = {}; go(Q, [cam], out + '.b.wav', memo); self.assertEqual(go(P, [cam], memo=memo), [1.0, 10.0]); self.assertEqual(go(P, []), [1.0, 10.0])
        with self.subTest('換了內容'): fresh(); os.utime(P[1], (1, 1)); self.assertEqual(go(P, []), [0.0, 0.0]); self.assertFalse(kept())

    def odd(self, d, cut):
        """中間掉過 5 秒的相機（cut＝從第幾秒掉）：單獨拿它量，空檔會少 5 秒"""
        x = (A + B) * .4; camera(d + '/odd.mp4', [[np.concatenate([x[:cut * 48000], x[(cut + 5) * 48000:]])]], 35); return d + '/odd.mp4'

    def swaps(self, go, wipe, log, good, odd, bad, want, tc):
        """錄音機、相機聲音同一套規則（準的 good、自己漏錄 5 秒的 odd；tc＝有時間碼可以判斷）。不一樣又沒有時間碼＝照上次的並講出是哪兩支"""
        said = lambda: [x for x in log if '兩台量到的' in x and os.path.basename(good) in x and os.path.basename(odd) in x]; d = os.path.dirname(good)
        def at(o):                                             # 沒列出來的＝檔真的不見（檔還在、沒列出來＝使用者停用，見 benched）
            for p in (good, odd): os.path.exists(p) != (p in o) and os.rename(*((p + '.away', p) if p in o else (p, p + '.away')))
        def run(*steps, first=True):
            first and wipe()
            for o, w, tell in steps: at(o); self.assertEqual(go(o), w, [os.path.basename(p) for p in o]); self.assertEqual(bool(said()), tell and not tc, log)
        with self.subTest('量錯之後換上準的'): run(([odd], bad, False), ([good], want, False), ([good], want, False), ([odd], want, False), ([], want, False), ([good, odd], want, True))
        with self.subTest('準的在，多加一台漏錄的'): run(([good], want, False), ([good, odd], want, True), ([odd, good], want, True), ([good], want, False), ([good, odd], want, True), ([odd], want, False))
        with self.subTest('準的不在，換上一台沒聽過的漏錄的：有時間碼照時間碼，沒有就只能用新的'): run(([good], want, False), ([odd], want if tc else bad, False))
        with self.subTest('漏錄的先在，準的加進來，再把漏錄的移走'): run(([odd], bad, False), ([odd, good], want if tc else bad, True), ([odd, good], want if tc else bad, True), ([good], want, False), ([odd], want, False))
        with self.subTest('兩台第一次就一起量'): run(([good, odd], want, True), ([odd], want, False), ([good], want, False), ([], want, False)); run(([odd, good], want, True))
        with self.subTest('原本沒有依據'): run(([], [0] * len(want), False), ([good], want, False))
        def moved(how):
            f = {'改名': d + '/odd_new.mp4', '搬資料夾': d + '/sub/odd.mp4', '修改時間變': d + '/odd_t.mp4'}[how]; os.makedirs(os.path.dirname(f), exist_ok=True); shutil.copy2(odd, f); return f
        for how in ('改名', '搬資料夾', '修改時間變'):
            for here in (True, False):
                with self.subTest('漏錄的那台只是' + how, 準的還在=here):
                    at([good, odd]); wipe(); f = moved(how); o = f if how == '修改時間變' else odd; self.assertEqual(go([good, o]), want); how == '修改時間變' and os.utime(f, (1.6e9, 1.6e9)); at([good] if here else []); self.assertEqual(go([good, f] if here else [f]), want); at([]); self.assertEqual(go([f]), want); os.remove(f)
        at([good, odd])

    def longer(self, d):
        """聲音多出 5 秒的相機（15 秒那裡重複一段）：單獨拿它量，空檔會多 5 秒"""
        x = (A + B) * .4; camera(d + '/long.mp4', [[np.concatenate([x[:15 * 48000], x[10 * 48000:15 * 48000], x[15 * 48000:]])]], 45); return d + '/long.mp4'

    def benched(self, go, wipe, log, good, bad, both, only, js, tc):
        """使用者把一台改成不使用（檔還在，只是這次沒列進來）：它說過的秒數不算數，改用還在的那台，長短都可以。準的說 10 秒；both＝兩台第一次一起量、only＝只剩不準的那台"""
        said = lambda k: [x for x in log if k in x]; away = lambda p: os.rename(p, p + '.away'); back = lambda p: os.rename(p + '.away', p); n = os.path.basename(bad); keep = bad + '.orig'; shutil.copy2(bad, keep)
        def wipe(w=wipe): w(); [os.path.exists(p) and os.remove(p) for p in (bad + '.away', bad + '.new.mp4')]; shutil.copy2(keep, bad)      # 每一項都從兩台都在開始
        def eq(o, w, *a): self.assertEqual(go(o), [w], a or [os.path.basename(p) for p in o])
        with self.subTest(n + ' 停用、再掃、移走、放回來再用'):
            wipe(); eq([good, bad], both); eq([good], 10); self.assertFalse(said('沿用'), log); eq([good], 10); away(bad); eq([good], 10); eq([good], 10); back(bad); eq([good, bad], 10); self.assertEqual(bool(said('兩台量到的')), not tc, log); eq([good], 10)
        with self.subTest(n + ' 停用的是準的那台'): wipe(); eq([good, bad], both); eq([bad], only); eq([bad], only); eq([good, bad], only); eq([good], 10)
        with self.subTest(n + ' 不見了＝照舊沿用'): wipe(); eq([good, bad], both); away(bad); eq([good], both); self.assertEqual(bool(said('沿用')), both != 10, log); eq([good], both); self.assertEqual(bool(said('沿用')), both != 10, '再掃一次也要講：%s' % log); back(bad); eq([good], 10)
        with self.subTest(n + ' 沒有別台可以用＝沿用，每次都講'): wipe(); eq([bad], only); eq([], only); self.assertTrue(said('沿用')); t = list(log); eq([], only); self.assertEqual(log, t); eq([good], 10)
        with self.subTest(n + ' 改名之後才停用'): wipe(); eq([good, bad], both); r = bad + '.new.mp4'; os.rename(bad, r); eq([good, r], both); eq([good], 10); os.rename(r, bad)
        with self.subTest(n + ' 修改時間變了之後才停用'): wipe(); t = os.stat(bad); eq([good, bad], both); os.utime(bad, (1.5e9, 1.5e9)); eq([good, bad], both); eq([good], 10); os.utime(bad, (t.st_atime, t.st_mtime))
        with self.subTest(n + ' 紀錄沒記每台各說幾秒（-81 的）'): wipe(); eq([good, bad], both); m = C.load_json(js); C.save_json(js, {k: v for k, v in m.items() if k not in ('votes', 'by', 'unread', 'heard', 'kept')}); eq([good], 10)
        if os.name != 'nt':
            with self.subTest(n + ' 還列著、只是讀不到＝照舊'): wipe(); eq([good, bad], both); os.chmod(bad, 0); eq([good, bad], both); eq([good, bad], both); eq([good], both); os.chmod(bad, 0o644); eq([good], 10)

    def put_back(self, go, wipe, log, good, odd, part, js, swap):
        """準的那台只是檔案不見、漏錄的還在，這時重新複製一段＝只能照漏錄的（5 秒），要講原本靠哪一支、現在剩哪一支；準的放回來就回到 10 秒並講一聲；一直沒回來＝維持；停用＝不恢復"""
        g, o = os.path.basename(good), os.path.basename(odd); keep = part + '.orig'; shutil.copy2(part, keep); n = iter(range(1, 99)); recopy = lambda: os.utime(part, (1.2e9 + next(n) * 10,) * 2); away = lambda: os.rename(good, good + '.away'); back = lambda: os.rename(good + '.away', good)
        told = lambda: [x for x in log if '原本是靠' in x]; again = lambda: [x for x in log if '放回來了' in x]
        def wipe(w=wipe): w(); os.path.exists(good + '.away') and back(); os.chmod(good, 0o644); shutil.copy2(keep, part)
        def eq(L, w, tell): self.assertEqual(go(L), [w], log); self.assertEqual(bool(told()), tell, log)
        def short(first=(good, odd)): wipe(); eq(list(first), 10, False); away(); recopy(); eq([odd], 5, True); t = told(); self.assertEqual(len(t), 1); [self.assertIn(x, t[0]) for x in (g, o, '10.00', '5.00')]; return t
        def restored(): eq([good, odd], 10, False); self.assertEqual(len(again()), 1, log); self.assertIn(g, again()[0]); self.assertIn('10.00', again()[0]); eq([good, odd], 10, False); self.assertFalse(again())
        with self.subTest('放回來'): t = short(); eq([odd], 5, True); self.assertEqual(told(), t, '再掃一次一字不差'); back(); restored(); away(); eq([odd], 10, False)
        with self.subTest('放回來、漏錄的同時停用'): short(); back(); self.assertEqual(go([good]), [10]); self.assertEqual(go([good]), [10])
        with self.subTest('還沒回來又重新複製一次'): short(); recopy(); eq([odd], 5, True); self.assertIn(g, told()[0]); self.assertIn('10.00', told()[0]); back(); restored()
        with self.subTest('放回來的同時又重新複製一次'): short(); back(); recopy(); eq([good, odd], 10, False)
        with self.subTest('放回來但停用：不恢復，也不再叫人放回來'): short(); back(); eq([odd], 5, False); eq([odd], 5, False); eq([good, odd], 5, False)
        with self.subTest('沒有重新複製，準的不見時加了沒聽過的漏錄那台'): wipe(); eq([good], 10, False); away(); eq([odd], 5, True); back(); restored()
        with self.subTest('原本是漏錄的那台、比較短：不算，照舊'): wipe(); eq([odd], 5, False); os.rename(odd, odd + '.away'); recopy(); eq([good], 10, False); os.rename(odd + '.away', odd); eq([good, odd], 10, False); self.assertFalse(again())
        with self.subTest('-81 的紀錄'): wipe(); eq([good, odd], 10, False); m = C.load_json(js); C.save_json(js, {k: v for k, v in m.items() if k not in ('votes', 'by', 'unread', 'heard', 'kept', 'held')}); away(); recopy(); eq([odd], 5, True); back(); restored()
        with self.subTest('那一段其實換了內容（停 3 秒）：放回來不可以回到 10 秒'): wipe(); eq([good, odd], 10, False); away(); swap(); go([odd]); back(); [self.assertNotEqual(go([good, odd]), [10], log) or self.assertFalse(again()) for _ in range(2)]
        if os.name != 'nt':
            with self.subTest('不是不見，是暫時讀不到'): wipe(); eq([good, odd], 10, False); os.chmod(good, 0); recopy(); eq([good, odd], 5, True); eq([good, odd], 5, True); os.chmod(good, 0o644); restored()
        wipe()

    def test_seam_put_back(self):
        """只有一支錄音、沒有時間碼的錄音機"""
        P, cam, go, log, wipe, out = self.seam_unit('停10秒'); d = os.path.dirname(cam); x = A + B * .6; Q = [d + '/z_0001.wav', d + '/z_0002.wav']; [wav(q, [x[a * 48000:b * 48000]]) for q, (a, b) in zip(Q, self.CUTS['停10秒'])]
        self.put_back(lambda o: [round(v) for v in go(Q, o)], wipe, log, cam, self.odd(d, 14), Q[1], out + '.seam.json', lambda: (wav(Q[1], [x[15 * 48000:33 * 48000]]), os.utime(Q[1], (1e9, 1e9))))

    def test_cam_seam_put_back(self):
        d, ref, go, log, wipe, js = self.cam_unit(); x = A + B * .6
        self.put_back(go, wipe, log, ref, self.odd(d, 14), d + '/cam_2.mp4', js, lambda: (camera(d + '/cam_2.mp4', [[(c * .5)[15 * 48000:33 * 48000]] for c in (x, B + A * .6)], 18), os.utime(d + '/cam_2.mp4', (1e9, 1e9))))

    def test_seam_put_back_project(self):
        """整個專案：影音對齊過之後，準的全景不見、重新複製一段、再掃＝提示原本靠哪一支，也提示要重跑、先前匯出的交棒檔要重新匯出；放回來再掃＝回到 10 秒"""
        one = lambda rel, role, sp='', **kw: dict({'rel': rel, 'channel': None, 'role': role, 'speaker': sp}, **kw); x = A + B * .6; sr = 48000; d = os.path.join(self.d, 'pb').replace('\\', '/'); os.makedirs(d); self.addCleanup(shutil.rmtree, d, True)
        camera(d + '/good.mp4', [[(A + B) * .4]]); self.odd(d, 14); [wav(d + '/REC_%04d.WAV' % n, [x[p * sr:q * sr]]) for n, (p, q) in enumerate(self.CUTS['停10秒'], 1)]; its = [one('good.mp4', 'wide'), one('odd.mp4', 'close', '甲'), one('REC_0001.WAV', 'speaker', '甲'), one('REC_0002.WAV', 'more', of='REC_0001.WAV', seq=1)]
        self.p = self.build(d, 'pb', its)[0]['project']; self.addCleanup(shutil.rmtree, self.p, True); os.makedirs(self.p + '/talk', exist_ok=True); C.save_json(self.p + '/talk/av_sync.json', {}); gap = lambda: round(C.wav_meta(self.pc()['speakers'][0]['audio']['file'])['nsamp'] / sr - 30); note = lambda: self.pc().get('seam_note') or {}; scan = lambda: run_np('--project', self.p, '--rescan')
        self.assertEqual(gap(), 10); scan(); self.assertEqual(gap(), 10); self.assertNotIn('redo', note()); os.rename(d + '/good.mp4', self.d + '/good.away'); os.utime(d + '/REC_0002.WAV', (1e9, 1e9)); scan(); n = note(); self.assertEqual(gap(), 5); t = [m for m in n['say'] if '原本是靠' in m]; self.assertEqual(len(t), 1, n); self.assertIn('good.mp4', t[0]); self.assertIn('odd.mp4', t[0]); self.assertIn('重新匯出', n['redo']); scan(); self.assertEqual(note(), n)
        os.rename(self.d + '/good.away', d + '/good.mp4'); scan(); self.assertEqual(gap(), 10); self.assertTrue([m for m in note()['say'] if '放回來了' in m], note()); self.assertIn('重新匯出', note()['redo']); scan(); self.assertEqual(gap(), 10)

    def test_seam_benched(self):
        P, cam, go, log, wipe, out = self.seam_unit('停10秒'); d = os.path.dirname(cam); x = (A + B * .6); Q = [d + '/z_0001.wav', d + '/z_0002.wav']; [wav(q, [x[a * 48000:b * 48000]]) for q, (a, b) in zip(Q, self.CUTS['停10秒'])]; js = out + '.seam.json'; g = lambda ps: lambda o: [round(v) for v in go(ps, o)]
        self.benched(g(Q), wipe, log, cam, self.longer(d), 15, 15, js, False); self.benched(g(Q), wipe, log, cam, self.odd(d, 14), 10, 5, js, False)
        with self.subTest('有時間碼：照時間碼，停用哪一台都一樣'): bad = self.longer(d); wipe(); self.assertEqual([g(P)(o) for o in ([cam, bad], [cam], [cam, bad], [bad], [cam])], [[10]] * 5)

    def test_cam_seam_benched(self):
        d, ref, go, log, wipe, js = self.cam_unit(); self.benched(go, wipe, log, ref, self.longer(d), 15, 15, js, False); self.benched(go, wipe, log, ref, self.odd(d, 14), 10, 5, js, False)

    def test_seam_benched_project(self):
        """整個專案走一遍：兩台第一次就一起量，照提示把聲音多出來的那台改成不使用＝空檔改回 10 秒；再掃一次、把檔移走再掃也是。錄音機與相機聲音"""
        one = lambda rel, role, sp='', **kw: dict({'rel': rel, 'channel': None, 'role': role, 'speaker': sp}, **kw); x = A + B * .6; sr = 48000; T = C.load_tools()
        for kind in ('錄音機', '相機聲音'):
            for bad, first in ((self.longer, 15), (lambda d: self.odd(d, 14), 10)):
                with self.subTest(kind, first=first):
                    self.doCleanups(); d = os.path.join(self.d, 'bn').replace('\\', '/'); os.makedirs(d); self.addCleanup(shutil.rmtree, d, True); camera(d + '/good.mp4', [[(A + B) * .4]]); b = os.path.basename(bad(d)); wav(d + '/later.wav', [A[:sr]])
                    for n, (p, q) in enumerate(self.CUTS['停10秒'], 1): wav(d + '/REC_%04d.WAV' % n, [x[p * sr:q * sr]]) if kind == '錄音機' else camera(d + '/c_%d.mp4' % n, [[(c * .5)[p * sr:q * sr] for c in (x, B + A * .6)]], q - p)
                    its = [one('good.mp4', 'wide'), one(b, 'close', '甲'), one('REC_0001.WAV', 'speaker', '甲'), one('REC_0002.WAV', 'more', of='REC_0001.WAV', seq=1)] if kind == '錄音機' else [one('c_1.mp4', 'wide'), one('c_1.mp4', 'speaker', '乙', stream=0), one('c_2.mp4', 'more', of='c_1.mp4', seq=1), one('good.mp4', 'close'), one(b, 'close')]
                    self.p = self.build(d, 'bn', its + [one('later.wav', 'unused')])[0]['project']; self.addCleanup(shutil.rmtree, self.p, True); say = lambda: ' '.join((self.pc().get('seam_note') or {}).get('say') or [])
                    gap = lambda: round(C.wav_meta(self.pc()['speakers'][0]['audio']['file'])['nsamp'] / sr - 30) if kind == '錄音機' else round(self.pc()['cam_joins'][0]['gaps'][0])
                    def off(b):                                # 錄音機：真的視窗；相機聲音：直接送視窗按確定時送的那一份（這種素材視窗不列相機聲音，會把乙整個拿掉，-81 就這樣，另外處理）
                        if kind == '錄音機': return self.window("mm.setRole(R.findIndex(r=>r.rel==='%s'&&r.kind==='video'),'unused');" % b)
                        f = os.path.join(self.d, 'off.json'); C.save_json(f, {'items': [dict(i, role='unused', speaker='') if i['rel'] == b else i for i in self.spec()['media_map']['items']]}); run_np('--project', self.p, '--rescan', '--assign', f)
                    self.assertEqual(gap(), first); self.assertIn('兩台量到的', say()); off(b); self.assertEqual((gap(), say(), [q['name'] for q in self.pc()['speakers']]), (10, '', ['甲' if kind == '錄音機' else '乙'])); run_np('--project', self.p, '--rescan'); self.assertEqual((gap(), say()), (10, '')); os.remove(d + '/' + b); run_np('--project', self.p, '--rescan'); self.assertEqual((gap(), say()), (10, ''))

    def test_seam_kept_is_told(self):
        """甲的後段換過、沒辦法重新確認而沿用同組的空檔：講哪一支換過、沿用幾秒；不可以寫「各段錄音沒變」；再掃一次照樣講、一字不差；量得出來就不講"""
        P, cam, go, log, wipe, out = self.seam_unit('停10秒'); d = os.path.dirname(cam); Q = [p.replace('_A_', '_B_') for p in P]; ob = out + '.b.wav'; T = 10 * 3600 * 48000; old = open(P[1], 'rb').read(); team = {'A': (P, out), 'B': (Q, ob)}; w = lambda x: (wav(P[1], [x[15 * 48000:33 * 48000]], T + 15 * 48000), os.utime(P[1], (1e9, 1e9)))
        def run(order, others): memo = {}; o = []; g = []; [(g.append(round(go(team[t][0], others, team[t][1], memo, [team[x] for x in order if x != t])[0])), o.extend(log)) for t in order]; return g, [x for x in o if '沿用' in x]
        def told(order, others): g, o = run(order, others); self.assertEqual((g, len(o)), ([10, 10], 1), o); self.assertIn('「REC_A_0002.WAV」換過', o[0]); self.assertIn('10.00', o[0]); self.assertNotIn('REC_B', o[0]); self.assertNotIn('沒變', o[0]); return o
        for order in ('AB', 'BA'):
            for nm, x, others in (('相機在、那段量不出來', A, [cam]), ('相機不在', A + B * .6, [])):
                with self.subTest(nm, order=order):
                    open(P[1], 'wb').write(old); wipe(); self.assertEqual(run(order, [cam]), ([10, 10], [])); w(x); a = told(order, others); self.assertEqual(told(order, others), a); self.assertEqual(told(order[::-1], others), a)
                    if not others: self.assertEqual(run(order, [cam]), ([3, 3], [])); self.assertEqual(run(order, [cam]), ([3, 3], []))      # 相機回來：換過的那支要重新量
                    else: open(P[1], 'wb').write(old); os.utime(P[1], (1.1e9, 1.1e9)); self.assertEqual(run(order, [cam]), ([10, 10], [])); self.assertEqual(run(order, [cam]), ([10, 10], []))
        with self.subTest('只有相機不在、沒有換過：每次都講，相機回來就不講'): wipe(); run('AB', [cam]); a = run('AB', []); self.assertIn('沒變', a[1][0]); self.assertEqual(run('AB', []), a); self.assertEqual(run('AB', [cam]), ([10, 10], [])); self.assertEqual(run('AB', [cam]), ([10, 10], []))
        with self.subTest('換過的是前面不相干的段'):
            for t in 'AB': [wav(d + '/T_%s_%04d.WAV' % (t, n), [(A + B * .6 if t == 'A' else B + A * .6)[a * 48000:b * 48000]], T + a * 48000) for n, (a, b) in enumerate(self.CUTS['兩個接縫'], 1)]
            team.update({t: ([d + '/T_%s_%04d.WAV' % (t, n) for n in (1, 2, 3)], out + '.t%s.wav' % t) for t in 'AB'}); wipe(); run('AB', [cam]); os.utime(team['A'][0][2], (1e9, 1e9)); o = run('AB', [])[1]; self.assertEqual([('換過' in x, '沒變' in x) for x in o], [(False, True), (True, False)], o); self.assertEqual(run('AB', [])[1], o)

    def test_cam_seam_kept_is_told(self):
        """相機聲音：量空檔的那台不在＝每次都講，內容一樣；回來就不講"""
        d, ref, go, log, wipe, _ = self.cam_unit(); f = lambda: [x for x in log if '沿用' in x]; self.assertEqual(go([ref]), [10]); self.assertFalse(f()); os.rename(ref, ref + '.away'); self.assertEqual(go([]), [10]); a = f(); self.assertEqual(len(a), 1); self.assertEqual(go([]), [10]); self.assertEqual(f(), a); os.rename(ref + '.away', ref); self.assertEqual(go([ref]), [10]); self.assertFalse(f()); self.assertEqual(go([ref]), [10]); self.assertFalse(f())

    def test_seam_kept_note(self):
        """任務區：沿用的提示重新掃描之後還在；使用者關掉過、內容沒變就不再跳；內容變了（又換了一支）才再跳"""
        d = self.recorder('kn', self.CUTS['停10秒']); T = 10 * 3600 * 48000; scan = lambda: run_np('--project', self.p, '--rescan'); note = lambda: self.pc().get('seam_note') or {}; self.assertEqual(note(), {}); a = self.heard()
        wav(d + '/REC_A_0002.WAV', [A[15 * 48000:33 * 48000]], T + 15 * 48000); os.utime(d + '/REC_A_0002.WAV', (1e9, 1e9)); scan(); n = note(); self.assertEqual(len(n['say']), 1, n); self.assertIn('「REC_A_0002.WAV」換過', n['say'][0]); self.assertEqual({k: v[0] for k, v in self.heard().items()}, {k: v[0] for k, v in a.items()}); scan(); self.assertEqual(note(), n)
        s = self.spec(); s['podcast']['seam_note']['hidden'] = True; self.write(s); scan(); self.assertEqual(note(), dict(n, hidden=True)); os.remove(d + '/cam.mp4'); os.utime(d + '/REC_B_0002.WAV', (1e9, 1e9)); scan(); self.assertTrue(note().get('say')); self.assertNotIn('hidden', note())

    def test_seam_other_device(self):
        P, cam, go, log, wipe, _ = self.seam_unit('停10秒'); d = os.path.dirname(cam); odd = self.odd(d, 14); x = (A + B * .6); Q = [d + '/z_0001.wav', d + '/z_0002.wav']; [wav(q, [x[a * 48000:b * 48000]]) for q, (a, b) in zip(Q, self.CUTS['停10秒'])]
        for ps, tc in ((P, True), (Q, False)):
            with self.subTest(時間碼=tc): self.swaps(lambda o: [round(g) for g in go(ps, o)], wipe, log, cam, odd, [5], [10], tc)

    def test_seam_one_track_replaced(self):
        """只有甲的後段真的換了內容（長度一樣、實際停 3 秒）：相機在＝重新聽，整組 3 秒；相機不在＝證明不了，照乙的紀錄 10 秒。先算哪一支都一樣"""
        P, cam, go, log, wipe, out = self.seam_unit('停10秒'); team = {'A': (P, out), 'B': ([p.replace('_A_', '_B_') for p in P], out + '.b.wav')}; T = 10 * 3600 * 48000; old = open(P[1], 'rb').read()
        def run(order, others): memo = {}; return {t: [round(g) for g in go(team[t][0], others, team[t][1], memo, [team[x] for x in order if x != t])] for t in order}
        for order in ('AB', 'BA'):
            for others, want in (([cam], 3), ([], 10)):
                with self.subTest(order, 相機=bool(others)):
                    open(P[1], 'wb').write(old); wipe(); self.assertEqual(run(order, [cam]), {'A': [10], 'B': [10]}); wav(P[1], [(A + B * .6)[15 * 48000:33 * 48000]], T + 15 * 48000); os.utime(P[1], (1e9, 1e9)); self.assertEqual(run(order, others), {'A': [want], 'B': [want]}); self.assertEqual(run(order[::-1], others), {'A': [want], 'B': [want]})

    def test_seam_one_track_recopied(self):
        """甲的後段只是重新複製（內容一樣、修改時間變）、準的相機不在、以前就聽過的漏錄那台在：它說的跟上次一樣，不是新證據，照上次的 10 秒"""
        P, cam, go, log, wipe, out = self.seam_unit('停10秒'); d = os.path.dirname(cam); odd = self.odd(d, 14); Q = [p.replace('_A_', '_B_') for p in P]; ob = out + '.b.wav'; x = A + B * .6
        for tc in (True, False):
            a, b = (P, Q) if tc else ([d + '/z_0001.wav', d + '/z_0002.wav'], [d + '/y_0001.wav', d + '/y_0002.wav'])
            if not tc: [wav(p, [y[i * 48000:j * 48000]]) for ps, y in ((a, x), (b, B + A * .6)) for p, (i, j) in zip(ps, self.CUTS['停10秒'])]
            def run(others): memo = {}; os.path.exists(cam) != (cam in others) and os.rename(*((cam + '.away', cam) if cam in others else (cam, cam + '.away'))); return [round(g) for ps, o, pe in ((a, out, (b, ob)), (b, ob, (a, out))) for g in go(ps, others, o, memo, [pe])]
            for i, first in enumerate(([cam, odd], [cam])):
                with self.subTest(時間碼=tc, 漏錄的以前聽過=not i):
                    wipe(); self.assertEqual(run(first), [10, 10]); os.utime(a[1], (1e9 + i, 1e9 + i)); self.assertEqual(run([odd]), [10, 10] if tc or not i else [5, 5]); self.assertEqual(run([cam, odd]), [10, 10])

    def test_seam_team_records_differ(self):
        """寫紀錄寫到一半被中斷，同組兩份說的不一樣：相機在＝全部再聽一次，兩支一起改對"""
        P, cam, go, log, wipe, out = self.seam_unit('停10秒'); Q = [p.replace('_A_', '_B_') for p in P]; ob = out + '.b.wav'
        def run(): memo = {}; return [round(g) for ps, o, pe in ((P, out, (Q, ob)), (Q, ob, (P, out))) for g in go(ps, [cam], o, memo, [pe])]
        for f in (out, ob):
            with self.subTest(os.path.basename(f)):
                wipe(); self.assertEqual(run(), [10, 10]); j = json.load(open(f + '.seam.json', encoding='utf-8')); j['gaps'] = [14.0]; j['votes'] = [{k: 14.0 for k in j['votes'][0]}]; json.dump(j, open(f + '.seam.json', 'w', encoding='utf-8')); self.assertEqual(run(), [10, 10]); self.assertEqual(run(), [10, 10])

    def test_seam_add_odd_camera(self):
        """整個專案走一遍：準的全景還在，多加一台自己漏錄 5 秒的特寫＝空檔不變；之後那台改名也不變"""
        d = self.recorder('ao', self.CUTS['停10秒']); a = self.heard(); self.odd(d, 14); self.window("const i=R.findIndex(r=>r.rel==='odd.mp4');mm.setRole(i,'close');R[i].speaker='甲';"); self.assertIn('odd.mp4', json.dumps(self.pc()['speakers'])); self.assertEqual(self.heard(), a)
        os.rename(d + '/odd.mp4', d + '/odd_new.mp4'); self.window("const i=R.findIndex(r=>r.rel==='odd_new.mp4');mm.setRole(i,'close');R[i].speaker='甲';"); self.assertEqual(self.heard(), a); run_np('--project', self.p, '--rescan'); self.assertEqual(self.heard(), a)

    def test_seam_swap_camera(self):
        """整個專案走一遍：全景那台自己漏錄 5 秒、空檔量成 5 秒；換上準的相機＝變 10 秒，重新掃描、把舊相機移走都不會變回去"""
        d = self.recorder('sw', self.CUTS['停10秒'], wide='odd.mp4'); n = lambda: {k: round(v[0]) for k, v in self.heard().items()}; self.assertEqual(n(), {'甲': 35, '乙': 35})
        self.window("mm.setRole(R.findIndex(r=>r.rel==='odd.mp4'),'unused');mm.setRole(R.findIndex(r=>r.rel==='cam.mp4'),'wide');"); self.assertEqual(self.pc()['wide']['camera'], 'cam.mp4'); self.assertEqual(n(), {'甲': 40, '乙': 40}); run_np('--project', self.p, '--rescan'); self.assertEqual(n(), {'甲': 40, '乙': 40}); os.remove(d + '/odd.mp4'); run_np('--project', self.p, '--rescan'); self.assertEqual(n(), {'甲': 40, '乙': 40})

    def test_seam_team(self):
        """同一台錄音機的分軌：只有一支重新複製過（時間變了）、或新加一支檔名排在前面的分軌，量空檔的相機又不在＝整組照有紀錄的那支；跟檔名、清單順序無關"""
        rnd = random.Random(82)
        for how in ('甲重新複製', '乙重新複製', '新加一支'):
            for turn in range(3):
                with self.subTest(how, turn=turn):
                    self.doCleanups(); d = self.recorder('tm', self.CUTS['停10秒']); s = self.spec(); its = s['media_map']['items']; os.remove(d + '/cam.mp4'); T = 10 * 3600 * 48000
                    if how == '新加一支':
                        for n, (a, b) in enumerate(self.CUTS['停10秒'], 1): wav(d + '/REC_0_%04d.WAV' % n, [(A * .5 + B * .5)[a * 48000:b * 48000]], T + a * 48000)
                        its += [{'rel': 'REC_0_0001.WAV', 'channel': None, 'role': 'speaker', 'speaker': '丙'}, {'rel': 'REC_0_0002.WAV', 'channel': None, 'role': 'more', 'speaker': '', 'of': 'REC_0_0001.WAV', 'seq': 1}]
                    else: os.utime(d + '/REC_%s_0002.WAV' % ('A' if how[0] == '甲' else 'B'), (1e9, 1e9))
                    its.sort(key=lambda i: i['rel'], reverse=turn == 1); turn == 2 and rnd.shuffle(its); self.write(s); run_np('--project', self.p, '--rescan')
                    for _ in range(2): self.assertEqual({x['name']: round(C.wav_meta(x['audio']['file'])['nsamp'] / 48000, 2) for x in self.pc()['speakers']}, dict({'甲': 40.0, '乙': 40.0}, **({'丙': 40.0} if how == '新加一支' else {}))); run_np('--project', self.p, '--rescan')

    def test_seam_team_order(self):
        """三支分軌第一次一起量，其中一支幾乎沒聲音、量不出來：先算哪一支結果都一樣；之後相機不在、紀錄剩一支也一樣"""
        P, cam, go, log, wipe, out = self.seam_unit('停10秒'); d = os.path.dirname(cam); T = 10 * 3600 * 48000; [wav(d + '/REC_Q_%04d.WAV' % n, [np.zeros((b - a) * 48000)], T + a * 48000) for n, (a, b) in enumerate(self.CUTS['停10秒'], 1)]
        team = {t: ([p.replace('_A_', '_%s_' % t) for p in P], out + '.%s.wav' % t) for t in 'ABQ'}
        def run(order, others): memo = {}; return {t: go(team[t][0], others, team[t][1], memo, [team[x] for x in order if x != t]) for t in order}
        for order in itertools.permutations('ABQ'):
            with self.subTest(order):
                wipe(); self.assertEqual(run(order, [cam]), {t: [10.0] for t in 'ABQ'})
                for left in 'ABQ': [os.remove(team[t][1] + '.seam.json') for t in 'ABQ' if t != left]; self.assertEqual(run(order, []), {t: [10.0] for t in 'ABQ'}, left)

    @unittest.skipIf(os.name == 'nt', 'Windows 上模擬不了「大小、時間沒變但讀不到」')
    def test_seam_first_unread(self):
        """第一次量時相機讀不到：0 不是定案，要講；還讀不到＝不一直重量；讀得到＝重新量。檔打得開但解不出聲音、真的量過就是 0＝不反覆重量"""
        P, cam, go, log, wipe, out = self.seam_unit('停10秒'); d = os.path.dirname(cam); n = []; tl = C.track_levels; C.track_levels = lambda *a, **k: (n.append(a[0]), tl(*a, **k))[1]; self.addCleanup(setattr, C, 'track_levels', tl)
        said = lambda: [x for x in log if '還不能確定' in x]; os.chmod(cam, 0); self.assertEqual(go(P, [cam]), [0.0]); self.assertEqual(len(said()), 1, log); n.clear(); self.assertEqual(go(P, [cam]), [0.0]); self.assertEqual((n, len(said())), ([], 1)); os.chmod(cam, 0o644); self.assertEqual(go(P, [cam]), [10.0]); self.assertFalse(said()); n.clear(); self.assertEqual(go(P, [cam]), [10.0]); self.assertEqual(n, [])
        with self.subTest('另一台先量到 5 秒，讀不到的那台恢復後能證明是 10 秒'): odd = self.odd(d, 14); wipe(); os.chmod(cam, 0); self.assertEqual(round(go(P, [cam, odd])[0]), 5); self.assertTrue(said()); os.chmod(cam, 0o644); self.assertEqual(go(P, [cam, odd]), [10.0]); self.assertFalse(said())
        with self.subTest('壞檔'):
            wipe(); f = d + '/broken.mp4'; open(f, 'wb').write(b'\0' * 4096); self.assertEqual(go(P, [f]), [0.0]); self.assertFalse(said()); n.clear(); self.assertEqual(go(P, [f]), [0.0]); self.assertEqual(n, [])
        with self.subTest('真的是 0'):
            Q = [d + '/z_0001.wav', d + '/z_0002.wav']; [wav(q, [(A + B * .6)[a * 48000:b * 48000]]) for q, (a, b) in zip(Q, ((0, 18), (18, 40)))]; wipe(); self.assertEqual(go(Q, [cam]), [0.0]); self.assertEqual(C.load_json(out + '.seam.json')['heard'], [True]); n.clear(); self.assertEqual(go(Q, [cam]), [0.0]); self.assertEqual(go(Q, []), [0.0]); self.assertEqual(n, [])

    def test_seam_bad_record(self):
        """紀錄檔欄位型別不對（改壞、寫到一半）：不可以出例外，當成沒有紀錄重新量"""
        P, cam, go, log, wipe, out = self.seam_unit('停10秒'); js = out + '.seam.json'; self.assertEqual(go(P, [cam]), [10.0]); m = C.load_json(js)
        for bad in BAD_REC:
            for others, want in (([cam], [10.0]), ([], [0.0])):
                with self.subTest(str(bad), n=len(others)): C.save_json(js, bad(m) if callable(bad) else dict(m, **bad)); self.assertEqual(go(P, others), want)
        with open(js, 'w') as f: f.write('{"sig": "2|')
        self.assertEqual(go(P, [cam]), [10.0])

    @unittest.skipIf(os.name == 'nt', 'Windows 上模擬不了「大小、時間沒變但讀不到」')
    def test_seam_moved_is_told(self):
        """影音對齊之後空檔才重新量出來、跟上次不同：只提示要重跑，偏移不動、也不排自動重算；重跑完提示拿掉。沒變、還沒對齊過＝不提示"""
        one = lambda rel, role, sp='', **kw: dict({'rel': rel, 'channel': None, 'role': role, 'speaker': sp}, **kw); x = (A + B) * .5; sr = 48000; d = os.path.join(self.d, 'mv').replace('\\', '/'); os.makedirs(d); self.addCleanup(shutil.rmtree, d, True); T = 10 * 3600 * sr
        wav(d + '/REC_0001.WAV', [x[:12 * sr]], T); wav(d + '/REC_0002.WAV', [x[22 * sr:]], T + 22 * sr); camera(d + '/cam.mp4', [[x * .8]]); camera(d + '/b_1.mp4', [[x[:12 * sr] * .9]], 12); camera(d + '/b_2.mp4', [[x[22 * sr:] * .9]], 18)
        its = [one('b_1.mp4', 'wide'), one('b_2.mp4', 'more', of='b_1.mp4', seq=1), one('cam.mp4', 'close', '甲'), one('REC_0001.WAV', 'main'), one('REC_0002.WAV', 'more', of='REC_0001.WAV', seq=1)]
        off = lambda: [(c['file'], round(c['offset_s'] or 0)) for c in self.pc()['cameras'] if c['file'] == 'b_2.mp4']; note = lambda: self.pc().get('seam_note') or {}; stale = lambda: (C.load_json(self.p + '/logic.json') or {}).get('stale_from') if os.path.exists(self.p + '/logic.json') else None
        sync = lambda: self.assertEqual(subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'av_sync.py'), '--project', self.p, '--write'], capture_output=True).returncode, 0); scan = lambda: run_np('--project', self.p, '--rescan')
        os.chmod(d + '/cam.mp4', 0); self.p = self.build(d, 'mv', its)[0]['project']; self.addCleanup(shutil.rmtree, self.p, True); self.assertTrue(note().get('say')); self.assertNotIn('redo', note()); scan(); self.assertTrue(note().get('say')); self.assertNotIn('redo', note()); sync(); self.assertEqual(off(), [('b_2.mp4', -12)])
        os.chmod(d + '/cam.mp4', 0o644); scan(); self.assertIn('REC_0001.WAV', note().get('redo') or ''); self.assertNotIn('say', note()); self.assertEqual((off(), stale()), ([('b_2.mp4', -12)], None)); scan(); self.assertTrue(note().get('redo'))
        s = self.spec(); s['podcast']['seam_note']['hidden'] = True; self.write(s); scan(); self.assertTrue(note().get('hidden')); sync(); self.assertEqual((off(), note()), ([('b_2.mp4', -22)], {})); scan(); self.assertEqual((off(), note()), ([('b_2.mp4', -22)], {}))
        os.rename(d + '/cam.mp4', d + '/../cam_away.mp4'); self.addCleanup(lambda: os.remove(d + '/../cam_away.mp4')); scan(); self.assertTrue(note().get('say')); self.assertNotIn('redo', note()); self.assertEqual(off(), [('b_2.mp4', -22)])

    def cam_chain(self, cuts, name='cc'):
        """相機自己的聲音（乙＝第 1 條音軌）分段錄、中間停過；另一台一直在錄。回素材資料夾"""
        d = os.path.join(self.d, name).replace('\\', '/'); os.makedirs(d); self.addCleanup(shutil.rmtree, d, True); one = lambda rel, role, sp='', **kw: dict({'rel': rel, 'channel': None, 'role': role, 'speaker': sp}, **kw); x = (A + B) * .5
        for n, (a, b) in enumerate(cuts, 1): camera(d + '/cam_%d.mp4' % n, [[(c * .5)[a * 48000:b * 48000] for c in (A + B * .6, B + A * .6)]], b - a)
        camera(d + '/other.mp4', [[x * .8]]); wav(d + '/later.wav', [A[:48000]]); its = [one('cam_1.mp4', 'wide'), one('cam_1.mp4', 'speaker', '乙', stream=0), one('other.mp4', 'close'), one('later.wav', 'unused')] + [one('cam_%d.mp4' % n, 'more', of='cam_1.mp4', seq=n - 1) for n in range(2, len(cuts) + 1)]
        self.p = self.build(d, name, its)[0]['project']; self.addCleanup(shutil.rmtree, self.p, True); run_np('--project', self.p, '--rescan'); return d

    def cam_heard(self):
        j = self.pc()['cam_joins'][0]
        with open(j['file'], 'rb') as f: return j['gaps'], j['starts'], hashlib.md5(f.read()).hexdigest()

    def cam_seam_all(self, cut, want):
        """相機自己的聲音接成一支：量空檔的那台讀不到或不見，每一種操作之後都照舊；沿用要講"""
        for gone in (False, True):
            for how in ('重新掃描', '改別的一列', '沒改', '新檔'):
                with self.subTest(cut, gone=gone, how=how):
                    self.doCleanups(); d = self.cam_chain(self.CUTS.get(cut) or cut); a = self.cam_heard(); [self.assertAlmostEqual(x, y, delta=.03) for x, y in zip(a[0], want)]; free = self.hide(d, ['other.mp4'], gone); same = lambda at: self.assertEqual(self.cam_heard(), a, at)
                    if not gone: shutil.rmtree(self.p + '/talk', True); shutil.rmtree(self.p + '/cache', True)
                    if how == '新檔': shutil.copyfile(d + '/later.wav', d + '/zz_new.wav')
                    if how == '重新掃描': told = [n for n in run_np('--project', self.p, '--rescan')[0]['notes'] if '沿用' in n]; self.assertEqual(len(told), len(want) if gone else 0, told)
                    else: self.window(self.PICK if how == '改別的一列' else '')
                    same('當下'); run_np('--project', self.p, '--rescan'); same('再掃一次'); free(); self.window(); same('恢復後不改就套用'); run_np('--project', self.p, '--rescan'); same('恢復後再掃')

    def test_cam_seam_1s(self): self.cam_seam_all('停1秒', [1.0])
    def test_cam_seam_10s(self): self.cam_seam_all('停10秒', [10.0])
    def test_cam_seam_two(self): self.cam_seam_all('兩個接縫', [1.0, 10.0])
    def test_cam_seam_overlap(self): self.cam_seam_all(((0, 21), (20, 40)), [-1.0])

    def test_cam_seam_rules(self):
        """相機聲音沿用也只限各段沒變：段換了內容、增減＝照舊重新量；剩下的別台量出來不一樣＝照上次的；沒有依據的 0，多了一台能證明的＝重新量"""
        d = self.cam_chain(self.CUTS['兩個接縫']); T = C.load_tools(); ff, fp = T.get('ffmpeg', 'ffmpeg'), T.get('ffprobe', 'ffprobe'); P = [('cam_%d.mp4' % n, d + '/cam_%d.mp4' % n) for n in (1, 2, 3)]; ref = d + '/other.mp4'; log = []; w = tempfile.mkdtemp(dir=self.d)
        def go(ps, others): log.clear(); return [round(g) for g in C._cam_build({}, w, 'cam_1.mp4', ps, 0, others, ff, fp, log.append)['gaps']]
        def fresh(): shutil.rmtree(w); os.makedirs(w); self.assertEqual(go(P, [ref]), [1, 10])
        kept = lambda: [x for x in log if '沿用' in x]
        fresh(); f = C._cam_out(w, 'cam_1.mp4', 0); m = os.stat(f).st_mtime_ns; self.assertEqual(go(P, []), [1, 10]); self.assertEqual(len(kept()), 2); self.assertEqual(os.stat(f).st_mtime_ns, m, '內容一樣不重做'); self.assertEqual(go(P, [ref]), [1, 10]); self.assertFalse(kept())
        for ps in (P[:2], [P[0], P[2]], P + [('cam_9.mp4', shutil.copyfile(P[1][1], d + '/cam_9.mp4'))]):
            with self.subTest([p[0] for p in ps]): fresh(); self.assertEqual(go(ps, []), [0] * (len(ps) - 1)); self.assertFalse(kept())
        with self.subTest('舊版的紀錄'): fresh(); j = C.load_json(f + '.json'); j.pop('by', None); C.save_json(f + '.json', j); self.assertEqual(go(P, []), [1, 10])
        with self.subTest('原本沒有依據'): shutil.rmtree(w); os.makedirs(w); self.assertEqual(go(P, []), [0, 0]); self.assertEqual(go(P, [ref]), [1, 10])
        with self.subTest('換了內容'): fresh(); os.utime(P[1][1], (1, 1)); self.assertEqual(go(P, []), [0, 0]); self.assertFalse(kept())

    def cam_unit(self):
        d = self.cam_chain(self.CUTS['停10秒']); [camera(d + '/cam_%d.mp4' % n, [[(c * .5)[a * 48000:b * 48000]] for c in (A + B * .6, B + A * .6)], b - a) for n, (a, b) in enumerate(self.CUTS['停10秒'], 1)]; T = C.load_tools(); P = [('cam_%d.mp4' % n, d + '/cam_%d.mp4' % n) for n in (1, 2)]; log = []; w = tempfile.mkdtemp(dir=self.d); self.addCleanup(shutil.rmtree, w, True)
        def go(others, st=0, streams=()): log.clear(); return [round(g) for g in C._cam_build({}, w, 'cam_1.mp4', P, st, others, T.get('ffmpeg', 'ffmpeg'), T.get('ffprobe', 'ffprobe'), log.append, **({'streams': streams} if streams else {}))['gaps']]
        def wipe(): shutil.rmtree(w); os.makedirs(w)
        return d, d + '/other.mp4', go, log, wipe, C._cam_out(w, 'cam_1.mp4', 0) + '.json'

    def test_cam_seam_other_device(self): d, ref, go, log, wipe, _ = self.cam_unit(); self.swaps(go, wipe, log, ref, self.odd(d, 14), [5], [10], False)

    @unittest.skipIf(os.name == 'nt', 'Windows 上模擬不了「大小、時間沒變但讀不到」')
    def test_cam_seam_records(self):
        """相機聲音：第一次讀不到不當定案、恢復後重新量；紀錄檔壞了不出例外；同一台的另一條音軌共用舊紀錄"""
        d, ref, go, log, wipe, js = self.cam_unit(); said = lambda: [x for x in log if '還不能確定' in x]; os.chmod(ref, 0); self.assertEqual(go([ref]), [0]); self.assertEqual(len(said()), 1, log); m = os.stat(js[:-5]).st_mtime_ns; self.assertEqual(go([ref]), [0]); self.assertEqual((os.stat(js[:-5]).st_mtime_ns, len(said())), (m, 1)); os.chmod(ref, 0o644); self.assertEqual(go([ref]), [10]); self.assertFalse(said())
        with self.subTest('另一條音軌'): self.assertEqual(go([], 1, [0, 1]), [10]); wipe(); self.assertEqual(go([ref]), [10])
        m = C.load_json(js)
        for bad in BAD_REC + [{'starts': ['0', 1]}, {'starts': None}, {'parts': 3}, {'clock_diff_s': ['x']}]:
            for others, want in (([ref], [10]), ([], [0])):
                with self.subTest(str(bad), n=len(others)): C.save_json(js, bad(m) if callable(bad) else dict(m, **bad)); self.assertEqual(go(others), want)

    def test_unreadable_main_wide(self):
        """主全景讀不到：動到備用全景那一列（角色沒改）、改掉又改回來、改別的一列、沒改、多了新檔、重新掃描，都不能換成備用；恢復後也照舊"""
        row = "const i=R.findIndex(r=>r.rel==='cam_lr.mp4');"; f = self.m + '/zz_new.wav'; self.addClassCleanup(lambda: os.path.exists(f) and os.remove(f))
        for n, (how, act) in enumerate({'動備用那列': row + "R[i].dirty=true;", '備用改掉又改回來': row + "mm.setRole(i,'close');mm.setRole(i,'wide');", '改別的一列': self.OTHER, '沒改': '', '新檔': '', '重新掃描': None}.items()):
            with self.subTest(how):
                self.doCleanups(); os.path.exists(f) and os.remove(f); self.start('mw%d' % n, video={'cam_lr': ('wide', '')}).cam('--set', {'cam_wide.mp4': 'wide', 'cam_lr.mp4': 'wide', 'cam_a.mp4': ['甲'], 'cam_b.mp4': ['乙']}); see = lambda: (self.pc()['wide'], [c['file'] for c in self.pc()['cameras'] if C.cam_role(c) == 'wide']); w = see(); self.assertEqual((w[0]['camera'], w[1]), ('cam_wide.mp4', ['cam_lr.mp4'])); free = self.lock('cam_wide.mp4')
                if how == '新檔': shutil.copyfile(self.m + '/Track1.wav', f)
                run_np('--project', self.p, '--rescan') if act is None else self.window(act); self.assertEqual(see(), w); free(); self.window(); self.assertEqual(see(), w); run_np('--project', self.p, '--rescan'); self.assertEqual(see(), w)

    def test_unreadable_all_wides(self):
        """主全景跟備用全景同時讀不到，改別的一列：主全景還是原本那支"""
        self.start('aw', video={'cam_lr': ('wide', '')}).cam('--set', {'cam_wide.mp4': 'wide', 'cam_lr.mp4': 'wide', 'cam_a.mp4': ['甲'], 'cam_b.mp4': ['乙']}); w = self.pc()['wide']; self.lock('cam_wide.mp4', 'cam_lr.mp4'); self.window(self.OTHER); self.assertEqual(self.pc()['wide'], w)

    def test_unreadable_new_wide_beats_backup(self):
        """主全景讀不到、還有一支備用：使用者這次把另一支改成全景＝那一支當主全景，不是備用那支"""
        for n, (bk, pick) in enumerate((('cam_b', 'cam_c.mp4'), ('cam_lr', 'cam_c.mp4'), ('cam_c', 'cam_lr.mp4'))):
            with self.subTest(bk):
                self.doCleanups(); self.start('nw%d' % n, video={bk: ('wide', ''), 'cam_c2': ('unused', '')}).cam('--set', {'cam_wide.mp4': 'wide', bk + '.mp4': 'wide', 'cam_a.mp4': ['甲']}); self.assertEqual(self.pc()['wide']['camera'], 'cam_wide.mp4'); self.lock('cam_wide.mp4')
                self.window("mm.setRole(R.findIndex(r=>r.rel==='%s'),'wide');" % pick); self.assertEqual(self.pc()['wide']['camera'], pick); self.assertEqual({c['file'] for c in self.pc()['cameras'] if C.cam_role(c) == 'wide'}, {'cam_wide.mp4', bk + '.mp4'})


if __name__ == '__main__': unittest.main(warnings='ignore')
