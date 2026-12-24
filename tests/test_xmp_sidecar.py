# -*- coding: utf-8 -*-
"""素材旁邊的分析紀錄 .xmp（0.5.87，core/xmp_sidecar.py）：寫→讀→指紋比對、過期、搬檔、唯讀退路（提示一次）、略過 .xmp、
臉部向量只在 App 本機、bin_tags／reel_data／face_detect 重開不重跑、select_pipeline（假 VLM 伺服器）新專案 0 次呼叫、寫入檔案內部。
執行：python -I tests/test_xmp_sidecar.py（要 ffmpeg；exiftool 沒有就略過照片那項）。"""
import http.server, json, os, shutil, stat, subprocess, sys, tempfile, threading, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.environ.get('EDITDESK_HOME'): os.environ['EDITDESK_APPDIR'] = os.environ.pop('EDITDESK_HOME')   # 有 EDITDESK_HOME＝測試模式，不在素材旁寫 .xmp（這裡正要量它）；App 資料夾照樣用指定的那個
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import pubtree
_APP = tempfile.mkdtemp(prefix='xmpapp_')
os.environ['EDITDESK_APPDIR'] = _APP                 # 臉部向量快取寫到暫存，不碰使用者的 App 資料夾
os.environ['EDITDESK_HABITS_DIR'] = _APP
import xmp_sidecar as X  # noqa: E402
import reel_data  # noqa: E402
import bin_tags  # noqa: E402
import face_detect  # noqa: E402

FF, FP = reel_data.tools()


def mp4(path, loc='', d=0.5, color='gray'):
    cmd = [FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=%s:s=64x64:d=%s' % (color, d), '-c:v', 'libx264', '-pix_fmt', 'yuv420p']
    if loc: cmd += ['-metadata', 'location=' + loc]
    subprocess.run(cmd + [path], check=True)


def proj(d, media_dir, extra=None):
    p = os.path.join(d, 'proj'); os.makedirs(os.path.join(p, 'reel'), exist_ok=True)
    spec = {'media': {'dir': media_dir}, 'mode': 'reel'}
    if extra: spec.update(extra)
    json.dump(spec, open(os.path.join(p, 'project.json'), 'w'))
    return p


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='xmp_'); self.src = os.path.join(self.d, 'src'); os.makedirs(self.src)
        X._FP_MEMO.clear(); [X.STATS.__setitem__(k, 0) for k in X.STATS]

    def tearDown(self):
        for r, ds, fs in os.walk(self.d):
            for x in ds: os.chmod(os.path.join(r, x), 0o755)
        os.chmod(self.d, 0o755)
        shutil.rmtree(self.d, ignore_errors=True)


