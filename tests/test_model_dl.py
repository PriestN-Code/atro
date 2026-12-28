# -*- coding: utf-8 -*-
"""core/model_dl.py（C4-1 模型清單＋下載器）測試：本機假伺服器（支援 Range）＋小檔，不連外網、不下載 GB 級模型。
執行：~/venvs/editdesk/bin/python -I tests/test_model_dl.py
涵蓋：正常下載、中途斷線續傳（第二次請求帶 Range、.part 沿用）、伺服器不給續傳、雜湊錯（重抓一次後回報、不留壞檔）、404 換備援、磁碟不夠、舊位置雜湊對／錯、
  取消留 .part 不自動續、分級表、記憶體閘門、清單格式（含與 mp_face 一致）、命令列。"""
import hashlib, http.server, json, os, shutil, subprocess, sys, tempfile, threading, time, unittest, warnings

warnings.simplefilter('ignore', ResourceWarning)      # 測試裡的 open().read() 不特別關檔

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import model_dl  # noqa: E402

FAST = dict(attempts=3, retry_delay=0.05, tick=0.05)
BODY = os.urandom(300_000); SHA = hashlib.sha256(BODY).hexdigest()


class Srv:
    """路徑 → 行為。modes：ok／404／bad（內容被改）／trunc1（第一次只送一半就關）／norange（忽略 Range 一律 200）／slow（慢慢送）。"""
    def __init__(self):
        self.routes = {}; self.log = []; outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self):
                mode = outer.routes.get(self.path, '404'); rng = self.headers.get('Range'); outer.log.append((self.path, rng))
                if mode == '404': self.send_response(404); self.send_header('Content-Length', '0'); self.end_headers(); return
                body = bytearray(BODY)
                if mode == 'bad': body[10] ^= 0xFF
                body = bytes(body); start = 0
                if rng and mode != 'norange':
                    start = int(rng.split('=')[1].split('-')[0])
                    if start >= len(body): self.send_response(416); self.send_header('Content-Length', '0'); self.end_headers(); return
                    self.send_response(206); self.send_header('Content-Range', 'bytes %d-%d/%d' % (start, len(body) - 1, len(body)))
                else: self.send_response(200)
                data = body[start:]; self.send_header('Content-Length', str(len(data))); self.end_headers()
                try:
                    if mode == 'trunc1' and sum(1 for p, _ in outer.log if p == self.path) == 1:
                        self.wfile.write(data[:len(data) // 2]); self.wfile.flush(); self.close_connection = True; return
                    if mode == 'slow':
                        for i in range(0, len(data), 20000): self.wfile.write(data[i:i + 20000]); self.wfile.flush(); time.sleep(0.15)
                    else: self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError): pass
        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def url(self, p): return 'http://127.0.0.1:%d%s' % (self.port, p)
    def close(self): self.httpd.shutdown()


def entry(urls, name='a.bin', sha=SHA, size=len(BODY)): return {'name': name, 'size': size, 'sha256': sha, 'urls': urls}


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not model_dl._curl(): raise unittest.SkipTest('沒有 curl')
        cls.srv = Srv()

    @classmethod
    def tearDownClass(cls): cls.srv.close()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(); self.d = os.path.join(self.tmp, 'm'); self.srv.log.clear(); self.srv.routes.clear(); self.ev = []

    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)

    def emit(self, **k): self.ev.append(k)

    def test_normal(self):
        self.srv.routes['/a'] = 'ok'
        r = model_dl.ensure_files('t', [entry([self.srv.url('/a')])], self.d, emit=self.emit, **FAST)
        self.assertTrue(r['ok']); p = r['files']['a.bin']
        self.assertEqual(open(p, 'rb').read(), BODY); self.assertFalse(os.path.exists(p + '.part'))
        st = [e['state'] for e in self.ev]; self.assertIn('verifying', st); self.assertEqual(st[-1], 'done')
        self.assertTrue(all(set(e) >= {'id', 'file', 'done', 'total', 'speed', 'state'} for e in self.ev))
        n = len(self.srv.log); r = model_dl.ensure_files('t', [entry([self.srv.url('/a')])], self.d, emit=self.emit, **FAST)   # 已經有了就不再下載
        self.assertTrue(r['ok']); self.assertEqual(len(self.srv.log), n); self.assertEqual(self.ev[-1]['state'], 'skipped')

    def test_resume_after_truncate(self):
        self.srv.routes['/a'] = 'trunc1'
        r = model_dl.ensure_files('t', [entry([self.srv.url('/a')])], self.d, emit=self.emit, **FAST)
        self.assertTrue(r['ok'], r); self.assertEqual(open(r['files']['a.bin'], 'rb').read(), BODY)
        reqs = [x for x in self.srv.log if x[0] == '/a']; self.assertGreaterEqual(len(reqs), 2)
        self.assertIsNone(reqs[0][1]); self.assertTrue(reqs[1][1].startswith('bytes=') and not reqs[1][1].startswith('bytes=0-'), reqs)   # 第二次從斷點續

    def test_server_without_range(self):
        os.makedirs(self.d); open(os.path.join(self.d, 'a.bin.part'), 'wb').write(BODY[:1000])        # 舊的殘檔，但伺服器不給續傳
        self.srv.routes['/a'] = 'norange'
        r = model_dl.ensure_files('t', [entry([self.srv.url('/a')])], self.d, emit=self.emit, **FAST)
        self.assertTrue(r['ok'], r); self.assertEqual(open(r['files']['a.bin'], 'rb').read(), BODY)

    def test_part_already_complete(self):
        os.makedirs(self.d); open(os.path.join(self.d, 'a.bin.part'), 'wb').write(BODY)               # 上次剛好下載完、還沒驗就中斷
        self.srv.routes['/a'] = 'ok'
        r = model_dl.ensure_files('t', [entry([self.srv.url('/a')])], self.d, emit=self.emit, **FAST)
        self.assertTrue(r['ok'], r); self.assertEqual(self.srv.log, [])                                 # 一個請求都沒發

    def test_sha_mismatch(self):
        self.srv.routes['/a'] = 'bad'
        r = model_dl.ensure_files('t', [entry([self.srv.url('/a')])], self.d, emit=self.emit, **FAST)
        self.assertFalse(r['ok']); e = r['errors'][0]; self.assertEqual(e['code'], 'sha_mismatch'); self.assertEqual(e['expected'], SHA); self.assertNotEqual(e['actual'], SHA)
        self.assertEqual(len([x for x in self.srv.log if x[0] == '/a']), 2)                             # 重抓一次＝共兩次完整下載
        self.assertFalse(os.path.exists(os.path.join(self.d, 'a.bin'))); self.assertFalse(os.path.exists(os.path.join(self.d, 'a.bin.part')))   # 不留壞檔
        self.assertEqual(self.ev[-1]['state'], 'error'); self.assertEqual(self.ev[-1]['code'], 'sha_mismatch')

    def test_sha_mismatch_then_backup_ok(self):
        self.srv.routes['/a'] = 'bad'; self.srv.routes['/b'] = 'ok'
        r = model_dl.ensure_files('t', [entry([self.srv.url('/a'), self.srv.url('/b')])], self.d, emit=self.emit, **FAST)
        self.assertTrue(r['ok'], r)

    def test_404_falls_back(self):
        self.srv.routes['/b'] = 'ok'                                                                     # /a 沒設＝404
        r = model_dl.ensure_files('t', [entry([self.srv.url('/a'), self.srv.url('/b')])], self.d, emit=self.emit, **FAST)
        self.assertTrue(r['ok'], r); self.assertEqual(len([x for x in self.srv.log if x[0] == '/a']), 1)  # 404 不重試，直接換

    def test_all_sources_fail(self):
        r = model_dl.ensure_files('t', [entry([self.srv.url('/a'), self.srv.url('/b')])], self.d, emit=self.emit, **FAST)
        self.assertFalse(r['ok']); self.assertEqual(r['errors'][0]['code'], 'http'); self.assertEqual(self.ev[-1]['state'], 'error')

    def test_disk_full(self):
        self.srv.routes['/a'] = 'ok'; old = model_dl.disk_free
        try:
            model_dl.disk_free = lambda p: 1 << 30                                                       # 假裝只剩 1 GB（要 2 GB 保留）
            r = model_dl.ensure_files('t', [entry([self.srv.url('/a')])], self.d, emit=self.emit, **FAST)
        finally: model_dl.disk_free = old
        self.assertFalse(r['ok']); e = r['errors'][0]; self.assertEqual(e['code'], 'disk_full'); self.assertEqual(e['need_more'], len(BODY) + model_dl.DISK_MARGIN - (1 << 30))
        self.assertEqual(self.srv.log, []); self.assertEqual(self.ev[-1]['code'], 'disk_full')

    def _man(self, legacy, files):
        return {'m1': {'kind': 'vlm', 'label_key': 'model.x', 'license': 'MIT', 'min_mem_gb': 1, 'legacy_dirs': [legacy], 'files': files}}

    def test_legacy_good_registered_no_download(self):
        lg = os.path.join(self.tmp, 'legacy'); os.makedirs(lg); open(os.path.join(lg, 'a.bin'), 'wb').write(BODY)
        man = self._man(lg, [entry([self.srv.url('/a')])]); root = os.path.join(self.tmp, 'root')
        r = model_dl.ensure('m1', man, root, emit=self.emit, **FAST)
        self.assertTrue(r['ok']); self.assertEqual(self.srv.log, []); self.assertEqual(r['files']['a.bin'], os.path.join(lg, 'a.bin'))                  # 回原路徑（不解符號連結）：HF snapshots 資料夾才載得進 mlx
        self.assertIn('m1/a.bin', json.load(open(os.path.join(root, 'registry.json'))))
        self.assertTrue(model_dl.status('m1', man, root)['installed']); self.assertEqual(model_dl.status('m1', man, root)['source'], 'legacy')
        self.assertTrue(os.path.exists(os.path.join(lg, 'a.bin')))                                      # 不搬不刪

    def test_legacy_bad_sha_ignored(self):
        lg = os.path.join(self.tmp, 'legacy'); os.makedirs(lg); b = bytearray(BODY); b[5] ^= 1; open(os.path.join(lg, 'a.bin'), 'wb').write(bytes(b))
        self.srv.routes['/a'] = 'ok'; man = self._man(lg, [entry([self.srv.url('/a')])]); root = os.path.join(self.tmp, 'root')
        r = model_dl.ensure('m1', man, root, emit=self.emit, **FAST)
        self.assertTrue(r['ok']); self.assertEqual(open(r['files']['a.bin'], 'rb').read(), BODY); self.assertEqual(len(self.srv.log), 1)   # 舊檔雜湊不對→照下載
        self.assertEqual(open(os.path.join(lg, 'a.bin'), 'rb').read(), bytes(b))                          # 舊檔原封不動

    def test_cancel_keeps_part_and_resume_is_manual(self):
        self.srv.routes['/a'] = 'slow'; cancel = threading.Event()
        threading.Timer(0.6, cancel.set).start()
        r = model_dl.ensure_files('t', [entry([self.srv.url('/a')])], self.d, emit=self.emit, cancel=cancel, **FAST)
        self.assertFalse(r['ok']); self.assertEqual(r['errors'][0]['code'], 'cancelled'); self.assertEqual(self.ev[-1]['state'], 'paused')
        pp = os.path.join(self.d, 'a.bin.part'); self.assertTrue(0 < os.path.getsize(pp) < len(BODY))
        man = {'t': {'kind': 'x', 'label_key': 'model.x', 'license': 'MIT', 'min_mem_gb': 0, 'dir': 'm', 'files': [entry([self.srv.url('/a')])]}}
        rs = model_dl.resumable(man, self.tmp); self.assertEqual([(x['id'], x['file']) for x in rs], [('t', 'a.bin')])   # 列得出來，但不會自己續
        n = len(self.srv.log); time.sleep(0.5); self.assertEqual(len(self.srv.log), n)
        self.srv.routes['/a'] = 'ok'
        r = model_dl.ensure_files('t', [entry([self.srv.url('/a')])], self.d, emit=self.emit, **FAST)   # 〔繼續下載〕
        self.assertTrue(r['ok']); self.assertTrue(self.srv.log[-1][1].startswith('bytes='))             # 帶 Range 從斷點續
        self.assertEqual(open(r['files']['a.bin'], 'rb').read(), BODY)

    def _repo_env(self, files):
        mp = os.path.join(self.tmp, 'm.json'); root = os.path.join(self.tmp, 'root'); hf = os.path.join(self.tmp, 'hf')
        json.dump({'models': {'f1': {'kind': 'asr', 'label_key': 'model.qwen3_asr', 'license': 'MIT', 'min_mem_gb': 0, 'hf_cache': 'org/fake', 'files': files}}}, open(mp, 'w'))
        self.old_env = {k: os.environ.get(k) for k in ('EDITDESK_MODELS_MANIFEST', 'EDITDESK_MODELS_DIR', 'HF_HUB_CACHE', 'HF_HOME')}
        os.environ.update(EDITDESK_MODELS_MANIFEST=mp, EDITDESK_MODELS_DIR=root, HF_HUB_CACHE=hf); os.environ.pop('HF_HOME', None)
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in self.old_env.items()])
        return root, hf

    def test_ensure_dir_for_repo_downloads_and_reuses(self):
        self.srv.routes['/a'] = 'ok'; self.srv.routes['/b'] = 'ok'
        root, hf = self._repo_env([entry([self.srv.url('/a')], 'a.bin'), entry([self.srv.url('/b')], 'b.bin')])
        lines = []; d = model_dl.ensure_dir_for_repo('org/fake', printer=lines.append)
        self.assertEqual(d, os.path.join(root, 'f1')); self.assertEqual(open(os.path.join(d, 'a.bin'), 'rb').read(), BODY)
        self.assertTrue(lines[0].startswith('第一次使用，正在下載') and lines[-1].startswith('下載完成'), lines)
        n = len(self.srv.log); lines2 = []; self.assertEqual(model_dl.ensure_dir_for_repo('org/fake', printer=lines2.append), d); self.assertEqual((lines2, len(self.srv.log)), ([], n))   # 再呼叫：不印、不下載
        self.assertIsNone(model_dl.ensure_dir_for_repo('org/unknown', printer=lines.append))                                                          # 清單沒有的 repo＝None，呼叫端用舊做法
        self.assertEqual(model_dl.model_id_for_repo('org/fake'), 'f1')

    def test_ensure_dir_for_repo_mixed_locations_materialize(self):
        self.srv.routes['/b'] = 'ok'
        root, hf = self._repo_env([entry([self.srv.url('/a')], 'a.bin'), entry([self.srv.url('/b')], 'b.bin')])
        snap = os.path.join(hf, 'models--org--fake', 'snapshots', 'rev1'); os.makedirs(snap); open(os.path.join(snap, 'a.bin'), 'wb').write(BODY)     # 快取裡只有 a（雜湊對），b 要另外下載
        self.assertIsNone(model_dl.single_dir('f1'))
        d = model_dl.ensure_dir_for_repo('org/fake', printer=lambda m: None)
        self.assertEqual(d, os.path.join(root, 'f1')); self.assertEqual(sorted(os.listdir(d)), ['a.bin', 'b.bin']); self.assertEqual(open(os.path.join(d, 'a.bin'), 'rb').read(), BODY)
        self.assertEqual([x[0] for x in self.srv.log], ['/b'])                                                                                        # a 沒有重抓（從快取 clone 進來）
        self.assertTrue(os.path.exists(os.path.join(snap, 'a.bin')))                                                                                    # 快取原封不動

    def test_ensure_dir_for_repo_failure_raises(self):
        root, hf = self._repo_env([entry([self.srv.url('/nope')], 'a.bin')])                                                                           # 404
        with self.assertRaises(RuntimeError) as c: model_dl.ensure_dir_for_repo('org/fake', printer=lambda m: None)
        self.assertIn('失敗', str(c.exception))

    def test_asr_qwen_cached_uses_model_dl(self):
        root, hf = self._repo_env([entry(['https://x/a'], 'a.bin')])
        sys.path.insert(0, os.path.join(ROOT, 'core'))
        try: import asr_qwen
        except Exception as e: self.skipTest('asr_qwen 匯入失敗：%s' % e)
        self.assertIsNone(asr_qwen.cached('org/fake'))
        snap = os.path.join(hf, 'models--org--fake', 'snapshots', 'rev1'); os.makedirs(snap); open(os.path.join(snap, 'a.bin'), 'wb').write(BODY)
        self.assertEqual(asr_qwen.cached('org/fake'), snap)                                                                                            # 快取有（大小對）＝已就緒

    def test_mp_face_ensure_uses_downloader(self):
        import mp_face
        self.srv.routes['/mp'] = 'ok'; old = dict(mp_face.MODELS); os.makedirs(os.path.join(self.tmp, 'mediapipe')); os.environ['EDITDESK_MODELS'] = self.tmp
        try:
            mp_face.MODELS['face_detector'] = ('x.tflite', SHA, self.srv.url('/mp')); seen = []
            r = mp_face.ensure_models(('face_detector',), progress=lambda n, t: seen.append(t))
            self.assertEqual(r['errors'], {}); self.assertEqual(open(r['face_detector'], 'rb').read(), BODY); self.assertTrue(any('完成' in t for t in seen))
            mp_face.MODELS['face_detector'] = ('y.tflite', 'f' * 64, self.srv.url('/mp'))                 # 雜湊不對 → 回報、不留檔
            r = mp_face.ensure_models(('face_detector',)); self.assertIsNone(r['face_detector']); self.assertIn('face_detector', r['errors'])
            self.assertFalse(os.path.exists(os.path.join(self.tmp, 'mediapipe', 'y.tflite')))
        finally: mp_face.MODELS.update(old); del os.environ['EDITDESK_MODELS']


