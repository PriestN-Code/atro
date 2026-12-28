#!/usr/bin/env python3
"""K2（Windows 版）公開版內容檢查：k2_check.sh 的 Windows 對應。唯讀（安裝檔解到暫存夾、跑完刪）。
用法：python -I tools/release/k2_check_win.py <Atro-*-win-x64.exe（NSIS 安裝檔） | 已解開／已安裝的資料夾（含 resources\\）> [--seven-zip 7za.exe] [--keep]
結束碼：0＝全過（可有警告）、1＝有 FAIL、2＝用法／解壓錯誤
項目：
 [1] manifest.json 排除清單（保密模組、內部 knowledge、include_only 白名單…）0 檔；內容掃描（作者／私人信箱／個人路徑／保密原始碼／作者帳號與信箱字串／開發機使用者目錄與工作區路徑）0 筆，含 app.asar 內每個檔
     圖片／影音的中繼資料（作者、版權、機身／鏡頭序號、GPS）0 筆：看檔案內容，含 app.asar 與第三方套件；上游作者名要逐檔列在 manifest scan.media_allow
     使用者目錄、/home、AppData/Local/Temp、scratchpad 路徑 0 筆：全部二進位檔（含第三方）＋自家文字檔，單位元組與 UTF-16LE 都查；上游建置路徑與範例文字逐檔、逐字串列在 manifest scan.path_allow
 [2] 沒有 IPA 字型與下載制字型
 [3] LICENSE（GPLv3）／LICENSING.md／THIRD_PARTY_NOTICES.md／PRIVACY 說明／licenses／atro-alg 條款 必須存在
 [4] atro-alg.exe 不含建置機路徑（磁碟代號路徑、使用者家目錄、.cargo／.rustup、registry\\src、PDB 路徑）
 [5] 不附 cudnn*.dll、cublas*.dll（NVIDIA 專有元件）、libdvdcss／libdvdread／libdvdnav（獨立 DLL 或靜態連結都算）；播放器與 ffmpeg 五個檔必須存在；安裝程式授權頁用的專有元件條款有跟著裝
"""
import json, os, re, shutil, struct, subprocess, sys, tempfile
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
TOOL = os.path.join(ROOT, 'tools', 'public_export')
MANIFEST = os.path.join(TOOL, 'manifest.json')
NAMES = os.path.join(TOOL, 'names.json')

def find_7z(arg):
    cands = [arg] if arg else []
    cands += [shutil.which('7z'), shutil.which('7za'), r'C:\Program Files\7-Zip\7z.exe']
    for base in (os.path.join(ROOT, 'desktop', 'node_modules'),):
        cands.append(os.path.join(base, '7zip-bin', 'win', 'x64', '7za.exe'))
    cache = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'electron-builder', 'Cache', '7zip@1.0.0')
    if os.path.isdir(cache):
        for d, _, fs in os.walk(cache):
            if '7za.exe' in fs: cands.append(os.path.join(d, '7za.exe'))
    for c in cands:
        if c and os.path.isfile(c): return c
    return None

def main():
    args = sys.argv[1:]; seven = None; keep = False; inp = None
    while args:
        a = args.pop(0)
        if a == '--seven-zip': seven = args.pop(0)
        elif a == '--keep': keep = True
        elif a in ('-h', '--help'): print(__doc__); return 0
        else: inp = a
    if not inp or not os.path.exists(inp): print(__doc__); return 2
    for need_f in (MANIFEST, NAMES):
        if not os.path.isfile(need_f): print('找不到 %s（要在私有倉庫跑）' % need_f); return 2
    inp = os.path.abspath(inp)
    tmp = None
    if os.path.isfile(inp):
        z = find_7z(seven)
        if not z: print('找不到 7z／7za（用 --seven-zip 指定）'); return 2
        tmp = tempfile.mkdtemp(prefix='k2win.', dir=os.environ.get('K2_TMP') or None)
        r = subprocess.run([z, 'x', '-y', '-o' + tmp, inp, '-bso0', '-bsp0'])
        if r.returncode != 0: print('安裝檔解不開（7z 結束碼 %d）' % r.returncode); shutil.rmtree(tmp, True); return 2
        top = tmp
    else:
        top = inp
    try:
        return run(inp, top)
    finally:
        if tmp and not keep: shutil.rmtree(tmp, ignore_errors=True)
        elif tmp: print('（解開的檔案保留在 %s）' % tmp)

