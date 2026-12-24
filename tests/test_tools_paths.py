"""tools.json 路徑展開（W9 2026-11-17）：「@app/…」＝App 專屬資料夾；舊 venv（~/venvs/editdesk、工作區 runtime/venv）偵測到就繼續用。
python -I -X utf8 tests/test_tools_paths.py
全部在暫存資料夾做（假的 App 資料夾、假的家目錄、假的工作區），不碰真的 ~/venvs/editdesk。
另跑 node desktop/setup_env.js 同一組案例，確認 main.js（setup_env.resolveAppPath）與 common.resolve_app_path 結果一樣。"""
import json, os, shutil, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'core'))
import common


def _n(x):
    """路徑比對不分斜線與反斜線（Windows 主機上 Python 用反斜線、Node 的 mac 模式用斜線）。"""
    if isinstance(x, str): return x.replace(chr(92), '/')
    if isinstance(x, list): return [_n(i) for i in x]
    return x


def touch(p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w').close()


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='w9 路徑 ')
        self.app = os.path.join(self.d, 'App 資料')
        self.home = os.path.join(self.d, 'home')
        self.zone = os.path.join(self.d, 'zone')
        self.env = dict(os.environ)
        os.environ['HOME'] = self.home; os.environ['USERPROFILE'] = self.home; os.environ['EDITDESK_APPDIR'] = self.app; [os.environ.pop(k, None) for k in ('EDITDESK_HOME', 'EDITDESK_BUNDLE')]   # BUNDLE（全包版的內附工具）會蓋掉 tools.json

    def tearDown(self):
        os.environ.clear(); os.environ.update(self.env)
        shutil.rmtree(self.d, ignore_errors=True)

    def test_app_dir(self):
        self.assertEqual(common.app_dir(), self.app)
        del os.environ['EDITDESK_APPDIR']; os.environ['EDITDESK_HOME'] = '/x/h'
        self.assertEqual(common.app_dir(), '/x/h')
        del os.environ['EDITDESK_HOME']
        # rename14：預設資料夾叫 Atro；只有舊名「剪輯指令台」存在時沿用舊的；兩邊都有用 Atro
        if sys.platform == 'darwin': base = os.path.join(self.home, 'Library', 'Application Support')
        elif os.name == 'nt': base = os.path.join(self.home, 'AppData', 'Roaming'); os.environ['APPDATA'] = base
        else: base = os.path.join(self.home, '.config'); os.environ['XDG_CONFIG_HOME'] = base
        self.assertEqual(common.app_dir(), os.path.join(base, 'Atro'))
        os.makedirs(os.path.join(base, '剪輯指令台'))
        self.assertEqual(common.app_dir(), os.path.join(base, '剪輯指令台'))
        self.assertEqual(common.habits_home(), os.path.join(base, '剪輯指令台'))
        os.makedirs(os.path.join(base, 'Atro'))
        self.assertEqual(common.app_dir(), os.path.join(base, 'Atro'))
        self.assertEqual(common.habits_home(), os.path.join(base, 'Atro'))

    def test_new_venv_wins(self):
        touch(os.path.join(self.app, 'venv', 'bin', 'python'))
        touch(os.path.join(self.home, 'venvs', 'editdesk', 'bin', 'python'))
        self.assertEqual(common.resolve_app_path('@app/venv/bin/python', ['~/venvs/editdesk']), os.path.join(self.app, 'venv', 'bin', 'python'))

    def test_legacy(self):
        touch(os.path.join(self.home, 'venvs', 'editdesk', 'bin', 'python'))
        self.assertEqual(common.resolve_app_path('@app/venv/bin/python', ['~/venvs/editdesk']), os.path.join(self.home, 'venvs', 'editdesk', 'bin', 'python'))
        self.assertEqual(common.resolve_app_path('@app/venv', ['~/venvs/editdesk']), os.path.join(self.home, 'venvs', 'editdesk'))

    def test_legacy_relative_zone(self):
        touch(os.path.join(self.zone, 'runtime', 'venv', 'Scripts', 'python.exe'))
        self.assertEqual(common.resolve_app_path('@app/venv/Scripts/python.exe', ['runtime/venv'], zone=self.zone), os.path.join(self.zone, 'runtime', 'venv', 'Scripts', 'python.exe'))

    def test_none(self):
        self.assertEqual(common.resolve_app_path('@app/venv/bin/python', ['~/venvs/editdesk']), '')
        self.assertEqual(common.resolve_app_path('@app/models/x.gguf', ['~/venvs/editdesk']), '')   # legacy 只管 venv

    def test_untouched(self):
        for v in ['/opt/homebrew/bin/ffmpeg', 'ffmpeg', '', None, 3, '~/a']:
            self.assertEqual(common.resolve_app_path(v, ['~/venvs/editdesk']), v)

    def test_load_tools(self):
        """假工作區 tools.json：新設定（@app）、舊設定（tools.local.json 寫死 ~/venvs/editdesk）兩種都對"""
        pk = common.platform_key()
        touch(os.path.join(self.home, 'venvs', 'editdesk', 'bin', 'python'))
        os.makedirs(self.zone, exist_ok=True)
        prof = {'python': '@app/venv/bin/python', 'venv': '@app/venv', 'venv_legacy': ['~/venvs/editdesk'], 'whisper': {'python': '@app/venv/bin/python'}, 'ffmpeg': 'ffmpeg'}
        json.dump({'profiles': {pk: prof}}, open(os.path.join(self.zone, 'tools.json'), 'w'))
        old = common.ZONE; common.ZONE = self.zone
        try:
            t = common.load_tools()
            leg = os.path.join(self.home, 'venvs', 'editdesk', 'bin', 'python')
            self.assertEqual((t['python'], t['whisper']['python'], t['venv']), (leg, leg, os.path.dirname(os.path.dirname(leg))))
            touch(os.path.join(self.app, 'venv', 'bin', 'python'))   # 精靈建好新 venv → 改用新的
            t = common.load_tools(); self.assertEqual(t['python'], os.path.join(self.app, 'venv', 'bin', 'python'))
            json.dump({'profiles': {pk: {'python': '~/venvs/editdesk/bin/python'}}}, open(os.path.join(self.zone, 'tools.local.json'), 'w'))   # 舊寫法照舊
            t = common.load_tools(); self.assertEqual(os.path.normpath(t['python']), leg); self.assertEqual(t['whisper']['python'], os.path.join(self.app, 'venv', 'bin', 'python'))
        finally:
            common.ZONE = old

    def test_parity_with_node(self):
        """同一組案例，Node（setup_env.resolveAppPath）與 Python 結果一樣"""
        node = shutil.which('node')
        if not node: self.skipTest('沒有 node')
        touch(os.path.join(self.home, 'venvs', 'editdesk', 'bin', 'python'))
        touch(os.path.join(self.zone, 'runtime', 'venv', 'bin', 'python'))
        touch(os.path.join(self.app, 'models', 'm.gguf'))
        cases = [['@app/venv/bin/python', ['~/venvs/editdesk']], ['@app/venv/bin/python', ['runtime/venv']], ['@app/venv/bin/python', ['/nope']],
                 ['@app/models/m.gguf', []], ['@app/venv', ['~/venvs/editdesk']], ['~/x', []], ['ffmpeg', []]]
        js = ("const S=require(process.argv[1]);const c=JSON.parse(process.argv[2]);console.log(JSON.stringify(c.map(([v,l])=>S.resolveAppPath(v,{legacy:l,zone:process.argv[3],homedir:process.argv[4]}))))")
        r = subprocess.run([node, '-e', js, os.path.join(HERE, 'desktop', 'setup_env.js'), json.dumps(cases), self.zone, self.home], capture_output=True, text=True, env=dict(os.environ))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [common.resolve_app_path(v, l, zone=self.zone) for v, l in cases])

    def _tok_fixture(self):
        """假工作區 core/models.json（兩個小檔）＋內附資料夾＋App 模型資料夾＋舊位置。"""
        os.makedirs(os.path.join(self.zone, 'core'), exist_ok=True)
        man = {'models': {'m1': {'kind': 'vlm', 'label_key': 'model.x', 'license': 'MIT', 'min_mem_gb': 1, 'legacy_dirs': ['~/OldModels'],
                                 'files': [{'name': 'a.gguf', 'size': 3, 'sha256': 'a' * 64, 'urls': ['https://x/a']}, {'name': 'b.gguf', 'size': 2, 'sha256': 'b' * 64, 'urls': ['https://x/b']}]}}}
        json.dump(man, open(os.path.join(self.zone, 'core', 'models.json'), 'w'))
        bd = os.path.join(self.d, 'Atro.app', 'Resources', 'bundle'); touch(os.path.join(bd, 'llama', 'llama-server'))
        root = os.path.join(self.app, 'models')
        os.makedirs(os.path.join(root, "m1"), exist_ok=True)
        open(os.path.join(root, 'm1', 'a.gguf'), 'wb').write(b'abc')                                    # 大小對（3）→ App 資料夾的
        os.makedirs(os.path.join(self.home, 'OldModels'), exist_ok=True)
        open(os.path.join(self.home, 'OldModels', 'b.gguf'), 'wb').write(b'zz')                          # 只有舊位置有，大小對（2）
        return bd, root

    TOK_CASES = ['@bundle/llama/llama-server -m @models/m1/a.gguf --mmproj @models/m1/b.gguf -ngl 99', '@bundle/other/thing', '@models/nope/x.gguf', '@models/m1/c.gguf', 'ffmpeg', '~/x', '@app/venv']

    def test_tokens(self):
        bd, root = self._tok_fixture(); no_brew = lambda p: os.path.exists(p) and not p.startswith(('/opt/homebrew', '/usr/local'))
        r = lambda v, **k: common.expand_tokens(v, zone=self.zone, models_root=root, exists=no_brew, **k)
        self.assertEqual(r(self.TOK_CASES[0], bundle_dir=bd), '"%s" -m "%s" --mmproj "%s" -ngl 99' % (os.path.join(bd, 'llama', 'llama-server'), os.path.join(root, 'm1', 'a.gguf'), os.path.join(self.home, 'OldModels', 'b.gguf')))
        self.assertEqual(r('@bundle/llama/llama-server -x', bundle_dir=os.path.join(self.d, 'none')), 'llama-server -x')       # 沒內附、沒 Homebrew → 交給 PATH
        self.assertEqual(r('@bundle/other/thing', bundle_dir=bd), '@bundle/other/thing')                                       # 非 llama-server 的找不到：原樣
        self.assertEqual(r('@models/nope/x.gguf'), '@models/nope/x.gguf')                                                      # 清單沒有的 id：原樣
        self.assertEqual(r('@models/m1/c.gguf'), '"%s"' % os.path.join(root, 'm1', 'c.gguf'))                                          # 清單沒有的檔：App 資料夾位置
        os.remove(os.path.join(root, 'm1', 'a.gguf')); open(os.path.join(root, 'm1', 'a.gguf'), 'wb').write(b'abcd')           # 大小不對 → 當沒有
        self.assertEqual(r('@models/m1/a.gguf'), '"%s"' % os.path.join(root, 'm1', 'a.gguf'))
        for v in self.TOK_CASES[4:]: self.assertEqual(r(v), v)

    def test_tokens_load_tools_env(self):
        """load_tools：EDITDESK_BUNDLE_DIR 內附 llama-server 優先於 Homebrew；tools.local.json 寫死的 start_cmd 照舊。"""
        bd, root = self._tok_fixture(); pk = common.platform_key()
        json.dump({'profiles': {pk: {'vlm': {'start_cmd': '@bundle/llama/llama-server -m @models/m1/a.gguf --port 1'}}}}, open(os.path.join(self.zone, 'tools.json'), 'w'))
        old = common.ZONE; common.ZONE = self.zone; os.environ['EDITDESK_BUNDLE_DIR'] = bd; os.environ['EDITDESK_MODELS_DIR'] = root
        try:
            self.assertEqual(common.load_tools()['vlm']['start_cmd'], '"%s" -m "%s" --port 1' % (os.path.join(bd, 'llama', 'llama-server'), os.path.join(root, 'm1', 'a.gguf')))
            json.dump({'profiles': {pk: {'vlm': {'start_cmd': '/my/llama-server -m /my/x.gguf'}}}}, open(os.path.join(self.zone, 'tools.local.json'), 'w'))
            self.assertEqual(common.load_tools()['vlm']['start_cmd'], '/my/llama-server -m /my/x.gguf')                         # 自訂優先
        finally: common.ZONE = old

    def test_tokens_parity_with_node(self):
        node = shutil.which('node')
        if not node: self.skipTest('沒有 node')
        bd, root = self._tok_fixture(); cases = self.TOK_CASES + ['@bundle/llama/llama-server -x']
        js = ("const S=require(process.argv[1]),fs=require('fs');const c=JSON.parse(process.argv[2]);const ex=p=>fs.existsSync(p)&&!p.startsWith('/opt/homebrew')&&!p.startsWith('/usr/local');"
              "console.log(JSON.stringify(c.map(v=>S.expandTokens(v,{bundle:process.argv[3],zone:process.argv[4],modelsRoot:process.argv[5],homedir:process.argv[6],exists:ex,platform:'mac'}))))")
        r = subprocess.run([node, '-e', js, os.path.join(HERE, 'desktop', 'setup_env.js'), json.dumps(cases), bd, self.zone, root, self.home], capture_output=True, text=True, env=dict(os.environ))
        self.assertEqual(r.returncode, 0, r.stderr)
        no_brew = lambda p: os.path.exists(p) and not p.startswith(('/opt/homebrew', '/usr/local'))
        self.assertEqual(_n(json.loads(r.stdout)), _n([common.expand_tokens(v, bundle_dir=bd, zone=self.zone, models_root=root, exists=no_brew) for v in cases]))
        r2 = subprocess.run([node, '-e', js, os.path.join(HERE, 'desktop', 'setup_env.js'), json.dumps(['@bundle/llama/llama-server -x']), os.path.join(self.d, 'none'), self.zone, root, self.home], capture_output=True, text=True)
        self.assertEqual(json.loads(r2.stdout), ['llama-server -x'])


    def test_vlm_tokens_parity_with_node(self):
        """C4-4：@vlm/model｜mmproj｜alias 依電腦等級展開；Python（expand_tokens）與 Node（expandTokens）逐案一樣；pickVlm 分級表兩邊一致。"""
        node = shutil.which('node')
        if not node: self.skipTest('沒有 node')
        root = os.path.join(self.app, 'models'); toks = ['@vlm/model', '@vlm/mmproj', '@vlm/alias', '-m @vlm/model --mmproj @vlm/mmproj --alias @vlm/alias', '@vlm/nope']
        machines = [(16, 'arm64', None), (32, 'arm64', None), (8, 'arm64', None), (6, 'arm64', None), (16, 'arm64', 'qwen3vl-4b-q4'), (8, 'arm64', 'qwen3vl-8b-q4')]
        js = ("const S=require(process.argv[1]);const c=JSON.parse(process.argv[2]);const t=JSON.parse(process.argv[3]);"
              "console.log(JSON.stringify(c.map(([m,a,pk])=>t.map(v=>S.expandTokens(v,{zone:process.argv[4],modelsRoot:process.argv[5],homedir:process.argv[6],platform:'mac',vlmPick:pk||undefined,machine:{memGb:m,arch:a},exists:()=>false})))))")
        r = subprocess.run([node, '-e', js, os.path.join(HERE, 'desktop', 'setup_env.js'), json.dumps(machines), json.dumps(toks), HERE, root, self.home], capture_output=True, text=True, env=dict(os.environ))
        self.assertEqual(r.returncode, 0, r.stderr)
        want = [[common.expand_tokens(v, zone=HERE, models_root=root, exists=lambda p: False, vlm_pick=pk or '', vlm_machine={'platform': 'mac', 'arch': a, 'mem_gb': m}) for v in toks] for m, a, pk in machines]
        self.assertEqual(_n(json.loads(r.stdout)), _n(want))
        self.assertIn('Qwen3VL-8B-Instruct-Q4_K_M.gguf', want[0][0]); self.assertEqual(want[0][2], 'qwen3-vl'); self.assertIn('Qwen3VL-4B-Instruct-Q4_K_M.gguf', want[2][0]); self.assertEqual(want[2][2], 'qwen3-vl-4b')
        self.assertIn('Qwen3VL-4B-Instruct-Q4_K_M.gguf', want[3][0])                                    # C 級也給最小的路徑
        self.assertIn('Qwen3VL-4B-Instruct-Q4_K_M.gguf', want[4][0]); self.assertIn('Qwen3VL-8B-Instruct-Q4_K_M.gguf', want[5][0])   # 使用者指定優先
        self.assertEqual(want[0][4], '@vlm/nope')
        cases = [('mac', 'arm64', 16, None), ('mac', 'arm64', 15.7, None), ('mac', 'arm64', 8, None), ('mac', 'arm64', 7.5, None), ('mac', 'arm64', 6, None), ('mac', 'x86_64', 32, None),
                 ('windows', 'x86_64', 32, 8), ('windows', 'x86_64', 16, 6), ('windows', 'x86_64', 32, 4), ('windows', 'x86_64', 32, None), ('windows', 'x86_64', 8, None), ('windows', 'x86_64', 16, 2)]
        js2 = "const S=require(process.argv[1]);console.log(JSON.stringify(JSON.parse(process.argv[2]).map(c=>{const r=S.pickVlm(...c);return [r.tier,r.model_id,r.reason,r.args]})))"
        r = subprocess.run([node, '-e', js2, os.path.join(HERE, 'desktop', 'setup_env.js'), json.dumps(cases)], capture_output=True, text=True); self.assertEqual(r.returncode, 0, r.stderr)
        import model_dl
        self.assertEqual(json.loads(r.stdout), [[(p := model_dl.pick_vlm(*c))['tier'], p['model_id'], p['reason'], p['args']] for c in cases])

    def test_win_backend_parity_with_node(self):
        """C4-8：Windows 顯示卡偵測／後端／退路命令，Node（setup_env.js）與 Python（model_dl.py）逐案一樣。"""
        node = shutil.which('node')
        if not node: self.skipTest('沒有 node')
        import model_dl
        texts = ['Available devices:\n  Vulkan0: NVIDIA GeForce RTX 4060 Ti (16323 MiB, 15341 MiB free)\n', 'Available devices:\n  (none)\n', '',
                 'Available devices:\n  Vulkan0: Intel(R) UHD Graphics 770 (8000 MiB, 7000 MiB free)\n  Vulkan1: AMD Radeon RX 7600 (8176 MiB, 8000 MiB free)\n',
                 'Available devices:\n  Vulkan0: llvmpipe (LLVM 15.0.7, 256 bits) (31000 MiB, 30000 MiB free)\n', 'Available devices:\n  Vulkan0: AMD Radeon(TM) Graphics (512 MiB)\n']
        cmds = ['"C:\\A B\\bundle\\llama\\vulkan\\llama-server.exe" -m "D:\\模型 x\\m.gguf" -ngl 99 -c 4096', '/x/llama/vulkan/llama-server -ngl 99', 'llama-server -m x -ngl 99', 'C:\\x\\llama\\cpu\\llama-server.exe -m x', '']
        js = ("const S=require(process.argv[1]);const a=JSON.parse(process.argv[2]),c=JSON.parse(process.argv[3]);"
              "console.log(JSON.stringify({dev:a.map(t=>{const d=S.parseListDevices(t);return [d,S.pickBackend(d)]}),cpu:c.map(x=>S.cpuCmd(x)),vk:c.map(x=>S.usesVulkan(x))}))")
        r = subprocess.run([node, '-e', js, os.path.join(HERE, 'desktop', 'setup_env.js'), json.dumps(texts), json.dumps(cmds)], capture_output=True, text=True, encoding='utf-8'); self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout); want = [[model_dl.parse_list_devices(t), model_dl.pick_backend(model_dl.parse_list_devices(t))] for t in texts]
        norm = lambda L: [[[{k: v for k, v in d.items()} for d in dv], {k: v for k, v in pk.items()}] for dv, pk in L]
        self.assertEqual(norm(got['dev']), norm(want)); self.assertEqual(got['cpu'], [model_dl.cpu_cmd(x) for x in cmds])
        self.assertEqual(got['vk'], [bool(model_dl.cpu_cmd(x)) for x in cmds])

    def test_win_splitcmd_and_tokens_with_node(self):
        node = shutil.which('node')
        if not node: self.skipTest('沒有 node')
        bd = 'C:\\Program Files\\Atro 中文\\resources\\bundle'
        js = ("const S=require(process.argv[1]);const bd=process.argv[2];const ex=new Set([bd+'\\\\llama\\\\vulkan\\\\llama-server.exe',bd+'\\\\llama\\\\cpu\\\\llama-server.exe']);"
              "const cmd='@bundle/llama/llama-server -ngl 99 --port 8089';const out={};"
              "out.split=[S.splitCmd('\"C:\\\\a b\\\\x.exe\" -m \"D:\\\\模型 x\\\\m.gguf\" -ngl 99 --alias qwen3-vl'),S.splitCmd('cd C:\\\\x && llama-server.exe -m a'),S.splitCmd('a \"b'),S.splitCmd('')];"
              "const t=(g,e)=>S.expandTokens(cmd,{platform:'windows',bundle:bd,gpu:g,exists:p=>(e||ex).has(p)});"
              "out.vk=t({backend:'vulkan',vram_gb:16});out.cpu=t({backend:'cpu',vram_gb:null});out.nogpu=t(null);"
              "out.vkMissing=t({backend:'vulkan'},new Set([bd+'\\\\llama\\\\cpu\\\\llama-server.exe']));out.none=t({backend:'vulkan'},new Set());"
              "console.log(JSON.stringify(out))")
        r = subprocess.run([node, '-e', js, os.path.join(HERE, 'desktop', 'setup_env.js'), bd], capture_output=True, text=True, encoding='utf-8'); self.assertEqual(r.returncode, 0, r.stderr)
        o = json.loads(r.stdout); B = bd + '\\llama\\'
        self.assertEqual(o['split'][0], ['C:\\a b\\x.exe', '-m', 'D:\\模型 x\\m.gguf', '-ngl', '99', '--alias', 'qwen3-vl'])
        self.assertIsNone(o['split'][1]); self.assertIsNone(o['split'][2]); self.assertEqual(o['split'][3], [])
        self.assertEqual(o['vk'], '"%svulkan\\llama-server.exe" -ngl 99 --port 8089' % B)       # 路徑有空白加引號
        self.assertEqual(o['cpu'], '"%scpu\\llama-server.exe" -ngl 99 --port 8089' % B)
        self.assertEqual(o['nogpu'], o['cpu'])                                                    # 還沒偵測＝保守用 CPU
        self.assertEqual(o['vkMissing'], o['cpu'])                                                # 挑到的後端資料夾沒有 → 試另一個
        self.assertEqual(o['none'], 'llama-server -ngl 99 --port 8089')                           # 都沒有（開發模式）→ 交給 PATH

    def test_win_vlm_choice_parity_with_node(self):
        node = shutil.which('node')
        if not node: self.skipTest('沒有 node')
        import model_dl
        cases = [(32, 16, False, False), (32, 6, False, False), (32, 4, False, False), (32, 2, False, False), (16, None, False, False), (8, None, False, False), (32, None, True, False), (32, None, True, True), (32, 16, False, True)]   # (記憶體, 顯存, 純CPU, 一律 Vulkan 失敗改 CPU 但保留顯卡)
        js = ("const S=require(process.argv[1]),fs=require('fs');const mf=JSON.parse(fs.readFileSync(process.argv[2],'utf8')).models;"
              "console.log(JSON.stringify(JSON.parse(process.argv[3]).map(([m,v,cpu,forced])=>{const g=cpu?{backend:'cpu',vram_gb:null}:forced?{backend:'cpu',vram_gb:v,forced:true}:{backend:'vulkan',vram_gb:v};"
              "const c=S.vlmChoice(mf,{platform:'windows',memGb:m,gpu:g});return [c.tier,c.model_id,c.reason,c.alias]})))")
        r = subprocess.run([node, '-e', js, os.path.join(HERE, 'desktop', 'setup_env.js'), os.path.join(HERE, 'core', 'models.json'), json.dumps(cases)], capture_output=True, text=True, encoding='utf-8'); self.assertEqual(r.returncode, 0, r.stderr)
        want = []
        for m, v, cpu, forced in cases:
            c = model_dl.vlm_choice(platform='windows', arch='x86_64', mem_gb=m, vram_gb=None if cpu else v, no_gpu=bool(cpu)); want.append([c['tier'], c['model_id'], c['reason'], c['alias']])
        self.assertEqual(json.loads(r.stdout), want)
        self.assertEqual([w[0] for w in want], ['A', 'B', 'B', 'C', 'B', 'C', 'C', 'C', 'A'])     # 16 GB 顯存＝8B；6／4 GB＝4B；2 GB 顯存＝C；只有內顯 16 GB＝4B、8 GB＝C；純 CPU＝C；Vulkan 失敗改 CPU 但顯卡還在＝分級不變（A）

    def test_vlm_gate_parity_with_node(self):
        node = shutil.which('node')
        if not node: self.skipTest('沒有 node')
        m = os.path.join(self.d, 'a.gguf'); open(m, 'wb').write(b'x' * (1 << 20))
        cmd = 'llama-server -m "%s" --port 1' % m
        js = "const S=require(process.argv[1]);console.log(JSON.stringify([S.vlmGate(process.argv[2],{availGb:0.1}),S.vlmGate(process.argv[2],{availGb:0.2}),S.vlmGate(process.argv[2],{availGb:2}),S.vlmGate('x --port 1',{availGb:0.1})]))"
        r = subprocess.run([node, '-e', js, os.path.join(HERE, 'desktop', 'setup_env.js'), cmd], capture_output=True, text=True); self.assertEqual(r.returncode, 0, r.stderr)
        import model_dl
        js2 = "const S=require(process.argv[1]);const t=require('fs').readFileSync(0,'utf8');console.log(JSON.stringify([S.parseVmStat(t),S.parseMemPressure('System-wide memory free percentage: 64%',16)]))"
        vm = "Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages free: 18002.\nPages inactive: 275449.\nPages speculative: 5000.\nPages purgeable: 12000.\nPages active: 313910.\n"
        r2 = subprocess.run([node, '-e', js2, os.path.join(HERE, 'desktop', 'setup_env.js')], input=vm, capture_output=True, text=True); self.assertEqual(r2.returncode, 0, r2.stderr)
        a, b = json.loads(r2.stdout); self.assertAlmostEqual(a, model_dl.parse_vm_stat(vm), places=6); self.assertAlmostEqual(b, 10.24)
        self.assertEqual(json.loads(r.stdout), [model_dl.gate_for_cmd(cmd, avail_gb=0.1), model_dl.gate_for_cmd(cmd, avail_gb=0.2), model_dl.gate_for_cmd(cmd, avail_gb=2), model_dl.gate_for_cmd('x --port 1', avail_gb=0.1)])