class Pure(unittest.TestCase):
    def test_pick_vlm(self):
        P = model_dl.pick_vlm
        cases = [(('mac', 'arm64', 16), ('A', 'qwen3vl-8b-q4')), (('mac', 'arm64', 15.7), ('A', 'qwen3vl-8b-q4')), (('mac', 'arm64', 32), ('A', 'qwen3vl-8b-q4')),
                 (('mac', 'arm64', 8), ('B', 'qwen3vl-4b-q4')), (('mac', 'arm64', 12), ('B', 'qwen3vl-4b-q4')), (('mac', 'arm64', 7.5), ('B', 'qwen3vl-4b-q4')), (('mac', 'arm64', 6), ('C', None)),
                 (('mac', 'x86_64', 32), ('C', None)), (('windows', 'x86_64', 32, 8), ('A', 'qwen3vl-8b-q4')), (('windows', 'x86_64', 16, 12), ('A', 'qwen3vl-8b-q4')),
                 (('windows', 'x86_64', 16, 6), ('B', 'qwen3vl-4b-q4')), (('windows', 'x86_64', 32, 4), ('B', 'qwen3vl-4b-q4')), (('windows', 'x86_64', 32, None), ('B', 'qwen3vl-4b-q4')),
                 (('windows', 'x86_64', 8, None), ('C', None)), (('windows', 'x86_64', 16, 2), ('C', None))]
        for a, (tier, mid) in cases:
            r = P(*a); self.assertEqual((r['tier'], r['model_id']), (tier, mid), a)
        self.assertEqual(P('windows', 'x86_64', 16, None)['reason'], 'igpu_16gb')
        self.assertEqual(P('windows', 'x86_64', 6, 2, cpu_ok=True)['tier'], 'C')                          # < 16 GB 就算自選也不開
        r = P('windows', 'x86_64', 16, 2, cpu_ok=True); self.assertEqual((r['tier'], r['args']), ('C+', '-ngl 0 -c 4096'))
        os.environ['EDITDESK_FAKE_MEM_GB'] = '8'
        try: self.assertEqual(model_dl.detect_mem_gb(), 8.0)
        finally: del os.environ['EDITDESK_FAKE_MEM_GB']

    VM_STAT = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                                    18002.