def run(inp, top):
    sys.path.insert(0, TOOL)
    import export
    res = os.path.join(top, 'resources')
    if not os.path.isdir(res):
        print('找不到 resources\\（這不是 Windows 安裝檔解開後的樣子）：%s' % top); return 2
    ws = os.path.join(res, 'workspace')
    man = json.load(open(MANIFEST, encoding='utf-8'))
    conf = man['confidential_modules']
    NF = NW = NP = 0
    def P(m):
        nonlocal NP; NP += 1; print('  ✓ ' + m)
    def W(m):
        nonlocal NW; NW += 1; print('  △ 警告：' + m)
    def F(m):
        nonlocal NF; NF += 1; print('  ✗ 失敗：' + m)
    print('K2 Windows 公開版內容檢查：%s' % os.path.basename(inp))

    print('[1] 沒有保密檔／內容乾淨（manifest.json 全部排除規則＋include_only＋內容掃描，含 app.asar）')
    rules = [(export.glob_re(export.expand(e['glob'], man)), e['cat'] + '／' + e['glob']) for e in man['exclude']]
    only = [(o['prefix'], [export.glob_re(a) for a in o['allow']]) for o in man.get('include_only', [])]
    # 內容規則：manifest scan.deny 中「作者／私人信箱／個人路徑／保密原始碼」類 ＋ 本檢查額外的硬規則
    deny = []
    for e in man.get('scan', {}).get('deny', []):
        n = e['name']
        if 'regex' in e and any(k in n for k in ('私人信箱', '家目錄', '個人路徑', '保密原始碼')):
            deny.append((re.compile(e['regex']), n, e.get('allow_paths', [])))
    # 私人字串只放在不公開的 names.json（strict、dev_user），本檔會進公開樹，不寫、也不拆開寫；讀不到名單不能算通過
    priv = json.load(open(NAMES, encoding='utf-8')); _u = re.escape(priv['dev_user'])
    if not priv['strict'] or not _u: raise ValueError('names.json 的 strict／dev_user 是空的')
    strict = [(re.compile((x['find'] if x.get('regex') else re.escape(x['find'])).encode(), 0 if x.get('case') else re.I), x['name']) for x in priv['strict']] + [
              (re.compile(rb'[A-Za-z]:[\\/]+Users[\\/]+' + _u.encode(), re.I), '開發機使用者目錄')]
    # 12/15 補洞：自家檔（resources/workspace 與 app.asar 內非 node_modules）再套 manifest 全部 deny 規則＋names.json 真人名單（含「作者」）；第三方與授權檔排除（export.THIRD_PARTY_RX）
    allow_g, deny_all = export.compile_deny(man)
    def own(repo_rel, data, show):
        for name, _f, ln, mt in export.packaged_hits(repo_rel, data, allow_g, deny_all): add('內容含 ' + name, '%s:%d「%s」' % (show, ln, export.shown(name, mt)[:30]))
    mod_re = re.compile(r'(?:^|/)core/(?:__pycache__/)?(%s)(?:\.[\w-]+)?\.(?:py|pyc|pyo)$' % '|'.join(map(re.escape, conf)))
    hits = {}; warns = {}
    def add(cat, p): hits.setdefault(cat, set()).add(p)
    BIN_EXT = ('.exe', '.dll', '.pyd', '.node', '.so', '.dylib', '.pak', '.bin', '.dat', '.onnx', '.task', '.png', '.jpg', '.jpeg', '.ttf', '.otf', '.ttc', '.woff', '.woff2', '.mp4', '.wav', '.gz', '.zip', '.7z')
    media = {}; paths = {}; nmedia = 0
    def content(b, rel):
        nonlocal nmedia
        h = export.media_ok(rel.replace('!', '/'), b, man); nmedia += os.path.splitext(rel)[1].lower() in export.MEDIA_EXT
        if h: media[rel] = h
        h = export.path_leaks(rel.replace('!', '/'), b, man, text=rel.startswith('resources/workspace/') or ('app.asar!' in rel and '!node_modules/' not in rel))
        if h: paths[rel] = h
        for rx, name in strict:
            if rx.search(b): add('內容含 ' + name, rel)
        if rel.startswith('resources/bundle/'): return   # 第三方（可攜 Python／ffmpeg）：只套上面的硬規則，不套個人路徑／保密原始碼樣式（會誤報第三方套件）
        if rel.lower().endswith(BIN_EXT) or b'\0' in b[:8192]:
            for rx, name, _a in deny:
                if '個人路徑' in name or '家目錄' in name:
                    if rx.search(b.decode('latin-1')): warns.setdefault('二進位檔帶路徑（' + name + '）', set()).add(rel)
            return
        s = b.decode('utf-8', 'replace')       # 文字檔照 manifest 的 str 規則掃（bytes 模式 \b 對中文不成立，會誤報 allow 清單內的示範名）
        for rx, name, allow in deny:
            if any(rel.endswith(a) for a in allow): continue
            if rx.search(s): add('內容含 ' + name, rel)
    def full_check(rr, show):
        for rx, cat in rules:
            if rx.match(rr):
                if cat.startswith('下載制大檔'): return   # 全包版照內附；IPA 另在 [2] 擋
                add(cat, show); return
        for pre, allow in only:
            if rr.startswith(pre) and not any(a.match(rr) for a in allow):
                add('不在公開白名單（include_only ' + pre + '）', show); return
    def repo_path(rel):
        if rel.startswith('workspace/'): return rel[len('workspace/'):]
        if rel.startswith('fonts/') or rel.startswith('models/'): return 'runtime/' + rel
        return None
    nfiles = 0
    for d, ds, fs in os.walk(top):
        if '.git' in ds: add('打包內有 .git 資料夾', os.path.relpath(os.path.join(d, '.git'), top))
        ds[:] = [x for x in ds if x != '.git']
        for f in fs:
            p = os.path.join(d, f); nfiles += 1
            rel = os.path.relpath(p, top).replace(os.sep, '/')
            if mod_re.search(rel): add('保密模組', rel)
            rr = repo_path(os.path.relpath(p, res).replace(os.sep, '/')) if p.startswith(res + os.sep) else None
            if rr: full_check(rr, rel)
            if os.path.islink(p): continue
            try: sz = os.path.getsize(p)
            except OSError: continue
            if f.endswith('.asar'): scan_asar(p, rel, content, add, mod_re, conf, full_check, own); continue
            if sz > 600 * 1024 * 1024: W('略過內容掃描（>600MB）：' + rel); continue
            with open(p, 'rb') as fh: _b = fh.read()
            content(_b, rel)
            if p.startswith(ws + os.sep): own(os.path.relpath(p, ws).replace(os.sep, '/'), _b, rel)
    for cat, ps in hits.items():
        ps = sorted(ps); F('%s %d 檔：%s%s' % (cat, len(ps), ' '.join(ps[:20]), ' …' if len(ps) > 20 else ''))
    for p, h in sorted(media.items()): F('中繼資料：%s（%s）' % (p, '、'.join(export.mask_meta(k, v) for k, v in h)))
    if not media: P('圖片／影音 %d 個：中繼資料沒有作者、版權、序號、GPS' % nmedia)
    for p, h in sorted(paths.items()): F('帶使用者目錄／暫存路徑：%s（%d 個字串：%s）' % (p, len(h), '、'.join(export.mask_path(x)[:90] for x in h[:3])))
    if not paths: P('二進位檔與自家檔沒有使用者目錄／暫存路徑（單位元組與 UTF-16；上游建置機路徑逐條列在 manifest scan.path_allow）')
    for cat, ps in warns.items(): W('%s %d 檔：%s' % (cat, len(ps), ' '.join(sorted(ps)[:8])))
    if not hits: P('掃了 %d 個檔：沒有排除清單內的檔、內容掃描 0 筆（含 app.asar 內容）' % nfiles)

    print('[2] 字型：IPA（新晰黑、新致宋）與下載制（文楷細）不得內附')
    ipa = []; light = []; nfont = 0
    for d, _, fs in os.walk(top):
        for f in fs:
            if f.lower().endswith(('.ttf', '.otf', '.ttc', '.woff', '.woff2')):
                nfont += 1; rel = os.path.relpath(os.path.join(d, f), top)
                if re.search(r'neo[-_ ]?(xi[-_ ]?hei|zhi[-_ ]?song)', rel, re.I): ipa.append(rel)
                if re.search(r'wenkai[-_ ]?tc[-_ ]?light', rel, re.I): light.append(rel)
    P('沒有 IPA 字型（掃了 %d 個字型檔）' % nfont) if not ipa else F('內附 IPA 字型：' + ' '.join(ipa))
    P('沒有下載制的文楷細') if not light else F('內附下載制字型：' + ' '.join(light))

    print('[3] 授權／隱私／第三方聲明（必須存在）')
    def need(path, name, hint=''):
        P('有 ' + name) if os.path.isfile(path) and os.path.getsize(path) > 0 else F('缺 %s%s' % (name, hint))
    need(os.path.join(res, 'THIRD_PARTY_NOTICES.md'), 'resources\\THIRD_PARTY_NOTICES.md')
    if any(os.path.isfile(os.path.join(x, n)) and os.path.getsize(os.path.join(x, n)) > 0 for x, n in ((res, 'PRIVACY.md'), (ws, 'PRIVACY.md'), (os.path.join(ws, 'knowledge'), 'privacy.md'))): P('有隱私說明')
    else: F('缺隱私說明')
    lic = os.path.join(res, 'LICENSE')
    if os.path.isfile(lic) and b'GNU GENERAL PUBLIC LICENSE' in open(lic, 'rb').read() and b'Version 3' in open(lic, 'rb').read(): P('有 Atro 本身的 GPLv3 全文（resources\\LICENSE）')
    else: F('缺 resources\\LICENSE（Atro 的 GPLv3 全文）：要從公開匯出樹打包（tools\\release\\pubpack_win.ps1）')
    need(os.path.join(res, 'LICENSING.md'), 'resources\\LICENSING.md', '（授權總說明；要從公開匯出樹打包）')
    alg = os.path.join(res, 'alg', 'atro-alg.exe')
    for fp, nm in ((alg, 'resources\\alg\\atro-alg.exe'), (os.path.join(ws, 'runtime', 'bin', 'deep-filter.exe'), 'resources\\workspace\\runtime\\bin\\deep-filter.exe（降噪）')):
        P('有 ' + nm) if os.path.isfile(fp) and os.path.getsize(fp) > 1000000 else F('缺 %s（必須內附；材料夾漏了就會缺）' % nm)
    if os.path.isfile(alg): need(os.path.join(res, 'alg', 'LICENSE-atro-alg'), 'resources\\alg\\LICENSE-atro-alg', '（atro-alg 條款要在執行檔旁）')
    nl = sum(len(fs) for _, _, fs in os.walk(os.path.join(res, 'licenses')))
    P('第三方授權全文 %d 檔' % nl) if nl else F('沒有第三方授權全文資料夾（resources\\licenses）')

    print('[4] atro-alg.exe 沒有建置機路徑')
    if not os.path.isfile(alg): W('沒有 resources\\alg\\atro-alg.exe（不檢查）')
    else:
        b = open(alg, 'rb').read()
        pats = [(re.compile(rb'(?<![A-Za-z0-9])[A-Za-z]:[\\/](?![\\/]|Windows[\\/])[\x20-\x7e]{2,}'), '磁碟代號路徑'), (re.compile(rb'[\\/]Users[\\/][\x20-\x7e]{1,}'), '使用者家目錄'),
                (re.compile((rb'\b' + _u.encode() + rb'\b|wt_winpub|wuling_select|Claude\xe5\xb7\xa5')), '使用者名／工作區名'), (re.compile(rb'[\x20-\x7e]*[\\/][\x20-\x7e]*\.pdb'), 'PDB 路徑')]
        bad = []
        for rx, name in pats:
            ms = sorted({m.group(0)[:80].decode('latin-1') for m in rx.finditer(b)})
            if ms: bad.append('%s %d 筆（例：%s）' % (name, len(ms), ' | '.join(export.mask_path(x) if '名' not in name else export.mask(x) for x in ms[:3])))
        P('atro-alg.exe（%.2f MB）不含建置路徑' % (len(b) / 1048576)) if not bad else F('atro-alg.exe 含建置路徑：' + '；'.join(bad))

    print('[5] Windows 專有元件')
    nv = sorted(os.path.relpath(os.path.join(d, f), top) for d, _, fs in os.walk(top) for f in fs if re.match(r'(cudnn|cublas).*\.dll$', f, re.I))
    P('沒有 cudnn*.dll、cublas*.dll') if not nv else F('內附 NVIDIA 專有元件：' + ' '.join(nv))
    sp = os.path.join(res, 'bundle', 'python', 'Lib', 'site-packages')
    rt = [n for n in ('faster_whisper', 'ctranslate2', 'av', 'av.libs') if os.path.isdir(os.path.join(sp, n))] + sorted(os.path.relpath(os.path.join(d, f), top) for d, _, fs in os.walk(top) for f in fs if re.match(r'libiomp5md\.dll$', f, re.I))
    P('沒有內附語音辨識元件（第一次做逐字稿才下載）') if not rt else F('內附了語音辨識元件：' + ' '.join(rt))
    for f in ('mon_vsync\\mpvhost.exe', 'mon_vsync\\libmpv-2.dll', 'mon_vsync\\mpv.exe', 'bundle\\bin\\ffmpeg.exe', 'bundle\\bin\\ffprobe.exe'): need(os.path.join(res, *f.split('\\')), 'resources\\' + f, '（必須內附；材料夾漏了就會缺）')
    dv = []
    for d, _, fs in os.walk(top):
        for f in fs:
            if f.lower().endswith(('.dll', '.exe')):
                p = os.path.join(d, f)
                if re.match(r'libdvd(css|read|nav)', f, re.I) or re.search(rb'dvdcss|DVDCSS|libdvdread|libdvdnav', open(p, 'rb').read()): dv.append(os.path.relpath(p, top))
    P('沒有 libdvdcss／libdvdread／libdvdnav（DVD 讀取與解密）') if not dv else F('內含 libdvdcss／libdvdread／libdvdnav：' + ' '.join(sorted(dv)))
    need(os.path.join(res, 'licenses', 'WINDOWS_PROPRIETARY_TERMS.txt'), 'resources\\licenses\\WINDOWS_PROPRIETARY_TERMS.txt（專有元件條款）')

    print('結果：通過 %d／警告 %d／失敗 %d' % (NP, NW, NF))
    return 0 if NF == 0 else 1

def scan_asar(p, rel, content, add, mod_re, conf, full_check, own):
    with open(p, 'rb') as fh:
        h = fh.read(16); hs = struct.unpack('<I', h[12:16])[0]; tree = json.loads(fh.read(hs)); base = 8 + struct.unpack('<I', h[4:8])[0]
        def walk(node, pre):
            for n, v in node.get('files', {}).items():
                q = pre + n
                if 'files' in v: walk(v, q + '/')
                elif 'offset' in v and not v.get('unpacked'):
                    fh.seek(base + int(v['offset'])); _d = fh.read(int(v['size'])); content(_d, rel + '!' + q)
                    if not q.startswith('node_modules/'): own('desktop/' + q, _d, rel + '!' + q)
                if mod_re.search(q) or re.match(r'(?:.*/)?(%s)\.py$' % '|'.join(map(re.escape, conf)), q) or (q.endswith('.rs') and not q.startswith('node_modules/')):
                    add('保密模組', rel + '!' + q)
                if 'files' not in v and not q.startswith('node_modules/'): full_check('desktop/' + q, rel + '!' + q)
        walk(tree, '')

if __name__ == '__main__':
    sys.exit(main())