class ProbeCache(unittest.TestCase):
    """winperf：common.probe_cache 依大小＋修改時間沿用；檔變了重算；fn 回 None 不記；跨行程（清掉記憶體快取）也沿用。"""
    def test_probe_cache(self):
        d = tempfile.mkdtemp()
        try:
            f = os.path.join(d, 'a.mp4'); cp = os.path.join(d, 'c', 'probe_cache.json'); open(f, 'wb').write(b'x' * 10); n = []
            fn = lambda p: n.append(p) or os.path.getsize(p)
            self.assertEqual(common.probe_cache(cp, 'k', f, fn), 10); self.assertEqual(common.probe_cache(cp, 'k', f, fn), 10); self.assertEqual(len(n), 1)
            common._PCACHE.clear(); self.assertEqual(common.probe_cache(cp, 'k', f, fn), 10); self.assertEqual(len(n), 1)
            self.assertEqual(common.probe_cache(cp, 'k2', f, fn), 10); self.assertEqual(len(n), 2)
            open(f, 'wb').write(b'x' * 20); self.assertEqual(common.probe_cache(cp, 'k', f, fn), 20); self.assertEqual(len(n), 3)
            m = []; none = lambda p: m.append(p)
            self.assertIsNone(common.probe_cache(cp, 'z', f, none)); self.assertIsNone(common.probe_cache(cp, 'z', f, none)); self.assertEqual(len(m), 2)
            self.assertEqual(common.probe_cache(cp, 'k', os.path.join(d, 'nofile'), lambda p: 'miss'), 'miss')
        finally: shutil.rmtree(d, ignore_errors=True); common._PCACHE.clear()


if __name__ == '__main__':
    unittest.main(verbosity=2)