class Sidecar(Base):
    def test_roundtrip_and_version(self):
        a = os.path.join(self.src, 'a.mp4'); mp4(a)
        p = proj(self.d, self.src)
        w = X.put(a, p, {'probe': ('v1', {'w': 64}), 'tags': ('t1', {'people': [{'id': 'p1', 'name': '小安'}], 'scene': [{'id': 'indoor', 'label': '室內'}], 'desc': '對話 <&> "引號"'})})
        self.assertEqual(w, a + '.xmp'); self.assertTrue(os.path.exists(a + '.xmp'))
        self.assertEqual(X.get(a, p, 'probe', 'v1'), {'w': 64})
        self.assertIsNone(X.get(a, p, 'probe', 'v2'))                 # 版本不同＝沒做過
        r = X.load(a, p)
        self.assertEqual(r['loc'], 'side'); self.assertEqual(r['subject'], ['小安', '室內']); self.assertEqual(r['description'], '對話 <&> "引號"')
        # 第二項不影響第一項；資料沒變不重寫
        X.put(a, p, {'gps': ('g1', {'ll': [25.0, 121.5]})})
        self.assertEqual(X.get(a, p, 'probe', 'v1'), {'w': 64})
        txt = open(a + '.xmp', encoding='utf-8').read()
        self.assertIn('exif:GPSLatitude="25,0.000000N"', txt); self.assertIn('exif:GPSLongitude="121,30.000000E"', txt)
        m0 = os.path.getmtime(a + '.xmp'); n0 = X.STATS['write']
        X.put(a, p, {'gps': ('g1', {'ll': [25.0, 121.5]})})
        self.assertEqual(X.STATS['write'], n0); self.assertEqual(os.path.getmtime(a + '.xmp'), m0)
        self.assertFalse([f for f in os.listdir(self.src) if f.startswith('.')])   # 暫存與鎖都收乾淨
        et = shutil.which('exiftool') or ('/opt/homebrew/bin/exiftool' if os.path.exists('/opt/homebrew/bin/exiftool') else '')
        if et:                                                         # Adobe 那套讀得懂（exiftool＝XMP 標準解析）
            j = json.loads(subprocess.run([et, '-j', '-XMP-dc:all', a + '.xmp'], capture_output=True).stdout)[0]
            self.assertEqual(j.get('Subject'), ['小安', '室內'])

    def test_concurrent_writers(self):
        """幾個分析程序同時寫同一支素材的不同項目（開專案時 reel_data／bin_tags／face_detect 會同時跑）：每一項都要留下來。"""
        a = os.path.join(self.src, 'a.mp4'); mp4(a); p = proj(self.d, self.src)
        code = ('import sys;sys.path.insert(0,%r);import xmp_sidecar as X;'
                '[X.put(%r,%r,{"s%%s_%%d"%%(sys.argv[1],k):("v",{"k":k,"pad":"x"*2000})}) for k in range(5)]') % (os.path.join(ROOT, 'core'), a, p)
        ps = [subprocess.Popen([sys.executable, '-I', '-c', code, str(i)]) for i in range(6)]
        for q in ps: self.assertEqual(q.wait(timeout=60), 0)
        secs = X.load(a, p)['sections']
        self.assertEqual(len(secs), 30, sorted(secs))
        self.assertFalse([f for f in os.listdir(self.src) if f.startswith('.')])

    def test_stale(self):
        a = os.path.join(self.src, 'a.mp4'); mp4(a); p = proj(self.d, self.src)
        X.put(a, p, {'probe': ('v1', {'w': 64})})
        with open(a, 'ab') as fh: fh.write(b'\0' * 100)                # 檔案內容變了（大小、檔尾）
        X._FP_MEMO.clear()
        self.assertIsNone(X.load(a, p)); self.assertIsNone(X.get(a, p, 'probe', 'v1'))
        X.put(a, p, {'probe': ('v1', {'w': 99})})                      # 過期的舊項目不帶過來
        self.assertEqual(X.get(a, p, 'probe', 'v1'), {'w': 99})

    def test_move_rename_mtime(self):
        a = os.path.join(self.src, 'a.mp4'); mp4(a); p = proj(self.d, self.src)
        X.put(a, p, {'faces': ('f1', {'n': 3, 'faces': []})})
        dst = os.path.join(self.d, 'moved'); os.makedirs(dst)
        b = os.path.join(dst, 'a.mp4')
        shutil.copyfile(a, b); shutil.copyfile(a + '.xmp', b + '.xmp')   # 搬到別的磁碟（修改時間變了）
        os.utime(b, (1e9, 1e9))
        self.assertEqual(X.get(b, None, 'faces', 'f1'), {'n': 3, 'faces': []})
        p2 = proj(os.path.join(self.d, 'p2'), dst)
        self.assertEqual(X.get(b, p2, 'faces', 'f1')['n'], 3)

    def test_readonly_fallback_and_notice(self):
        a = os.path.join(self.src, 'a.mp4'); mp4(a); p = proj(self.d, self.src)
        os.chmod(self.src, stat.S_IRUSR | stat.S_IXUSR)               # 唯讀資料夾（NAS 唯讀同樣情形）
        if os.access(self.src, os.W_OK): self.skipTest('以 root 執行，chmod 擋不住')
        w = X.put(a, p, {'probe': ('v1', {'w': 64})})
        fid = X.fp_cached(a, p)['id']
        self.assertEqual(w, reel_data.common.rpath(p, 'xmp', fid + '.xmp'))
        self.assertFalse(os.path.exists(a + '.xmp'))
        self.assertEqual(X.load(a, p)['loc'], 'cache'); self.assertEqual(X.get(a, p, 'probe', 'v1'), {'w': 64})
        n = X.notice(p); self.assertEqual(n, {'dirs': [os.path.abspath(self.src)]})
        self.assertIsNone(X.notice(p))                                 # 只提示一次
        X.put(a, p, {'gps': ('g1', {'ll': None})}); self.assertIsNone(X.notice(p))   # 同一個資料夾不再提示
        # 搬檔：素材（沒有旁邊 .xmp）換路徑，專案快取以指紋為檔名仍對得到
        os.chmod(self.src, 0o755)
        dst = os.path.join(self.d, 'moved'); os.makedirs(dst); b = os.path.join(dst, 'renamed.mp4'); shutil.copyfile(a, b)
        self.assertEqual(X.get(b, p, 'probe', 'v1'), {'w': 64})
        # 資料夾變可寫：下次寫回素材旁邊，專案快取那份收掉
        X.put(a, p, {'gps': ('g1', {'ll': [1.0, 2.0]})})
        self.assertTrue(os.path.exists(a + '.xmp')); self.assertFalse(os.path.exists(w))
        self.assertEqual(X.get(a, p, 'probe', 'v1'), {'w': 64})

    def test_skip_sidecar_in_scans(self):
        a = os.path.join(self.src, 'a.mp4'); mp4(a); p = proj(self.d, self.src)
        X.put(a, p, {'probe': ('v1', {'w': 64})})
        for n in ('b.MOV.xmp', 'c.xmp', '.a.mp4.xmp.kacha.lock', '.a.mp4.kacha.tmp'): open(os.path.join(self.src, n), 'w').write('x')
        self.assertEqual([r for r, _, _ in reel_data.scan(self.src)], ['a.mp4'])
        for n in ('a.mp4.xmp', 'A.MOV.XMP', '.x.kacha.tmp', 'a.mp4.xmp.lock'): self.assertTrue(X.is_sidecar(n), n)
        for n in ('a.mp4', 'xmp.mp4', 'a.jpg'): self.assertFalse(X.is_sidecar(n), n)
        # gen_windows：glob 寫成 * 也不會把 .xmp 當素材
        p2 = proj(os.path.join(self.d, 'gw'), self.src, {'media': {'dir': self.src, 'glob': '*'}, 'selection': {'window_s': 0.2, 'stride_s': 0.2}})
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'gen_windows.py'), '--project', p2], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        wins = json.load(open(os.path.join(p2, 'windows.json'), encoding='utf-8'))
        self.assertTrue(all(not str(w['source']).lower().endswith('.xmp') for w in wins), wins)


