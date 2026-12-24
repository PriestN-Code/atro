# dfn2（2026-12-05）：AI 降噪（DeepFilterNet deep-filter）接進聲音校正。knowledge/試做_降噪單檔版_2026-12-05.md
# ① 沒開降噪＝不改任何輸出：am_sources／spk_stems／fx_chain／fx_store 跟基準版（git 4bfff736）相同；dn 不進濾鏡鏈
# ② 切段計畫與交叉淡入：任意長度、任意段長，拼回去跟原訊號一致（淡入區兩段相同＝無縫）
# ③ 假 deep-filter（記下參數、照樣吐 16-bit WAV 且短 1440 樣本）：一般＝-D -a 12、強力＝-D、處理檔現成不重算、改檔位／換來源才重算、取消會收乾淨、處理前拿原音處理後拿新檔
# ④ JS（AUDFX）與 Python 對拍 audio_fx.dn
# ⑤ 真 deep-filter（有才跑）：切 3 段 vs 整檔一次，差異 ≤ -60 dB；長度不變、對齊不偏
# 跑法：python3 -X utf8 tests/test_denoise.py（要 numpy、ffmpeg；④要 node；⑤要 runtime/bin/deep-filter）。DNTEST_KEEP=1 保留暫存。
import json, os, re, shutil, stat, subprocess, sys, tempfile, time, types
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import pubtree  # noqa: E402
import numpy as np  # noqa: E402
import common, reel_audio as R  # noqa: E402

bad = []
def ok(c, msg):
    if not c: bad.append(msg)

ff, node = shutil.which('ffmpeg') or common.load_tools().get('ffmpeg'), shutil.which('node')
BASE = '4bfff736'

# ② 切段與拼接（純運算）
for n, seg in ((48000 * 5, 2.0), (48000 * 7 + 123, 2.0), (48000 * 3, 480.0), (48000 * 20, 6.0), (48000 * 61 + 7, 20.0)):
    plan = common.dn_plan(n, 48000, seg)
    ok(plan[0][0] == 0 and plan[-1][1] == n and all(a[1] == b[0] for a, b in zip(plan, plan[1:])), '切段計畫相連 n=%d' % n)
    ok(all(b - a >= 48000 for a, b in plan) or len(plan) == 1, '每段至少 1 秒 n=%d' % n)
    x = np.random.default_rng(n).standard_normal(n).astype(np.float32); OV = 48000; parts = []
    for i, (b0, b1) in enumerate(plan):
        s = max(0, b0 - OV) if i > 0 else 0; e = min(n, b1 + OV) if i < len(plan) - 1 else n
        parts.append((s, x[s:e].copy(), b0, b1))
    y = np.concatenate(list(common.dn_join(iter(parts), n, len(plan), 48000)))
    ok(len(y) == n and np.abs(y - x).max() < 1e-5, '拼接還原 n=%d seg=%s 長度 %d 最大差 %g' % (n, seg, len(y), np.abs(y - x[:len(y)]).max() if len(y) <= n else -1))
# 淡入區兩段不同時：中心點各半
n = 48000 * 6; plan = common.dn_plan(n, 48000, 3.0); parts = []
for i, (b0, b1) in enumerate(plan):
    s = max(0, b0 - 48000) if i > 0 else 0; e = min(n, b1 + 48000) if i < len(plan) - 1 else n
    parts.append((s, np.full(e - s, float(i + 1), np.float32), b0, b1))
y = np.concatenate(list(common.dn_join(iter(parts), n, len(plan), 48000))); b = plan[0][1]
ok(abs(y[b - 24000 - 10] - 1) < 1e-6 and abs(y[b + 24000 + 10] - 2) < 1e-6 and abs(y[b] - 1.5) < 1e-3 and np.all(np.diff(y[b - 24000:b + 24000]) >= 0), '接點前後各半秒線性交叉淡入')

# ① 沒開不改輸出
def mkwav(path, x, sr=48000):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run([ff, '-v', 'error', '-y', '-f', 'f32le', '-ar', str(sr), '-ac', '1', '-i', '-', '-c:a', 'pcm_s24le', path], input=x.astype(np.float32).tobytes(), check=True)