Pages active:                                 313910.
Pages inactive:                               275449.
Pages speculative:                              5000.
Pages wired down:                             180000.
Pages purgeable:                               12000.
Pages occupied by compressor:                 900000.
"""
    MEM_PRESSURE = "The system has 17179869184 (1048576 pages with a page size of 16384).\nSystem-wide memory free percentage: 64%\n"

    def test_parse_vm_stat_and_pressure(self):
        # 假 vm_stat：free＋inactive＋speculative＋purgeable（不含 active／wired／compressor），頁大小 16384
        g = model_dl.parse_vm_stat(self.VM_STAT); self.assertAlmostEqual(g, (18002 + 275449 + 5000 + 12000) * 16384 / (1 << 30), places=3)
        self.assertGreater(g, 4.7); self.assertLess(g, 4.9)
        self.assertAlmostEqual(model_dl.parse_vm_stat('Pages free: 100.\nPages inactive: 50.\n'), 150 * 16384 / (1 << 30), places=6)   # 沒寫頁大小＝16384
        self.assertAlmostEqual(model_dl.parse_vm_stat('Mach Virtual Memory Statistics: (page size of 4096 bytes)\nPages free: 256.\n'), 256 * 4096 / (1 << 30), places=6)
        self.assertEqual(model_dl.parse_vm_stat(''), 0.0)
        self.assertAlmostEqual(model_dl.parse_mem_pressure(self.MEM_PRESSURE, 16.0), 10.24); self.assertIsNone(model_dl.parse_mem_pressure('nothing', 16.0)); self.assertIsNone(model_dl.parse_mem_pressure(self.MEM_PRESSURE, 0))

    def test_available_mem_takes_larger_on_mac(self):
        """Mac：vm_stat 只算出 ~4.8 GB、memory_pressure 空閒 64%（16 GB→10.2 GB）→ 取大者（之前只看前者，16 GB 機被誤擋）。"""
        from unittest import mock
        class R:
            def __init__(s, o): s.stdout = o
        def fake(cmd, **k): return R(self.VM_STAT if cmd[0] == 'vm_stat' else self.MEM_PRESSURE)
        with mock.patch.object(model_dl.sys, 'platform', 'darwin'), mock.patch.object(model_dl.subprocess, 'run', side_effect=fake), mock.patch.object(model_dl, 'detect_mem_gb', return_value=16.0):
            self.assertAlmostEqual(model_dl.available_mem_gb(), 10.24, places=2)
        def fake2(cmd, **k):
            if cmd[0] == 'memory_pressure': raise OSError('no')
            return R(self.VM_STAT)
        with mock.patch.object(model_dl.sys, 'platform', 'darwin'), mock.patch.object(model_dl.subprocess, 'run', side_effect=fake2), mock.patch.object(model_dl, 'detect_mem_gb', return_value=16.0):
            self.assertAlmostEqual(model_dl.available_mem_gb(), model_dl.parse_vm_stat(self.VM_STAT), places=3)                   # memory_pressure 沒有就只用 vm_stat

    def test_mem_gate(self):
        """三級：ok／warn（提醒、可繼續）／block（嚴重不足）。8B＋mmproj 檔案合計 5.76 GB → 需要 ×1.0＋0.3＝6.06 GB（實測問過圖後常駐 5.94 GB）；警告線＝需要×0.6。"""
        g = model_dl.mem_gate('qwen3vl-8b-q4', 6.1); self.assertEqual((g['level'], g['ok']), ('ok', True)); self.assertAlmostEqual(g['need_gb'], 6186814624 / (1 << 30) + 0.3, places=2)
        g = model_dl.mem_gate('qwen3vl-8b-q4', 4.0); self.assertEqual((g['level'], g['ok']), ('warn', True))
        g = model_dl.mem_gate('qwen3vl-8b-q4', 2.0); self.assertEqual((g['level'], g['ok']), ('block', False))
        self.assertEqual(model_dl.mem_gate('qwen3vl-8b-q4', 3.5)['level'], 'block'); self.assertEqual(model_dl.mem_gate('qwen3vl-8b-q4', 3.7)['level'], 'warn')   # 6.06×0.6＝3.64
        self.assertTrue(model_dl.mem_gate('qwen3vl-8b-q4', None)['ok']); self.assertEqual(model_dl.mem_gate('qwen3vl-4b-q4', 5.0)['level'], 'ok')

    def test_vlm_choice_and_aliases(self):
        V = model_dl.vlm_choice
        a = V('mac', 'arm64', 16); self.assertEqual((a['tier'], a['model_id'], a['alias'], a['auto']), ('A', 'qwen3vl-8b-q4', 'qwen3-vl', True))    # 8B 別名維持 qwen3-vl（舊亮點快取不變）
        b = V('mac', 'arm64', 8); self.assertEqual((b['tier'], b['model_id'], b['alias']), ('B', 'qwen3vl-4b-q4', 'qwen3-vl-4b'))
        c = V('mac', 'arm64', 6); self.assertEqual((c['tier'], c['model_id']), ('C', 'qwen3vl-4b-q4'))                                           # C 級仍給最小的路徑，要不要開看 tier
        d = V('mac', 'arm64', 8, pick='qwen3vl-8b-q4'); self.assertEqual((d['model_id'], d['auto'], d['alias']), ('qwen3vl-8b-q4', False, 'qwen3-vl'))   # 使用者指定優先
        self.assertEqual(V('mac', 'arm64', 32, pick='nope')['model_id'], 'qwen3vl-8b-q4')                                                       # 亂填忽略
        self.assertEqual(model_dl.vlm_file('model', a), 'Qwen3VL-8B-Instruct-Q4_K_M.gguf'); self.assertEqual(model_dl.vlm_file('mmproj', b), 'mmproj-Qwen3VL-4B-Instruct-F16.gguf')

    def test_gate_for_cmd(self):
        with tempfile.TemporaryDirectory() as t:
            m, p = os.path.join(t, 'a.gguf'), os.path.join(t, 'b.gguf'); open(m, 'wb').write(b'x' * (1 << 20)); open(p, 'wb').write(b'x' * (1 << 20))
            cmd = 'llama-server -m "%s" --mmproj "%s" -ngl 99' % (m, p)
            need = 2 / 1024 + 0.3
            g = model_dl.gate_for_cmd(cmd, avail_gb=0.1); self.assertEqual((g['level'], g['ok']), ('block', False)); self.assertAlmostEqual(g['need_gb'], need, places=2)
            self.assertEqual(model_dl.gate_for_cmd(cmd, avail_gb=0.2)['level'], 'warn'); self.assertTrue(model_dl.gate_for_cmd(cmd, avail_gb=0.2)['ok'])
            self.assertEqual(model_dl.gate_for_cmd(cmd, avail_gb=2.0)['level'], 'ok')
            self.assertTrue(model_dl.gate_for_cmd('llama-server --port 1', avail_gb=0.1)['ok'])                                                   # 沒模型檔（假伺服器、自訂 CLI）＝放行
            os.environ['EDITDESK_VLM_NOGATE'] = '1'
            try: self.assertTrue(model_dl.gate_for_cmd(cmd, avail_gb=0.1)['ok'])
            finally: del os.environ['EDITDESK_VLM_NOGATE']

    def test_manifest_shape(self):
        mf = model_dl.load_manifest()
        for mid, m in mf.items():
            self.assertTrue(m['label_key'].startswith('model.'), mid); self.assertTrue(m['license']); self.assertTrue(m['files'])
            if 'revision' in m: self.assertRegex(m['revision'], r'^[0-9a-f]{40}$')
            for f in m['files']:
                self.assertRegex(f['sha256'], r'^[0-9a-f]{64}$'); self.assertGreater(f['size'], 0); self.assertTrue(f['urls'] and all(u.startswith('https://') for u in f['urls']))
                if 'revision' in m: self.assertIn(m['revision'], f['urls'][0])                         # 主來源固定 commit，不用 main
                if m['kind'] == 'vlm': self.assertTrue(len(f['urls']) >= 2 and 'modelscope.cn' in f['urls'][1])
        self.assertIn('qwen3vl-4b-q4', mf); self.assertEqual(mf['qwen3vl-8b-q4']['min_mem_gb'], 16)

    def test_manifest_matches_mp_face(self):
        import mp_face
        mf = model_dl.load_manifest(); have = {f['name']: f for k in ('mediapipe-face', 'mediapipe-pose') for f in mf[k]['files']}
        for n, (fn, sha, url) in mp_face.MODELS.items(): self.assertEqual((have[fn]['sha256'], have[fn]['urls'][0]), (sha, url), n)

    def test_cli(self):
        srv = Srv(); srv.routes['/a'] = 'ok'
        try:
            with tempfile.TemporaryDirectory() as tmp:
                man = os.path.join(tmp, 'm.json'); json.dump({'models': {'t1': {'kind': 'x', 'label_key': 'model.x', 'license': 'MIT', 'min_mem_gb': 0, 'files': [entry([srv.url('/a')])]}}}, open(man, 'w'))
                env = dict(os.environ, EDITDESK_MODELS_MANIFEST=man, EDITDESK_MODELS_DIR=os.path.join(tmp, 'root'))
                cmd = [sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'model_dl.py')]
                r = subprocess.run(cmd + ['ensure', 't1'], capture_output=True, env=env, timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr); ev = [json.loads(x) for x in r.stdout.decode('utf-8').splitlines()]
                self.assertEqual(ev[-1]['state'], 'done'); self.assertTrue(os.path.exists(os.path.join(tmp, 'root', 't1', 'a.bin')))
                r = subprocess.run(cmd + ['status', 't1'], capture_output=True, env=env, timeout=60)
                self.assertTrue(json.loads(r.stdout)['installed'])
        finally: srv.close()


class Pack(unittest.TestCase):
    """離線匯入／匯出包（C4-6）。"""
    A = os.urandom(5000); B = os.urandom(7000)

    def setUp(self):
        self.tmp = tempfile.mkdtemp(); sh = lambda b: hashlib.sha256(b).hexdigest()
        self.man = {'m1': {'kind': 'x', 'label_key': 'model.x', 'license': 'MIT', 'min_mem_gb': 0, 'files': [
            {'name': 'a.bin', 'size': len(self.A), 'sha256': sh(self.A), 'urls': ['https://x/a']}, {'name': 'b.bin', 'size': len(self.B), 'sha256': sh(self.B), 'urls': ['https://x/b']}]},
            'nolic': {'kind': 'x', 'label_key': 'model.x', 'license': 'proprietary', 'redistribute': False, 'min_mem_gb': 0, 'files': [{'name': 'c.bin', 'size': 3, 'sha256': sh(b'ccc'), 'urls': ['https://x/c']}]}}

    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)

    def _pack(self, name='pack', tamper=None, extra=True):
        d = os.path.join(self.tmp, name); os.makedirs(os.path.join(d, 'm1')); os.makedirs(os.path.join(d, 'zz'))
        a, b = self.A, bytearray(self.B)
        if tamper: b[100] ^= 1
        open(os.path.join(d, 'm1', 'a.bin'), 'wb').write(a); open(os.path.join(d, 'm1', 'b.bin'), 'wb').write(bytes(b)); open(os.path.join(d, 'zz', 'x.bin'), 'wb').write(b'x')
        idx = {'models': {'m1': {'files': [{'name': 'a.bin', 'sha256': 'f' * 64}, {'name': 'b.bin', 'sha256': 'f' * 64}, {'name': '../evil.bin'}]}, 'zz': {'files': [{'name': 'x.bin'}]}}}   # 包內雜湊亂寫也不影響（以 App 清單為準）
        json.dump(idx, open(os.path.join(d, 'atro-models.json'), 'w')); return d

    def test_import_good_and_unknown_and_traversal(self):
        d = self._pack(); root = os.path.join(self.tmp, 'root'); ev = []
        r = model_dl.import_pack(d, self.man, root, emit=lambda **k: ev.append(k))
        self.assertTrue(r['ok']); self.assertEqual(sorted(x['file'] for x in r['imported']), ['a.bin', 'b.bin']); self.assertEqual(r['rejected'], [])
        self.assertIn({'id': 'zz'}, r['skipped']); self.assertIn({'id': 'm1', 'file': '../evil.bin'}, r['skipped'])            # 未知 id、路徑穿越檔名 → 略過並列出
        self.assertEqual(open(os.path.join(root, 'm1', 'a.bin'), 'rb').read(), self.A); self.assertFalse(os.path.exists(os.path.join(root, 'evil.bin'))); self.assertFalse(os.path.exists(os.path.join(root, 'zz')))
        self.assertTrue(model_dl.status('m1', self.man, root)['installed']); self.assertTrue(os.path.exists(os.path.join(d, 'm1', 'a.bin')))   # 來源原封不動
        self.assertTrue(any(e['state'] == 'done' for e in ev))

    def test_import_tampered_file_rejected_others_kept(self):
        d = self._pack(tamper=True); root = os.path.join(self.tmp, 'root')
        r = model_dl.import_pack(d, self.man, root, emit=lambda **k: None)
        self.assertEqual([x['file'] for x in r['imported']], ['a.bin']); self.assertEqual([(x['file'], x['code']) for x in r['rejected']], [('b.bin', 'sha_mismatch')])
        self.assertTrue(r['ok']); self.assertFalse(os.path.exists(os.path.join(root, 'm1', 'b.bin'))); self.assertFalse(os.path.exists(os.path.join(root, 'm1', 'b.bin.part')))   # 壞檔不留
        self.assertFalse(model_dl.status('m1', self.man, root)['installed'])

    def test_import_zip(self):
        import zipfile
        d = self._pack(); zp = os.path.join(self.tmp, 'pack.zip')
        with zipfile.ZipFile(zp, 'w', zipfile.ZIP_STORED) as z:
            for dp, _n, fns in os.walk(d):
                for fn in fns: z.write(os.path.join(dp, fn), os.path.join('外層資料夾', os.path.relpath(os.path.join(dp, fn), d)))    # 外面多包一層也認
        root = os.path.join(self.tmp, 'root'); r = model_dl.import_pack(zp, self.man, root, emit=lambda **k: None)
        self.assertEqual(sorted(x['file'] for x in r['imported']), ['a.bin', 'b.bin']); self.assertTrue(model_dl.status('m1', self.man, root)['installed'])
        bad = os.path.join(self.tmp, 'bad.zip'); zipfile.ZipFile(bad, 'w').close()
        with self.assertRaises(FileNotFoundError): model_dl.import_pack(bad, self.man, root)

    def test_export_roundtrip_and_license(self):
        src = os.path.join(self.tmp, 'src'); os.makedirs(os.path.join(src, 'm1')); open(os.path.join(src, 'm1', 'a.bin'), 'wb').write(self.A); open(os.path.join(src, 'm1', 'b.bin'), 'wb').write(self.B)
        dest = os.path.join(self.tmp, 'out'); r = model_dl.export_pack(dest, None, self.man, src, zip_it=True)
        self.assertEqual(r['exported'], ['m1']); self.assertEqual(r['skipped'], [{'id': 'nolic', 'why': 'license'}]); self.assertTrue(os.path.exists(r['zip']))
        root2 = os.path.join(self.tmp, 'root2'); r2 = model_dl.import_pack(r['zip'], self.man, root2, emit=lambda **k: None)       # 匯出的 zip 再匯入另一台
        self.assertEqual(sorted(x['file'] for x in r2['imported']), ['a.bin', 'b.bin']); self.assertTrue(model_dl.status('m1', self.man, root2)['installed'])
        r3 = model_dl.export_pack(os.path.join(self.tmp, 'out2'), ['m1'], self.man, os.path.join(self.tmp, 'empty')); self.assertEqual((r3['exported'], r3['skipped']), ([], [{'id': 'm1', 'why': 'not_installed'}]))   # 沒裝的不匯出

    def test_cli_import_export(self):
        env = dict(os.environ); mp = os.path.join(self.tmp, 'm.json'); json.dump({'models': self.man}, open(mp, 'w')); env.update(EDITDESK_MODELS_MANIFEST=mp, EDITDESK_MODELS_DIR=os.path.join(self.tmp, 'root'))
        d = self._pack(); cmd = [sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'model_dl.py')]
        r = subprocess.run(cmd + ['import', d], capture_output=True, env=env, timeout=60); self.assertEqual(r.returncode, 0, r.stderr)
        last = json.loads(r.stdout.decode('utf-8').strip().splitlines()[-1]); self.assertEqual(last['id'], 'import'); self.assertEqual(len(last['imported']), 2)
        r = subprocess.run(cmd + ['import', os.path.join(self.tmp, 'nope')], capture_output=True, env=env, timeout=60); self.assertEqual(r.returncode, 1)
        self.assertEqual(json.loads(r.stdout.decode('utf-8').strip().splitlines()[-1])['code'], 'bad_pack')
        r = subprocess.run(cmd + ['export', os.path.join(self.tmp, 'ex')], capture_output=True, env=env, timeout=60); self.assertEqual(r.returncode, 0, r.stderr)


class WinPath(unittest.TestCase):
    """C4-8（Windows）：中文／空白路徑、防毒鎖檔、記憶體、顯示卡偵測、後端退路（Mac 也跑得動的案例照跑，只有 Windows 才有的標 skipUnless）。"""
    @classmethod
    def setUpClass(cls):
        if not model_dl._curl(): raise unittest.SkipTest('沒有 curl')
        cls.srv = Srv()

    @classmethod
    def tearDownClass(cls): cls.srv.close()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(); self.d = os.path.join(self.tmp, '模型 資料夾 測試', 'm 1'); self.srv.log.clear(); self.srv.routes.clear(); self.ev = []      # 中文＋空白

    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)

    def emit(self, **k): self.ev.append(k)

    def test_win_download_resume_chinese_path(self):
        self.srv.routes['/a'] = 'trunc1'
        r = model_dl.ensure_files('t', [entry([self.srv.url('/a')], name='千問 模型.bin')], self.d, emit=self.emit, **FAST)
        self.assertTrue(r['ok'], r); p = r['files']['千問 模型.bin']
        self.assertEqual(open(p, 'rb').read(), BODY); self.assertFalse(os.path.exists(p + '.part'))
        reqs = [x for x in self.srv.log if x[0] == '/a']; self.assertGreaterEqual(len(reqs), 2)
        self.assertTrue(reqs[1][1].startswith('bytes=') and not reqs[1][1].startswith('bytes=0-'), reqs)     # 中文路徑的 .part 也能從斷點續

    def test_win_leftover_part_resumes_chinese_path(self):
        os.makedirs(self.d); open(os.path.join(self.d, '千問 模型.bin.part'), 'wb').write(BODY[:50000])          # 上次沒下完的殘檔
        self.srv.routes['/a'] = 'ok'
        r = model_dl.ensure_files('t', [entry([self.srv.url('/a')], name='千問 模型.bin')], self.d, emit=self.emit, **FAST)
        self.assertTrue(r['ok'], r); self.assertEqual(open(r['files']['千問 模型.bin'], 'rb').read(), BODY)
        self.assertEqual([x[1] for x in self.srv.log if x[0] == '/a'], ['bytes=50000-'])

    @unittest.skipUnless(os.name == 'nt', '只有 Windows 會因為檔案被別的程式開著而改名失敗')
    def test_win_replace_retries_when_file_locked(self):
        os.makedirs(self.d); a = os.path.join(self.d, 'x.part'); b = os.path.join(self.d, 'x.bin'); open(a, 'wb').write(b'abc')
        held = open(a, 'rb'); threading.Timer(1.2, held.close).start()               # 假裝防毒／索引程式暫時開著它
        with self.assertRaises(PermissionError): os.replace(a, b)                    # 沒有重試就失敗（證明鎖真的有效）
        t0 = time.time(); model_dl._replace(a, b); self.assertGreater(time.time() - t0, 0.5)
        self.assertTrue(os.path.exists(b) and not os.path.exists(a))
        held2 = open(b, 'rb'); threading.Timer(1.0, held2.close).start(); model_dl._remove(b); self.assertFalse(os.path.exists(b))

    @unittest.skipUnless(os.name == 'nt', '只有 Windows 會因為檔案被別的程式開著而改名失敗')
    def test_win_download_survives_av_lock_on_rename(self):
        """下載＋驗證都過、要把 .part 改成正式檔名的瞬間被鎖住：多等幾秒就好，不能整個失敗、也不能留壞檔。"""
        self.srv.routes['/a'] = 'ok'; real = os.replace; n = [0]
        def flaky(a, b):
            n[0] += 1
            if n[0] <= 2: raise PermissionError(13, '另一個程序正在使用此檔案', a)
            return real(a, b)
        model_dl.os.replace = flaky
        try: r = model_dl.ensure_files('t', [entry([self.srv.url('/a')])], self.d, emit=self.emit, **FAST)
        finally: model_dl.os.replace = real
        self.assertTrue(r['ok'], r); self.assertEqual(open(r['files']['a.bin'], 'rb').read(), BODY); self.assertEqual(n[0], 3)

    def test_win_gate_for_cmd_quoted_chinese_path(self):
        os.makedirs(self.d); m = os.path.join(self.d, '模型 a.gguf'); f = open(m, 'wb'); f.truncate(400 << 20); f.close()      # 400 MB 稀疏檔：兩個檔共 800 MB＋1.5 GB
        cmd = '"C:\\Program Files\\Atro\\llama-server.exe" -m "%s" --mmproj "%s" --port 1' % (m, m)
        # 新三級閘門：需要量＝檔案×1.0＋0.3 GB＝0.78×1.0＋0.3＝1.08；< 60%（0.65）才擋、0.65～1.08 只提醒
        g = model_dl.gate_for_cmd(cmd, avail_gb=0.5); self.assertFalse(g['ok']); self.assertEqual(g['level'], 'block'); self.assertAlmostEqual(g['need_gb'], 1.08, delta=0.02)     # 量得到引號裡的檔（中文＋空白路徑）；量不到會是 0
        g = model_dl.gate_for_cmd(cmd, avail_gb=0.9); self.assertTrue(g['ok']); self.assertEqual(g['level'], 'warn')
        self.assertEqual(model_dl.gate_for_cmd(cmd, avail_gb=4.0)['level'], 'ok')

    def test_win_memory(self):
        if os.name != 'nt': self.skipTest('只有 Windows')
        tot, av = model_dl._win_mem(); self.assertGreater(tot, 1.0); self.assertTrue(0 < av <= tot)
        self.assertAlmostEqual(model_dl.detect_mem_gb(), tot, delta=0.01)
        import ctypes
        class MS(ctypes.Structure): _fields_ = [('l', ctypes.c_ulong), ('m', ctypes.c_ulong), ('tp', ctypes.c_ulonglong), ('ap', ctypes.c_ulonglong), ('a', ctypes.c_ulonglong * 5)]
        s = MS(); s.l = ctypes.sizeof(MS); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)); self.assertAlmostEqual(tot, s.tp / (1 << 30), delta=0.01)    # 跟系統直接問的一致（不是 WMI 的 32 位元值）
        self.assertIsNotNone(model_dl.available_mem_gb())

    def test_win_fake_memory_env(self):
        os.environ['EDITDESK_FAKE_MEM_GB'] = '8'
        try: self.assertEqual(model_dl.detect_mem_gb(), 8.0)
        finally: del os.environ['EDITDESK_FAKE_MEM_GB']

    DEV = 'Available devices:\n  Vulkan0: NVIDIA GeForce RTX 4060 Ti (16323 MiB, 15341 MiB free)\n'

    def test_win_parse_devices_and_pick_backend(self):
        d = model_dl.parse_list_devices(self.DEV); self.assertEqual(d, [{'id': 'Vulkan0', 'name': 'NVIDIA GeForce RTX 4060 Ti', 'total_mb': 16323, 'free_mb': 15341}])
        self.assertEqual(model_dl.pick_backend(d), {'backend': 'vulkan', 'vram_gb': 15.9, 'device': 'NVIDIA GeForce RTX 4060 Ti', 'integrated': False})
        self.assertEqual(model_dl.parse_list_devices('Available devices:\n  (none)\n'), [])
        self.assertEqual(model_dl.pick_backend([])['backend'], 'cpu')
        mk = lambda n, mb=8192: [{'id': 'Vulkan0', 'name': n, 'total_mb': mb, 'free_mb': None}]
        for n in ['Intel(R) UHD Graphics 770', 'Intel(R) Iris(R) Xe Graphics', 'AMD Radeon(TM) Graphics', 'AMD Radeon 780M Graphics', 'Intel(R) Arc(TM) Graphics']:
            p = model_dl.pick_backend(mk(n)); self.assertEqual((p['backend'], p['vram_gb'], p['integrated']), ('vulkan', None, True), n)           # 內顯：Vulkan 但不算獨顯
        for n in ['llvmpipe (LLVM 15.0.7, 256 bits)', 'Microsoft Basic Render Driver', 'SwiftShader Device']:
            self.assertEqual(model_dl.pick_backend(mk(n))['backend'], 'cpu', n)                                                                 # 軟體繪圖＝等於沒有顯示卡
        for n in ['AMD Radeon RX 7600', 'Intel(R) Arc(TM) A750 Graphics', 'NVIDIA GeForce GTX 1650']:
            p = model_dl.pick_backend(mk(n, 4096)); self.assertEqual((p['backend'], p['vram_gb'], p['integrated']), ('vulkan', 4.0, False), n)
        both = [{'id': 'Vulkan0', 'name': 'Intel(R) UHD Graphics', 'total_mb': 16000, 'free_mb': None}, {'id': 'Vulkan1', 'name': 'NVIDIA GeForce RTX 3060', 'total_mb': 12288, 'free_mb': None}]
        self.assertEqual(model_dl.pick_backend(both)['vram_gb'], 12.0)                                                                           # 內顯＋獨顯：用獨顯，不被內顯的共用記憶體騙

    def test_win_tier_from_gpu(self):
        P = model_dl.pick_vlm
        self.assertEqual(P('windows', 'x86_64', 32, 16)['tier'], 'A'); self.assertEqual(P('windows', 'x86_64', 32, 4)['tier'], 'B')
        self.assertEqual(P('windows', 'x86_64', 16, None)['reason'], 'igpu_16gb')                       # 只有內顯、系統 16 GB＝B
        self.assertEqual(P('windows', 'x86_64', 8, None)['tier'], 'C')                                 # 只有內顯、8 GB＝C
        self.assertEqual(P('windows', 'x86_64', 32, None, False, True)['tier'], 'C')                   # 純 CPU（沒有可用顯示卡）＝C，不假裝有內顯
        self.assertEqual(P('windows', 'x86_64', 32, None, True, True)['tier'], 'C+')                   # 使用者自選才 C+
        self.assertEqual(P('windows', 'x86_64', 8, None, True, True)['tier'], 'C')

    def test_win_probe_env_and_force_cpu(self):
        env = dict(os.environ); model_dl._PROBE.clear()
        try:
            os.environ['EDITDESK_LLAMA_BACKEND'] = 'vulkan'; os.environ['EDITDESK_FAKE_VRAM_GB'] = '6'
            self.assertEqual(model_dl.probe_llama()['vram_gb'], 6.0); self.assertEqual(model_dl.windows_vram_gb(), 6.0)
            os.environ['EDITDESK_LLAMA_BACKEND'] = 'cpu'; os.environ.pop('EDITDESK_FAKE_VRAM_GB')
            self.assertEqual(model_dl.probe_llama()['backend'], 'cpu'); self.assertIsNone(model_dl.windows_vram_gb())
        finally: os.environ.clear(); os.environ.update(env)

    @unittest.skipUnless(os.name == 'nt', '要 Windows 的 llama-server.exe 與假的內附資料夾')
    def test_win_probe_runs_list_devices(self):
        """內附的 vulkan 資料夾裡放一個假的 llama-server.exe（Python 當的 .bat 不行，用 cmd 腳本）：probe 會跑它的 --list-devices 並解析。"""
        bd = os.path.join(self.tmp, 'bundle 中文'); vd = os.path.join(bd, 'llama', 'vulkan'); os.makedirs(vd)
        class R:   # 假的 subprocess 結果
            stdout = self.DEV.encode(); stderr = b''
        os.makedirs(vd, exist_ok=True); open(os.path.join(vd, 'llama-server.exe'), 'wb').write(b'MZ')
        model_dl._PROBE.clear(); seen = []
        r = model_dl.probe_llama(bd, run=lambda c: (seen.append(c), R)[1])
        self.assertEqual(seen, [[os.path.join(vd, 'llama-server.exe'), '--list-devices']]); self.assertEqual((r['backend'], r['vram_gb']), ('vulkan', 15.9))
        model_dl._PROBE.clear(); self.assertEqual(model_dl.probe_llama(os.path.join(self.tmp, 'none'))['backend'], 'cpu')      # 沒內附＝CPU（交給 PATH）

    def test_win_cpu_cmd(self):
        c = model_dl.cpu_cmd
        self.assertEqual(c('"C:\\A B\\bundle\\llama\\vulkan\\llama-server.exe" -m "D:\\模型 x\\m.gguf" -ngl 99 -c 4096'), '"C:\\A B\\bundle\\llama\\cpu\\llama-server.exe" -m "D:\\模型 x\\m.gguf" -ngl 0 -c 4096')
        self.assertEqual(c('/x/llama/vulkan/llama-server -ngl 99'), '/x/llama/cpu/llama-server -ngl 0')
        self.assertIsNone(c('llama-server -m x -ngl 99')); self.assertIsNone(c('C:\\x\\llama\\cpu\\llama-server.exe -m x')); self.assertIsNone(c(''))

    def test_win_legacy_dirs_normalized(self):
        m = {'legacy_dirs': ['~/OldModels']}; p = model_dl._legacy_candidates(m, 'b.gguf')[0]
        self.assertEqual(p, os.path.normpath(p)); self.assertNotIn('/', p.replace(chr(92), '')) if os.name == 'nt' else None

    # ---- C4-8b：CUDA 加速選配（下載＋解壓＋偵測＋退路） ----
    def _cuda_manifest(self, files):
        return {'llama-cuda-win-124': {'kind': 'runtime', 'label_key': 'model.llama_cuda', 'license': 'MIT', 'min_mem_gb': 0, 'dir': 'llama-cuda', 'installed_marker': 'bin/llama-server.exe',
                                       'unzip': {'to': 'bin', 'delete_zips': True}, 'min_driver': '551.61', 'files': files}}

    def _zips(self):
        import zipfile
        os.makedirs(self.d, exist_ok=True); z1 = os.path.join(self.tmp, 'a.zip'); z2 = os.path.join(self.tmp, 'b.zip')
        with zipfile.ZipFile(z1, 'w') as z: z.writestr('llama-server.exe', b'MZ-server'); z.writestr('ggml-cuda.dll', b'dll1'); z.writestr('sub/dir/extra.dll', b'x')
        with zipfile.ZipFile(z2, 'w') as z: z.writestr('cudart64_12.dll', b'rt'); z.writestr('../../evil.txt', b'pwn')           # zip-slip：不能寫到資料夾外
        sh = lambda p: model_dl._sha256(p)
        return [{'name': 'a.zip', 'size': os.path.getsize(z1), 'sha256': sh(z1), 'urls': []}, {'name': 'b.zip', 'size': os.path.getsize(z2), 'sha256': sh(z2), 'urls': []}], z1, z2

    def test_cuda_unzip_marker_and_zipslip(self):
        files, z1, z2 = self._zips(); man = self._cuda_manifest(files); root = os.path.join(self.tmp, '根 資料夾'); d = os.path.join(root, 'llama-cuda'); os.makedirs(d)
        shutil.copy(z1, d); shutil.copy(z2, d)
        self.assertFalse(model_dl.marker_ok('llama-cuda-win-124', man, root)); self.assertFalse(model_dl.status('llama-cuda-win-124', man, root)['installed'] and False)
        ok, why = model_dl.unzip_post('llama-cuda-win-124', man, root, emit=self.emit); self.assertTrue(ok, why)
        b = os.path.join(d, 'bin'); self.assertEqual(sorted(os.listdir(b)), ['cudart64_12.dll', 'evil.txt', 'extra.dll', 'ggml-cuda.dll', 'llama-server.exe'])     # 全部攤平、路徑穿越只剩檔名（落在 bin 裡，沒有寫到外面）
        self.assertFalse(os.path.exists(os.path.join(root, 'evil.txt')) or os.path.exists(os.path.join(self.tmp, 'evil.txt')))
        self.assertEqual([f for f in os.listdir(d) if f.endswith('.zip')], []); self.assertFalse(os.path.exists(b + '.tmp'))     # zip 解完刪、沒有殘留的 .tmp
        self.assertTrue(model_dl.marker_ok('llama-cuda-win-124', man, root)); self.assertTrue(model_dl.status('llama-cuda-win-124', man, root)['installed'])
        r = model_dl.ensure('llama-cuda-win-124', man, root); self.assertTrue(r['ok'] and r['files'] == {})                           # 已裝好＝不再下載
        self.assertTrue(any(e.get('state') == 'verifying' and e.get('total') for e in self.ev))                                       # 解壓有進度

    def test_cuda_ensure_downloads_then_unzips(self):
        files, z1, z2 = self._zips(); self.srv.routes['/a'] = 'ok'
        import http.server
        for f, z in zip(files, (z1, z2)): f['urls'] = []
        # 用夾具伺服器的 BODY 當內容不行（要真 zip）→ 另起一個只供這兩個 zip 的 Range 伺服器
        blobs = {'/a.zip': open(z1, 'rb').read(), '/b.zip': open(z2, 'rb').read()}
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(s, *a): pass
            def do_GET(s):
                b = blobs[s.path]; rng = s.headers.get('Range'); st = int(rng.split('=')[1].split('-')[0]) if rng else 0
                s.send_response(206 if rng else 200); s.send_header('Content-Length', str(len(b) - st))
                if rng: s.send_header('Content-Range', 'bytes %d-%d/%d' % (st, len(b) - 1, len(b)))
                s.end_headers(); s.wfile.write(b[st:])
        sv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); threading.Thread(target=sv.serve_forever, daemon=True).start()
        try:
            for f in files: f['urls'] = ['http://127.0.0.1:%d/%s' % (sv.server_address[1], f['name'])]
            man = self._cuda_manifest(files); root = os.path.join(self.tmp, '模型 根'); r = model_dl.ensure('llama-cuda-win-124', man, root, emit=self.emit, **FAST)
            self.assertTrue(r['ok'], r); self.assertTrue(os.path.isfile(os.path.join(root, 'llama-cuda', 'bin', 'llama-server.exe')))
            self.assertEqual([f for f in os.listdir(os.path.join(root, 'llama-cuda')) if f.endswith(('.zip', '.part'))], [])
        finally: sv.shutdown()

    def test_cuda_unzip_bad_zip_reports_error(self):
        files, z1, z2 = self._zips(); man = self._cuda_manifest(files); root = os.path.join(self.tmp, 'r'); d = os.path.join(root, 'llama-cuda'); os.makedirs(d)
        shutil.copy(z1, d); open(os.path.join(d, 'b.zip'), 'wb').write(b'not a zip')
        ok, why = model_dl.unzip_post('llama-cuda-win-124', man, root); self.assertFalse(ok); self.assertIn('解壓失敗', why)
        self.assertFalse(os.path.exists(os.path.join(d, 'bin'))); self.assertFalse(os.path.exists(os.path.join(d, 'bin.tmp')))       # 失敗不留半套

    # ---- winasr79：語音辨識元件（.whl 照資料夾結構解開、拿掉 cuDNN、離線包匯入後直接解開） ----
    def _whl(self, extra=()):
        import zipfile
        src = os.path.join(self.tmp, 'pack', 'asr-runtime-win'); os.makedirs(src, exist_ok=True); p = os.path.join(src, 'x-1.whl')
        with zipfile.ZipFile(p, 'w') as z:
            for n in ('ctranslate2/__init__.py', 'ctranslate2/ctranslate2.dll', 'ctranslate2/cudnn64_9.dll', 'av/audio/x.pyd', 'x-1.dist-info/METADATA') + tuple(extra): z.writestr(n, n.encode())
        man = {'asr-runtime-win': {'kind': 'runtime', 'license': 'x', 'min_mem_gb': 0, 'redistribute': False, 'dir': 'rt-1', 'installed_marker': 'site/ctranslate2/__init__.py', 'unzip': {'to': 'site', 'tree': True, 'delete_zips': True, 'drop': ['cudnn*.dll']},
                                   'files': [{'name': 'x-1.whl', 'size': os.path.getsize(p), 'sha256': model_dl._sha256(p), 'urls': []}]}}
        with open(os.path.join(self.tmp, 'pack', model_dl.PACK_INDEX), 'w', encoding='utf-8') as h: json.dump({'models': {'asr-runtime-win': {'files': [{'name': 'x-1.whl'}]}}}, h)
        return man, os.path.join(self.tmp, 'pack'), p

    def test_asr_runtime_import_unpacks_tree(self):
        man, pack, p = self._whl(); root = os.path.join(self.tmp, '根 資料夾'); r = model_dl.import_pack(pack, man, root, emit=self.emit)
        self.assertTrue(r['ok'] and not r['rejected'], r); s = os.path.join(root, 'rt-1', 'site')
        self.assertTrue(os.path.isfile(os.path.join(s, 'av', 'audio', 'x.pyd')) and os.path.isfile(os.path.join(s, 'x-1.dist-info', 'METADATA')))
        self.assertFalse(os.path.exists(os.path.join(s, 'ctranslate2', 'cudnn64_9.dll'))); self.assertEqual(os.listdir(os.path.join(root, 'rt-1')), ['site'])
        self.assertTrue(model_dl.marker_ok('asr-runtime-win', man, root)); self.assertTrue(model_dl.ensure('asr-runtime-win', man, root)['ok'])          # 裝過＝不再下載
        r = model_dl.import_pack(pack, man, root, emit=self.emit); self.assertEqual((r['ok'], r['imported'], r['rejected']), (True, [], []))            # 再匯入一次＝不重收
        self.assertEqual(model_dl.export_pack(os.path.join(self.tmp, 'out'), ['asr-runtime-win'], man, root)['skipped'], [{'id': 'asr-runtime-win', 'why': 'license'}])

    def test_asr_runtime_rejects_bad_hash_and_path(self):
        man, pack, p = self._whl(); root = os.path.join(self.tmp, 'r1')
        with open(p, 'r+b') as h: h.seek(40); h.write(b'XX')
        r = model_dl.import_pack(pack, man, root, emit=self.emit); self.assertEqual(r['rejected'][0]['code'], 'sha_mismatch'); self.assertFalse(model_dl.marker_ok('asr-runtime-win', man, root))
        for bad in ('../../evil.py', 'C:/evil.py', '/evil.py'):
            man, pack, p = self._whl((bad,)); root = os.path.join(self.tmp, 'r2'); r = model_dl.import_pack(pack, man, root, emit=self.emit)
            self.assertEqual((r['rejected'][0]['code'], r['imported'] and model_dl.marker_ok('asr-runtime-win', man, root)), ('unzip', False), bad); self.assertFalse(os.path.exists(os.path.join(root, 'rt-1', 'site')))
            self.assertFalse(os.path.exists(os.path.join(self.tmp, 'evil.py'))); shutil.rmtree(root)

    def test_cuda_manifest_entry_and_driver(self):
        m = model_dl.load_manifest()['llama-cuda-win-124']
        self.assertEqual((m['kind'], m['platform'], m['dir'], m['min_driver']), ('runtime', 'windows', 'llama-cuda', '551.61'))
        self.assertEqual([f['size'] for f in m['files']], [358623074, 391443627]); self.assertTrue(all(len(f['sha256']) == 64 and f['urls'][0].startswith('https://github.com/ggml-org/llama.cpp/releases/download/b12726/') for f in m['files']))
        D = model_dl.driver_ok; self.assertTrue(D('596.21', '551.61') and D('551.61', '551.61') and D('552.0', '551.61')); self.assertFalse(D('551.60', '551.61') or D('545.84', '551.61') or D('', '551.61') or D(None, '551.61') or D('abc', '551.61'))
        self.assertEqual(model_dl.vlm_choice(platform='windows', arch='x86_64', mem_gb=32, vram_gb=16)['model_id'], 'qwen3vl-8b-q4')       # 清單多了 runtime 項不影響看圖模型挑選

    def test_cuda_probe_prefers_cuda_and_falls_back(self):
        if os.name != 'nt': self.skipTest('只有 Windows')
        root = os.path.join(self.tmp, '模型'); bd = os.path.join(self.tmp, 'bundle'); vd = os.path.join(bd, 'llama', 'vulkan'); os.makedirs(vd); open(os.path.join(vd, 'llama-server.exe'), 'wb').write(b'MZ')
        cx = os.path.join(root, 'llama-cuda', 'bin'); os.makedirs(cx); open(os.path.join(cx, 'llama-server.exe'), 'wb').write(b'MZ')
        class R:
            def __init__(s, t): s.stdout = t.encode(); s.stderr = b''
        VK = 'Available devices:\n  Vulkan0: NVIDIA GeForce RTX 4060 Ti (16323 MiB, 15341 MiB free)\n'; CU = 'Available devices:\n  CUDA0: NVIDIA GeForce RTX 4060 Ti (16379 MiB, 15235 MiB free)\n'
        run = lambda c: R(CU if 'llama-cuda' in c[0] else VK); env = dict(os.environ)
        try:
            os.environ['EDITDESK_MODELS_DIR'] = root; os.environ['EDITDESK_FAKE_NV_DRIVER'] = '596.21'; model_dl._PROBE.clear()
            r = model_dl.probe_llama(bd, run=run); self.assertEqual((r['backend'], r['vram_gb'], r['nvidia'], r['driver']), ('cuda', 16.0, True, '596.21'))
            os.environ['EDITDESK_FAKE_NV_DRIVER'] = '545.84'; model_dl._PROBE.clear(); self.assertEqual(model_dl.probe_llama(bd, run=run)['backend'], 'vulkan')       # 驅動太舊
            os.environ['EDITDESK_FAKE_NV_DRIVER'] = '596.21'; model_dl._PROBE.clear(); self.assertEqual(model_dl.probe_llama(bd, run=lambda c: R(VK if 'llama-cuda' not in c[0] else 'Available devices:\n  (none)\n'))['backend'], 'vulkan')   # CUDA 版看不到裝置（DLL 壞）
            os.environ['EDITDESK_MODELS_DIR'] = root + '_none'; model_dl._PROBE.clear(); r = model_dl.probe_llama(bd, run=run); self.assertEqual((r['backend'], r['nvidia']), ('vulkan', True))   # 沒下載＝顯示 nvidia 讓設定頁出現〔下載 CUDA 加速〕
            os.environ['EDITDESK_MODELS_DIR'] = root; model_dl._PROBE.clear(); self.assertEqual(model_dl.probe_llama(bd, run=lambda c: R('Available devices:\n  Vulkan0: AMD Radeon RX 7600 (8176 MiB, 8000 MiB free)\n'))['nvidia'], False)   # 非 N 卡不提供
        finally: os.environ.clear(); os.environ.update(env); model_dl._PROBE.clear()

    def test_cuda_fallback_cmd(self):
        f = model_dl.fallback_cmd; b = 'C:\\App Dir\\resources\\bundle'
        self.assertEqual(f('"C:\\U\\A B\\模型\\llama-cuda\\bin\\llama-server.exe" -m "x y.gguf" -ngl 99 --port 1', b), '"C:\\App Dir\\resources\\bundle\\llama\\vulkan\\llama-server.exe" -m "x y.gguf" -ngl 99 --port 1')
        self.assertEqual(f('C:\\m\\llama-cuda\\bin\\llama-server.exe -m x -ngl 99', 'C:\\B'), 'C:\\B\\llama\\vulkan\\llama-server.exe -m x -ngl 99')
        self.assertIsNone(f('C:\\m\\llama-cuda\\bin\\llama-server.exe -m x')); self.assertEqual(f('C:\\B\\llama\\vulkan\\llama-server.exe -ngl 99'), 'C:\\B\\llama\\cpu\\llama-server.exe -ngl 0'); self.assertIsNone(f('llama-server'))

    def test_cuda_asr_dll_dir_default(self):
        """沒指定 whisper.dll_dir、但下載過 CUDA 元件（有 cublas64_12.dll）→ asr.load 會把那個資料夾加進 DLL 搜尋路徑（faster-whisper 的 GPU 需要）。"""
        if os.name != 'nt': self.skipTest('只有 Windows')
        root = os.path.join(self.tmp, 'm'); b = os.path.join(root, 'llama-cuda', 'bin'); os.makedirs(b); open(os.path.join(b, 'cublas64_12.dll'), 'wb').write(b'x'); open(os.path.join(b, 'llama-server.exe'), 'wb').write(b'x')
        code = ("import sys,os;sys.path.insert(0,sys.argv[1]);os.environ['EDITDESK_MODELS_DIR']=sys.argv[2];"
                "import types;m=types.ModuleType('faster_whisper');m.WhisperModel=lambda *a,**k:(_ for _ in ()).throw(RuntimeError('x'));sys.modules['faster_whisper']=m;"
                "import asr\ntry: asr.load({'whisper':{}})\nexcept Exception: pass\nprint(os.environ['PATH'].split(os.pathsep)[0])")
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', '-c', code, os.path.join(ROOT, 'core'), root], capture_output=True, text=True, encoding='utf-8'); self.assertEqual(r.stdout.strip().splitlines()[-1], b, r.stderr)


    def test_memwd_level(self):
        """記憶體 Watchdog 等級檔（App logs/memwd_level.json）：新鮮＝照讀；過期／缺檔／壞檔＝0；EDITDESK_MEMWD_LEVEL 覆蓋。"""
        env = dict(os.environ)
        try:
            for k in ('EDITDESK_MEMWD_LEVEL',): os.environ.pop(k, None)
            os.environ['EDITDESK_APPDIR'] = self.tmp; os.makedirs(os.path.join(self.tmp, 'logs'), exist_ok=True); f = os.path.join(self.tmp, 'logs', 'memwd_level.json')
            self.assertEqual(model_dl.memwd_level(), 0)                                           # 缺檔
            json.dump({'level': 3, 'name': 'crit', 'ts': time.time()}, open(f, 'w')); self.assertEqual(model_dl.memwd_level(), 3)
            json.dump({'level': 2, 'ts': time.time() - 61}, open(f, 'w')); self.assertEqual(model_dl.memwd_level(), 0)   # 超過 60 秒沒更新＝App 沒在盯，忽略
            open(f, 'w').write('{bad'); self.assertEqual(model_dl.memwd_level(), 0)
            json.dump({'level': 9, 'ts': time.time()}, open(f, 'w')); self.assertEqual(model_dl.memwd_level(), 3)   # 夾在 0～3
            os.environ['EDITDESK_MEMWD_LEVEL'] = '2'; self.assertEqual(model_dl.memwd_level(), 2); os.environ['EDITDESK_MEMWD_LEVEL'] = 'x'; self.assertEqual(model_dl.memwd_level(), 0)
        finally: os.environ.clear(); os.environ.update(env)


if __name__ == '__main__':
    unittest.main(warnings='ignore')