class Faces(Base):
    def test_vectors_local_only(self):
        a = os.path.join(self.src, 'a.mp4'); mp4(a); p = proj(self.d, self.src)
        m = {'id': 'm1', 'abs': a, 'rel': 'a.mp4', 'kind': 'video'}
        crop = os.path.join(p, 'reel', 'faces', 'crops', 'm1_0.jpg'); os.makedirs(os.path.dirname(crop))
        open(crop, 'wb').write(b'\xff\xd8fakejpeg')
        emb = [round(0.01 * i, 4) for i in range(128)]
        ent = {'key': 'k', 'n': 4, 'still': False, 'faces': [{'t': 0.5, 'box': [0.1, 0.1, 0.3, 0.4], 'score': 0.9, 'lm': [[0.2, 0.2]] * 5, 'pid': 'p1'}],
               'lcs': [{'emb': emb, 'n': 2, 'q': 0.5, 'members': [0], 'crop': 'reel/faces/crops/m1_0.jpg'}]}
        self.assertTrue(face_detect.xmp_save(p, m, ent, 'face_detect/2/yunet-sf', 'yunet-sf'))
        txt = open(a + '.xmp', encoding='utf-8').read()
        self.assertNotIn('"emb"', txt); self.assertNotIn('0.01,', txt); self.assertNotIn('pid', txt)   # .xmp 沒有特徵向量、沒有跨素材人物 id
        fp = X.fp_cached(a, p)
        self.assertTrue(os.path.exists(os.path.join(_APP, 'analysis_cache', 'faces', fp['id'] + '.json')))
        # 新專案（搬檔）：從 .xmp＋本機向量還原，不用重偵測
        p2 = proj(os.path.join(self.d, 'p2'), self.src)
        e2 = face_detect.xmp_restore(p2, dict(m, id='m9'), 'k2', 'face_detect/2/yunet-sf', 'yunet-sf', True)
        self.assertIsNotNone(e2); self.assertEqual(e2['lcs'][0]['emb'], emb); self.assertEqual(e2['faces'][0]['box'], [0.1, 0.1, 0.3, 0.4])
        self.assertTrue(os.path.exists(os.path.join(p2, e2['lcs'][0]['crop'])))
        # 換電腦（本機沒有向量）：要人物分析的引擎＝重做；只要臉框的引擎（Mac Vision）照樣沿用
        X.face_forget(fp)
        self.assertIsNone(face_detect.xmp_restore(p2, m, 'k2', 'face_detect/2/yunet-sf', 'yunet-sf', True))
        X.put(a, p, {'faces': ('face_detect/2/vision', {'n': 4, 'still': False, 'faces': ent['faces'][:1]})})
        self.assertIsNotNone(face_detect.xmp_restore(p2, m, 'k2', 'face_detect/2/vision', 'vision', False))
        self.assertIsNone(face_detect.xmp_restore(p2, m, 'k2', 'face_detect/2/opencv', 'opencv', False))   # 引擎不同＝重做