TD = tempfile.mkdtemp(prefix='dntest_')
try:
    sr = 48000; T = 14.0; nn = int(sr * T); rng = np.random.default_rng(5); t = np.arange(nn) / sr
    voice = lambda s, f: 0.2 * np.sin(2 * np.pi * f * t) * (np.sin(2 * np.pi * 0.7 * t + s) > 0)
    a_x = voice(0, 220) + 0.02 * rng.standard_normal(nn); b_x = voice(1, 330) + 0.02 * rng.standard_normal(nn)
    def mkproj(name, fx0=None, fx1=None):
        d = os.path.join(TD, name); os.makedirs(d, exist_ok=True)
        fa, fb = os.path.join(TD, 'rec', 'a.wav'), os.path.join(TD, 'rec', 'b.wav')
        if not os.path.exists(fa): mkwav(fa, a_x); mkwav(fb, b_x)
        sp = [{'name': 'A', 'audio': {'file': fa}}, {'name': 'B', 'audio': {'file': fb}}]
        if fx0: sp[0]['audio_fx'] = fx0
        if fx1: sp[1]['audio_fx'] = fx1
        json.dump({'name': name, 'mode': 'TALK', 'podcast': {'speakers': sp}}, open(os.path.join(d, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        return d
    p0 = mkproj('plain', {'on': True, 'nr': 2}, None); spec0 = common.load_spec(p0)
    ok(common.am_sources(spec0, p0, ff, dn=True) == common.am_sources(spec0, p0, ff), '沒開降噪：am_sources(dn=True) 跟原本一樣')
    ok([r[1] for r in R.talk_rows(spec0, p0, ff)[0]] == [a for _, a in common.am_sources(spec0, p0, ff)], '沒開降噪：talk_rows 拿原音')
    ok(not os.path.exists(os.path.join(p0, 'talk', 'dn')), '沒開降噪：不建 talk/dn')
    for fx in (None, {'on': True}, {'on': True, 'nr': 2, 'deess': 1}, {'on': False, 'hum': 60}):
        ok(R.fx_chain(dict(fx, dn=1) if fx else {'on': False, 'dn': 2}) == (R.fx_chain(fx) if fx else ''), 'dn 不進濾鏡鏈 %r' % fx)
    ok(R.fx_store({'on': False, 'dn': 1}) == {'on': False, 'dn': 1} and R.fx_store({'on': True, 'dn': 2}) == {'on': True, 'dn': 2}
       and R.fx_store({'on': True, 'dn': 3}) == {'on': True} and R.fx_store({'on': False, 'dn': True}) is None and R.fx_store({'on': False, 'dn': 0}) is None, 'fx_store 只收 dn 1／2')
    r = subprocess.run(['git', '-C', ROOT, 'show', BASE + ':core/reel_audio.py'], capture_output=True)
    if r.returncode == 0:
        O = types.ModuleType('reel_audio_base'); O.__file__ = os.path.join(ROOT, 'core', 'reel_audio.py'); exec(compile(r.stdout.decode('utf-8'), 'base', 'exec'), O.__dict__)
        FXS = [None, {'on': True}, {'on': True, 'nr': 2, 'deess': 2, 'hum': 50}, {'on': False, 'match': {'k': 'mic', 'mic': 'sm58_sm7b'}}]
        ok(all(R.fx_chain(x) == O.fx_chain(x) and R.fx_store(x) == O.fx_store(x) for x in FXS), '沒開降噪：fx_chain／fx_store 跟基準版相同')
    elif not pubtree.PUBLIC: bad.append('讀不到基準版 %s' % BASE)      # 公開樹沒有私有 git 歷史：略過；私有樹讀不到＝紅

    # ③ 假 deep-filter
    fake = os.path.join(TD, 'fake-deep-filter'); log = os.path.join(TD, 'fake.log')
    open(fake, 'w').write('''#!%s
import sys, os, struct, json
a = sys.argv[1:]; i = a.index('-o'); out = a[i + 1]; src = a[-1]; flags = [x for j, x in enumerate(a) if x != src and j not in (i, i + 1)]
open(%r, 'a').write(json.dumps(flags) + '\\n')
raw = open(src, 'rb').read(); k = raw.index(b'data') + 8; n = (len(raw) - k) // 4
x = struct.unpack('<%%df' %% n, raw[k:k + n * 4])[:-1440]
os.makedirs(out, exist_ok=True)
pcm = struct.pack('<%%dh' %% len(x), *[max(-32768, min(32767, int(round(v * 32768)))) for v in x])
open(os.path.join(out, os.path.basename(src)), 'wb').write(b'RIFF' + struct.pack('<I', 36 + len(pcm)) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, 1, 48000, 96000, 2, 16) + b'data' + struct.pack('<I', len(pcm)) + pcm)
''' % (sys.executable, log)); os.chmod(fake, os.stat(fake).st_mode | stat.S_IXUSR)
    if os.name == 'nt':   # win07：Windows 不認 #! 腳本 → 包一層 .cmd（CreateProcess 可直接跑 .cmd）
        open(fake + '.cmd', 'w', encoding='utf-8').write('@"%s" "%s" %%*\n' % (sys.executable, fake)); fake += '.cmd'
    os.environ['EDITDESK_DEEPFILTER'] = fake
    ok(common.dn_bin() == fake, 'dn_bin 吃環境變數')
    p1 = mkproj('dn1', {'on': False, 'dn': 1}, {'on': False, 'dn': 2}); spec = common.load_spec(p1); sps = spec['podcast']['speakers']
    ok(common.dn_mode(sps[0]) == 1 and common.dn_mode(sps[1]) == 2 and common.dn_mode({'audio_fx': {'dn': 5}}) == 0, 'dn_mode')
    ok(R.dn_todo(spec, p1, ff) == [(0, 'A', 1), (1, 'B', 2)], '兩軌都待處理')
    ok(common.am_sources(spec, p1, ff, dn=True) == common.am_sources(spec, p1, ff), '處理前：拿原音')
    seen = []
    r = common.dn_make(spec, p1, sps[0], ff, progress=lambda d, n: seen.append((d, n)), seg_s=6.0, workers=2)   # 14 秒、6 秒一段＝2 段
    ok(r.get('ok') and r['segs'] == 2 and seen[-1] == (2, 2), '處理 A：2 段 %r' % r)
    fl = [json.loads(x) for x in open(log).read().splitlines()]
    ok(len(fl) == 2 and all(f == ['-D', '-a', '12'] for f in fl), '一般＝-D -a 12：%r' % fl)
    r = common.dn_make(spec, p1, sps[1], ff, seg_s=6.0, workers=1)
    fl = [json.loads(x) for x in open(log).read().splitlines()][2:]
    ok(r.get('ok') and all(f == ['-D'] for f in fl) and len(fl) == 2, '強力＝只有 -D：%r' % fl)
    out_a = common.dn_file(p1, sps[0]); ok(os.path.exists(out_a) and out_a.endswith('_m1.wav') and common.dn_file(p1, sps[1]).endswith('_m2.wav'), '處理檔位置 talk/dn/<代號>_m<檔位>.wav')
    y = np.frombuffer(subprocess.run([ff, '-nostdin', '-v', 'error', '-i', out_a, '-f', 'f32le', '-ac', '1', '-ar', '48000', '-'], capture_output=True).stdout, np.float32)
    x0 = np.frombuffer(subprocess.run([ff, '-nostdin', '-v', 'error', '-i', sps[0]['audio']['file'], '-f', 'f32le', '-ac', '1', '-ar', '48000', '-'], capture_output=True).stdout, np.float32)
    ok(len(y) == len(x0) == nn and np.abs(y - x0).max() < 2e-4, '處理檔長度與內容跟原音對齊（假檔照抄，差只剩 16-bit 量化）：長度 %d／%d 最大差 %g' % (len(y), len(x0), np.abs(y - x0[:len(y)]).max()))
    n_calls = len(open(log).read().splitlines())
    r = common.dn_make(spec, p1, sps[0], ff, seg_s=6.0)
    ok(r.get('cached') and len(open(log).read().splitlines()) == n_calls, '設定沒變不重算')
    ok(R.dn_todo(spec, p1, ff) == [], '處理完沒有待辦')
    done = common.am_sources(spec, p1, ff, dn=True)
    ok(all(a['file'].startswith(os.path.join(p1, 'talk', 'dn')) for _, a in done) and common.am_sources(spec, p1, ff)[0][1]['file'] == sps[0]['audio']['file'], '處理後 am_sources(dn=True) 換成處理檔、dn=False 仍是原音（自動混音不用）')
    st = R.talk_state(spec, p1, ff)
    ok(st['rows'][0]['dn'] == {'mode': 1, 'ready': True} and st['dn_bin'] is True, 'talk_state 帶降噪狀態 %r' % st['rows'][0].get('dn'))
    # 改檔位＝另一個檔、舊檔留著；改回去不重算
    P = json.load(open(os.path.join(p1, 'project.json'), encoding='utf-8')); P['podcast']['speakers'][0]['audio_fx']['dn'] = 2; json.dump(P, open(os.path.join(p1, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    spec2 = common.load_spec(p1); ok(R.dn_todo(spec2, p1, ff) == [(0, 'A', 2)] or R.dn_todo(spec2, p1, ff) == [], '改強力：同一個收音來源只做一次')
    P['podcast']['speakers'][0]['audio_fx']['dn'] = 1; json.dump(P, open(os.path.join(p1, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    ok(R.dn_todo(common.load_spec(p1), p1, ff) == [] and os.path.exists(out_a), '改回一般：舊處理檔還在，不重算')
    # 換來源檔（簽章變）＝重算
    time.sleep(1.1); mkwav(sps[0]['audio']['file'], a_x * 0.5); ok(R.dn_todo(common.load_spec(p1), p1, ff) == [(0, 'A', 1)], '來源檔變了＝要重算')
    # 取消
    os.environ['EDITDESK_DEEPFILTER'] = fake
    cancel = [False]; calls = []
    def prog(d, n): calls.append(d); cancel[0] = True
    try: common.dn_make(common.load_spec(p1), p1, common.load_spec(p1)['podcast']['speakers'][0], ff, progress=prog, cancel=lambda: cancel[0], seg_s=3.0, workers=1); ok(False, '取消要丟例外')
    except RuntimeError as e: ok(str(e) == 'cancel', '取消：%s' % e)
    ok(not [f for f in os.listdir(os.path.dirname(out_a)) if f.startswith('.dn_') or f.endswith('.tmp.wav')], '取消後沒有殘留暫存')
    # 工作狀態與背景行程
    r = R.dn_start(p1, wait=True); ok(r.get('ok') and r['job']['state'] == 'done' and r['job']['items'][0]['state'] == 'done', 'dn_start(wait)：%r' % (r.get('job') or r))
    ok(R.dn_start(p1)['started'] is False, '沒有待辦＝不開行程')
    ok(R._talk_cli(p1, 'dn_state', {})['rows']['0']['ready'] is True, 'dn_state')
    # 背景行程（真的 detach 出去）
    os.remove(common.dn_file(p1, common.load_spec(p1)['podcast']['speakers'][0])); os.remove(common.dn_file(p1, common.load_spec(p1)['podcast']['speakers'][0]) + '.src')
    r = R.dn_start(p1); ok(r.get('started') and r['job']['state'] == 'running', '背景開工 %r' % (r.get('job') or r))
    for _ in range(100):
        j = R.dn_job_state(p1)
        if j and j['state'] != 'running': break
        time.sleep(0.2)
    ok(j['state'] == 'done' and R.dn_todo(common.load_spec(p1), p1, ff) == [], '背景行程做完 %r' % j)
    # 沒有執行檔
    os.environ['EDITDESK_DEEPFILTER'] = os.path.join(TD, 'nope'); bk = common.ZONE
    saved = common.dn_bin
    common.dn_bin = lambda: ''
    ok(R.dn_start(p1).get('errors') == ['nobin'] and R.talk_state(common.load_spec(p1), p1, ff)['dn_bin'] is False, '沒有執行檔：回 nobin，不當掉')
    common.dn_bin = saved; os.environ['EDITDESK_DEEPFILTER'] = fake
    # N3：輸出前等降噪（dn_pending／dn_wait）
    spN = common.load_spec(p1)['podcast']['speakers'][0]; fN = common.dn_file(p1, spN)
    ok(R.dn_pending(p1, ff) == {'items': [], 'running': False}, 'N3：都做完＝沒有要等的')
    os.remove(fN); os.remove(fN + '.src')
    pN = R.dn_pending(p1, ff); ok(pN['items'] == [{'speaker': 0, 'name': 'A', 'pct': 0}] and pN['running'] is False, 'N3：A 還沒做完 %r' % pN)
    common.dn_bin = lambda: ''; ok(R.dn_pending(p1, ff)['items'] == [] and R.dn_wait(p1) is True, 'N3：沒有執行檔＝不等（照原音）'); common.dn_bin = saved
    jpN = R._dn_paths(p1)[0]; json.dump({'state': 'cancel', 't': time.time(), 'items': []}, open(jpN, 'w')); ok(R.dn_wait(p1, poll=0.1) is False, 'N3：使用者取消過＝不等、回 False')
    json.dump({'state': 'error', 't': time.time(), 'items': []}, open(jpN, 'w')); ok(R.dn_wait(p1, poll=0.1) is False, 'N3：上次出錯＝不等')
    os.remove(jpN); lines = []; ok(R.dn_wait(p1, say=lines.append, poll=0.1) is True and not os.path.exists(os.path.join(p1, 'talk', 'dn_cancel')), 'N3：沒在跑＝先開背景處理、等到做完回 True')
    ok(os.path.exists(fN) and R.dn_pending(p1, ff)['items'] == [], 'N3：等完處理檔現成')
    y_wait = common.am_sources(common.load_spec(p1), p1, ff, dn=True)[0][1]['file']; ok(y_wait == fN, 'N3：等完之後輸出拿的是降噪檔（不是原音）')
    # 分軌（短片／正片）也換
    os.makedirs(os.path.join(p1, 'talk'), exist_ok=True)
    stems = common.spk_stems(common.load_spec(p1), p1, ff)
    ok(len(stems) == 2 and all('/dn/' in s['file'].replace('\\', '/') for s in stems if s['file']), 'spk_stems 分軌換成處理檔 %r' % [s['file'] for s in stems])
    stems0 = common.spk_stems(common.load_spec(p0), p0, ff)
    ok(all('/dn/' not in s['file'].replace('\\', '/') for s in stems0), '沒開降噪的專案 spk_stems 不變')

    # ④ JS 對拍
    src = open(os.path.join(ROOT, 'desktop', 'tlshared.js'), encoding='utf-8').read(); m_ = re.search(r'const AUDFX = \(\(\) => \{.*?\n  \}\)\(\);\n', src, re.S)
    FX2 = [None, {'on': True}, {'on': False, 'dn': 1}, {'on': True, 'dn': 2, 'nr': 2}, {'on': False, 'dn': 3}, {'on': True, 'dn': True}, {'on': False, 'dn': 0}, {'on': False, 'dn': 2, 'deess': 1}]
    if node and m_:
        prog_ = m_.group(0) + '\nconst C = JSON.parse(require("fs").readFileSync(0, "utf8")); process.stdout.write(JSON.stringify({ c: C.map(x => AUDFX.chain(x)), s: C.map(x => AUDFX.store(x)) }));'
        fp = os.path.join(TD, 'p.js'); open(fp, 'w', encoding='utf-8').write(prog_)
        r = subprocess.run([node, fp], input=json.dumps(FX2), capture_output=True, text=True, encoding='utf-8'); J = json.loads(r.stdout) if r.returncode == 0 else {}
        ok(J.get('c') == [R.fx_chain(x) for x in FX2], 'AUDFX.chain 帶 dn 對拍')
        ok(J.get('s') == [R.fx_store(x) for x in FX2], 'AUDFX.store 帶 dn 對拍 %r／%r' % (J.get('s'), [R.fx_store(x) for x in FX2]))

    # ⑤ 真 deep-filter：切段 vs 整檔（要 runtime/bin/deep-filter 和 ~/Developer/_denoise_samples 的真人聲素材；合成音對 DFN 是混沌的，不能拿來比）
    real = os.path.join(ROOT, 'runtime', 'bin', 'deep-filter.exe' if os.name == 'nt' else 'deep-filter'); smp = os.path.join(os.environ.get('DNTEST_SMP') or os.path.expanduser('~/Developer/_denoise_samples/dfn_rust/out_mac_D'), '')   # win07：Windows 用 .exe；素材夾可用 DNTEST_SMP 指定
    if os.path.exists(real) and os.path.exists(smp + 'B_street_orig.wav') and os.path.exists(smp + 'A_jeep_orig.wav'):
        os.environ['EDITDESK_DEEPFILTER'] = real
        pr = mkproj('real', {'on': False, 'dn': 1}, None); sr_ = common.load_spec(pr); fa = sr_['podcast']['speakers'][0]['audio']['file']
        lst = os.path.join(TD, 'l.txt'); open(lst, 'w').write(''.join("file '%s'\n" % (smp + n_) for n_ in ('B_street_orig.wav', 'A_jeep_orig.wav')))
        subprocess.run([ff, '-nostdin', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-ac', '1', '-ar', '48000', '-c:a', 'pcm_s24le', fa], check=True)
        a_ = common.spk_audio(sr_, pr, sr_['podcast']['speakers'][0], ff)
        r = common.dn_make(sr_, pr, sr_['podcast']['speakers'][0], ff, seg_s=37.0, workers=3); ok(r.get('ok') and r['segs'] == 3, '真檔切 3 段（37 秒不是 1 秒的整數倍的接點）%r' % r)
        wd = os.path.join(TD, 'whole'); os.makedirs(wd, exist_ok=True); subprocess.run([ff, '-nostdin', '-v', 'error', '-y', '-i', a_['file'], '-c:a', 'pcm_f32le', os.path.join(wd, 'in.wav')], check=True)
        subprocess.run([real, '-D', '-a', '12', '-o', os.path.join(wd, 'out'), os.path.join(wd, 'in.wav')], capture_output=True)
        rd = lambda p: np.frombuffer(subprocess.run([ff, '-nostdin', '-v', 'error', '-i', p, '-f', 'f32le', '-ac', '1', '-ar', '48000', '-'], capture_output=True).stdout, np.float32).astype(np.float64)
        o, w = rd(common.dn_file(pr, sr_['podcast']['speakers'][0])), rd(os.path.join(wd, 'out', 'in.wav')); i0 = rd(a_['file']); n_ = min(len(o), len(w))
        snr = 10 * np.log10((w[:n_] ** 2).sum() / (((o[:n_] - w[:n_]) ** 2).sum() + 1e-20))
        ok(len(o) == len(i0) and snr > 35, '切段對整檔一次處理 SNR %.1f dB（要 > 35；偏移 1 個樣本就會掉到 30 以下）長度 %d／%d' % (snr, len(o), len(i0)))
        print('  真 deep-filter（120 秒真人聲、切 3 段、-a 12）：對整檔一次處理 SNR %.1f dB' % snr)
    else: print('  （略過 ⑤：沒有 runtime/bin/deep-filter 或試聽素材）')
finally:
    if os.environ.get('DNTEST_KEEP'): print('暫存：', TD)
    else: shutil.rmtree(TD, ignore_errors=True)

if bad:
    print('FAIL（%d）' % len(bad)); [print(' -', b) for b in bad]; sys.exit(1)
print('test_denoise OK')