class ReopenProject(Base):
    """bin_tags（GPS＋標籤）與 reel_data（ffprobe）：開專案分析 → 新專案（搬檔、修改時間也變了）重開 → 0 次分析。"""
    def test_reopen_zero(self):
        mp4(os.path.join(self.src, 'a.mp4'), '+25.0330+121.5654/'); mp4(os.path.join(self.src, 'b.mov'), '', color='red')
        p = proj(self.d, self.src)
        reel_data.XSTAT.update(probed=0, probe_xmp=0)
        bin_tags.QUIET = True
        r = bin_tags.build(p)
        self.assertEqual(r['stats']['gps_read'], 2); self.assertEqual(reel_data.XSTAT['probed'], 2)
        for n in ('a.mp4', 'b.mov'):
            x = X.load(os.path.join(self.src, n), p)
            self.assertTrue({'probe', 'gps', 'tags'} <= set(x['sections']), x['sections'].keys())
        self.assertEqual(X.get(os.path.join(self.src, 'a.mp4'), p, 'gps', bin_tags.GPS_VER), {'ll': [25.033, 121.5654]})
        # 改地名 → .xmp 記地名
        gid = [g for g in r['groups']['place'] if not g.get('fixed')][0]['id']
        bin_tags.build(p, rename={'kind': 'place', 'id': gid, 'name': '台北 101'})
        t = X.get(os.path.join(self.src, 'a.mp4'), p, 'tags', bin_tags.TAGS_VER)
        self.assertEqual(t['place']['name'], '台北 101'); self.assertTrue(t['place']['named'])
        # 搬檔：整個素材資料夾（含 .xmp）複製到別處，修改時間變了；新專案
        dst = os.path.join(self.d, 'moved_src'); shutil.copytree(self.src, dst, copy_function=shutil.copyfile)
        for f in os.listdir(dst): os.utime(os.path.join(dst, f), (1e9, 1e9))
        p2 = proj(os.path.join(self.d, 'p2'), dst)
        X._FP_MEMO.clear(); reel_data.XSTAT.update(probed=0, probe_xmp=0)
        r2 = bin_tags.build(p2)
        self.assertEqual(r2['stats']['gps_read'], 0); self.assertEqual(r2['stats']['gps_xmp'], 2)
        self.assertEqual(reel_data.XSTAT['probed'], 0); self.assertEqual(reel_data.XSTAT['probe_xmp'], 2)
        self.assertIn('台北 101', [g['label'] for g in r2['groups']['place']])   # 地名跟著 .xmp 走
        self.assertEqual(r2['stats']['xmp_write'], 0)                  # 沒有新分析＝不重寫


class FakeVLM(http.server.BaseHTTPRequestHandler):
    calls = 0

    def do_POST(self):
        FakeVLM.calls += 1
        n = int(self.headers.get('Content-Length') or 0); body = json.loads(self.rfile.read(n))
        prompt = body['messages'][0]['content'][1]['text']
        if 'bbox_2d' in prompt: c = {'label': 'subject', 'bbox_2d': [100, 100, 500, 900]}
        elif '人數' in prompt: c = {'people': 1, 'faces': 1, 'face_size': 'large', 'facing_camera': True, 'selfie': False, 'smile': True, 'landmark': 'none', 'text': '', 'note': '一個人'}
        elif '客觀描述' in prompt: c = {'subject': 'rider', 'size': 'large', 'sharp': True, 'obstructed': False, 'note': '騎士'}
        else: c = {'score': 4, 'subject': '騎士', 'issue': 'none', 'reason': '清楚'}
        out = json.dumps({'choices': [{'message': {'content': json.dumps(c, ensure_ascii=False)}}]}).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(out))); self.end_headers(); self.wfile.write(out)

    def log_message(self, *a): pass


@pubtree.skip_if_missing('core/select_pipeline.py')      # 保密模組，公開樹沒有
class VlmPipeline(Base):
    """select_pipeline（AI 畫面分析）：第一個專案問 VLM；第二個專案（同素材）0 次呼叫；多一個新窗口＝只補那一個。"""
    def test_vlm_reuse(self):
        srv = http.server.HTTPServer(('127.0.0.1', 0), FakeVLM); threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            zone = os.path.join(self.d, 'zone'); shutil.copytree(os.path.join(ROOT, 'core'), os.path.join(zone, 'core'), ignore=shutil.ignore_patterns('__pycache__', 'card_assets'))
            t = json.load(open(os.path.join(ROOT, 'tools.json'), encoding='utf-8'))
            for prof in t.get('profiles', {}).values(): prof['vlm'] = {'url': 'http://127.0.0.1:%d/v1/chat/completions' % srv.server_port, 'model': 'fake-vl', 'start_cmd': ''}
            json.dump(t, open(os.path.join(zone, 'tools.json'), 'w', encoding='utf-8'))
            mp4(os.path.join(self.src, 'a.mp4'), d=3)
            sel = {'pass1_keep': {'v2_min': 3, 'v1_min': 3}, 'topic': '測試', 'taxonomy': {'landmarks': [], 'primary': ['rider'], 'primary_label': '騎士'}}
            extra = {'output': {'width': 1080, 'height': 1920}, 'selection': sel}
            wins = [{'id': 1, 'source': 'a.mp4', 't_s': 0.0, 'dur_s': 1.0}, {'id': 2, 'source': 'a.mp4', 't_s': 1.0, 'dur_s': 1.0}]
            def run(p):
                FakeVLM.calls = 0
                r = subprocess.run([sys.executable, '-I', os.path.join(zone, 'core', 'select_pipeline.py'), '--project', p], capture_output=True, text=True, encoding='utf-8', errors='replace',
                                   env=dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8'), timeout=120)
                self.assertEqual(r.returncode, 0, r.stderr[-800:]); return FakeVLM.calls, r.stdout
            p1 = proj(os.path.join(self.d, 'p1'), self.src, extra); json.dump(wins, open(os.path.join(p1, 'windows.json'), 'w'))
            n1, _ = run(p1); self.assertEqual(n1, 2 * (2 + 3 + 1))     # 每窗口：p1 兩問＋p2 三張＋框一問
            p2 = proj(os.path.join(self.d, 'p2'), self.src, extra); json.dump([dict(w, id=w['id'] + 10) for w in wins], open(os.path.join(p2, 'windows.json'), 'w'))
            n2, out = run(p2); self.assertEqual(n2, 0, out); self.assertIn('XMP_REUSE vlm 2/2', out)
            st = json.load(open(os.path.join(p2, 'pipeline_out', 'state.json'), encoding='utf-8'))
            self.assertTrue(st['11']['p1']['keep']); self.assertEqual(st['11']['p2v']['subject_h'], 0.8)
            p3 = proj(os.path.join(self.d, 'p3'), self.src, extra); json.dump(wins + [{'id': 3, 'source': 'a.mp4', 't_s': 2.0, 'dur_s': 0.9}], open(os.path.join(p3, 'windows.json'), 'w'))
            n3, _ = run(p3); self.assertEqual(n3, 2 + 3 + 1)           # 只補新的那一個窗口
            self.assertEqual(len(X.get(os.path.join(self.src, 'a.mp4'), p3, 'vlm', _sig(zone, p3))['windows']), 3)
        finally:
            srv.shutdown()


def _sig(zone, p):
    """跟 select_pipeline 同一個版本字串（在測試用的 zone 算）。"""
    code = ('import sys,os;sys.path.insert(0,%r);import common,vlmlib;s=common.load_spec(%r);vlmlib.configure(s,common.load_tools());'
            'print(vlmlib.signature(common.thumb_vf(s)))') % (os.path.join(zone, 'core'), p)
    return subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True).stdout.strip()


class Embed(Base):
    """專案設定「寫入檔案內部」：影片＝頂層 XMP uuid 盒（附加／原地換），照片＝exiftool；驗證後取代、保留修改時間、.xmp 指紋跟著更新。"""
    def test_video_append_and_replace(self):
        if sys.platform != 'darwin': self.skipTest('影片寫入檔案內部要 APFS clone（Mac）')
        a = os.path.join(self.src, 'a.mp4'); mp4(a, d=1); p = proj(self.d, self.src)
        X.put(a, p, {'tags': ('t1', {'people': [{'id': 'p1', 'name': '小安'}], 'scene': [], 'desc': '一句描述'}), 'probe': ('v1', {'w': 64})})
        m0 = os.stat(a).st_mtime_ns; s0 = os.path.getsize(a)
        r = X.embed(a, p, ffprobe=FP)
        self.assertTrue(r['ok'], r); self.assertEqual(r['mode'], 'append')
        self.assertGreater(os.path.getsize(a), s0); self.assertEqual(os.stat(a).st_mtime_ns, m0)
        self.assertEqual(X.get(a, p, 'probe', 'v1'), {'w': 64})        # 檔案變了：.xmp 指紋已更新，分析結果沿用
        self.assertTrue(X.get(a, p, 'embed', '1')['ok'])
        raw = open(a, 'rb').read(); self.assertIn('小安'.encode(), raw); self.assertNotIn(b'kacha:sections', raw)   # 只有簡短標籤
        self.assertTrue(X._verify_video(a, FP))
        self.assertTrue(X.embed(a, p, ffprobe=FP).get('skip'))         # 標籤沒變：不再寫
        X.put(a, p, {'tags': ('t1', {'people': [{'id': 'p1', 'name': '小安'}, {'id': 'p2', 'name': 'Alex'}], 'scene': [], 'desc': '換了'})})
        s1 = os.path.getsize(a)
        r = X.embed(a, p, ffprobe=FP); self.assertTrue(r['ok'], r); self.assertEqual(r['mode'], 'replace')
        self.assertIn(b'Alex', open(a, 'rb').read()); self.assertEqual(open(a, 'rb').read().count(X.XMP_UUID), 1)
        self.assertNotEqual(os.path.getsize(a), 0); self.assertTrue(X._verify_video(a, FP)); del s1

    def test_video_refuse_size0(self):
        a = os.path.join(self.src, 'z.mp4'); mp4(a, d=1); p = proj(self.d, self.src)
        b = open(a, 'rb').read() + b'\x00\x00\x00\x00mdat' + b'x' * 16      # 最後一個盒子長度 0（寫到檔尾）：不能附加
        open(a, 'wb').write(b); X._FP_MEMO.clear()
        X.put(a, p, {'tags': ('t1', {'people': [{'id': 'p1', 'name': 'A'}], 'scene': [], 'desc': ''})})
        r = X.embed(a, p, ffprobe=FP); self.assertFalse(r['ok']); self.assertTrue(r['skip'])
        self.assertEqual(open(a, 'rb').read(), b)                       # 原檔一個位元都沒動
        self.assertFalse(X.get(a, p, 'embed', '1')['ok'])

    def test_photo_exiftool(self):
        if not X._exiftool(): self.skipTest('沒有 exiftool')
        j = os.path.join(self.src, 'e.jpg')
        subprocess.run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=32x32', '-frames:v', '1', j], check=True)
        p = proj(self.d, self.src)
        X.put(j, p, {'tags': ('t1', {'people': [{'id': 'p1', 'name': '小安'}], 'place': {'name': '台北'}, 'scene': [{'id': 'x', 'label': '室內'}], 'desc': '一張照片'})})
        r = X.embed(j, p); self.assertTrue(r['ok'], r)
        got = json.loads(subprocess.run([X._exiftool(), '-j', '-XMP-dc:Subject', '-XMP-dc:Description', j], capture_output=True).stdout)[0]
        self.assertEqual(got['Subject'], ['小安', '台北', '室內']); self.assertEqual(got['Description'], '一張照片')
        self.assertTrue(X.get(j, p, 'embed', '1')['ok'])


if __name__ == '__main__':
    try: unittest.main(verbosity=2)
    finally: shutil.rmtree(_APP, ignore_errors=True)
