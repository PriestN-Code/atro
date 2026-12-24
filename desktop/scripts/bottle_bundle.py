"""macfloor（2026-12-08）：用 Homebrew 的「舊系統版」預編譯瓶子（預設 arm64_sequoia＝macOS 15）組全包版影音元件，
不碰本機 /opt/homebrew 的安裝（只唯讀查本機裝的是哪一版，好抓「同一版」的 15 版瓶子；瓶子從 ghcr.io 下載、核 sha256、解在暫存資料夾）。

用法（在倉庫根目錄）：
  python3 -I desktop/scripts/bottle_bundle.py bundle <B>            B/bin（ffmpeg、ffprobe）＋B/lib（libmpv、MoltenVK＋全部相依，@loader_path，ad-hoc 簽）＋B/lib/vulkan/icd.d
  python3 -I desktop/scripts/bottle_bundle.py monvsync <runtime/mon_vsync>   自編 libmpv 的自帶相依（build.sh 從本機 Homebrew 複製的）換成瓶子版（同檔名、同版本）
  python3 -I desktop/scripts/bottle_bundle.py wheels <B/python> <地板>     site-packages 裡最低系統版本高於地板的套件，改抓同版本的 macosx_<地板> wheel 重裝（例：mlx、mlx-metal）
共用參數：--tag arm64_sequoia（瓶子平台）；--cache runtime/_dl/bottles（下載快取，不進 git）。
每個模式最後印「來源清單」（formula、版本、瓶子 sha256）並寫 <輸出>/BOTTLES.json；版本＝本機 /opt/homebrew/opt/<formula> 目前那一版（＝現有全包版的版本，只換編譯目標）。
限制：Homebrew 只保留最近三版 macOS 的瓶子（目前 27／26／15）；macOS 28 出來後 15 的瓶子會停止產出，到時要改自建（內部計畫文件 §4.1）。"""
import hashlib, json, os, re, shutil, subprocess, sys, tarfile, urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
HB = '/opt/homebrew'
args = sys.argv[1:]
def opt(name, default):
    if name in args: i = args.index(name); v = args[i + 1]; del args[i:i + 2]; return v
    return default
TAG = opt('--tag', 'arm64_sequoia')
CACHE = os.path.abspath(opt('--cache', os.path.join(ROOT, 'runtime', '_dl', 'bottles')))
STAGE = os.path.join(CACHE, TAG, 'prefix')        # 假的 Homebrew 前綴：STAGE/Cellar/<f>/<ver>、STAGE/opt/<f> → Cellar
SYS = ('/usr/lib/', '/System/')
FALLBACK = ['arm64_sequoia', 'arm64_sonoma', 'arm64_ventura', 'arm64_monterey', 'arm64_big_sur', 'all']
staged = {}                                        # formula → (版本, 瓶子 sha256)

def sh(*a): return subprocess.run(a, capture_output=True, text=True, check=True).stdout
def deps(f): return [l.strip().split(' (')[0] for l in sh('otool', '-L', f).splitlines()[1:] if l.strip()]
def dylib_id(f):
    t = sh('otool', '-D', f).splitlines(); return t[1].strip() if len(t) > 1 else ''
def rpaths(f): return re.findall(r'cmd LC_RPATH\n\s+cmdsize \d+\n\s+path (.+?) \(offset', sh('otool', '-l', f))

def local_version(f):
    p = os.path.realpath(os.path.join(HB, 'opt', f))      # 只讀：本機裝的版本（例 /opt/homebrew/Cellar/ffmpeg/9.0.2_1）
    if not os.path.isdir(p): sys.exit('本機 Homebrew 沒裝 %s，不知道要抓哪一版（brew info %s 看目前版本，或先在建置機裝）' % (f, f))
    return os.path.basename(p)

def ghcr_get(url, token, accept=None):
    h = {'Authorization': 'Bearer ' + token}
    if accept: h['Accept'] = accept
    return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=120)

def fetch(f):
    """下載並解開 formula f 的 TAG 瓶子（版本＝本機那一版）→ STAGE/Cellar/f/ver"""
    if f in staged: return
    ver = local_version(f); repo = f.replace('@', '/').replace('+', 'x')
    dest = os.path.join(STAGE, 'Cellar', f, ver)
    os.makedirs(os.path.join(CACHE, TAG), exist_ok=True)
    tgz = os.path.join(CACHE, TAG, '%s--%s.%s.bottle.tar.gz' % (f, ver, TAG))
    meta = tgz + '.sha256'
    if not (os.path.exists(tgz) and os.path.exists(meta)):
        tok = json.load(urllib.request.urlopen('https://ghcr.io/token?scope=repository:homebrew/core/%s:pull' % repo, timeout=60))['token']
        idx = json.load(ghcr_get('https://ghcr.io/v2/homebrew/core/%s/manifests/%s' % (repo, ver), tok, 'application/vnd.oci.image.index.v1+json'))
        refs = {m.get('annotations', {}).get('org.opencontainers.image.ref.name', '').rsplit('.', 1)[-1]: m for m in idx.get('manifests', [])}
        okt = [t for t in FALLBACK[FALLBACK.index(TAG):] if t in refs] if TAG in FALLBACK else [TAG] if TAG in refs else []   # 同 Homebrew：沒有這版系統的瓶子就用更舊系統的（舊的在新系統照樣能跑）
        ms = [refs[okt[0]]] if okt else []
        if okt and okt[0] != TAG: print('  %s %s：沒有 %s 瓶子，用 %s' % (f, ver, TAG, okt[0]))
        if not ms: sys.exit('ghcr 沒有 %s %s 的 %s 瓶子（有：%s）' % (f, ver, TAG, ', '.join(m.get('annotations', {}).get('org.opencontainers.image.ref.name', '?') for m in idx.get('manifests', []))))
        dig = ms[0]['annotations']['sh.brew.bottle.digest']
        data = ghcr_get('https://ghcr.io/v2/homebrew/core/%s/blobs/sha256:%s' % (repo, dig), tok).read()
        if hashlib.sha256(data).hexdigest() != dig: sys.exit('%s 瓶子 sha256 不符' % f)
        open(tgz, 'wb').write(data); open(meta, 'w').write(dig)
    dig = open(meta).read().strip()
    if hashlib.sha256(open(tgz, 'rb').read()).hexdigest() != dig: sys.exit('%s 快取瓶子 sha256 不符：刪掉 %s 重跑' % (f, tgz))
    if not os.path.isdir(dest):
        tmp = os.path.join(STAGE, 'Cellar', '.x-' + f); shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
        with tarfile.open(tgz) as t: t.extractall(tmp, filter='tar') if hasattr(tarfile, 'data_filter') else t.extractall(tmp)
        src = os.path.join(tmp, f, ver)
        if not os.path.isdir(src): sys.exit('%s 瓶子裡沒有 %s/%s' % (f, f, ver))
        os.makedirs(os.path.dirname(dest), exist_ok=True); os.rename(src, dest); shutil.rmtree(tmp, ignore_errors=True)
    link = os.path.join(STAGE, 'opt', f); os.makedirs(os.path.dirname(link), exist_ok=True)
    if os.path.islink(link): os.unlink(link)
    os.symlink(dest, link)
    staged[f] = (ver, dig)

def formula_of(ref):
    m = re.match(r'@@HOMEBREW_(?:PREFIX@@/opt|CELLAR@@)/([^/]+)/', ref) or re.match(r'/opt/homebrew/(?:opt|Cellar)/([^/]+)/', ref)
    return m.group(1) if m else None

def subst(p, src):
    p = p.replace('@@HOMEBREW_PREFIX@@', STAGE).replace('@@HOMEBREW_CELLAR@@', os.path.join(STAGE, 'Cellar'))
    if p.startswith('/opt/homebrew/'): p = STAGE + p[len('/opt/homebrew'):]     # 瓶子裡偶爾直接寫死前綴
    return p.replace('@loader_path', os.path.dirname(src))

def resolve(ref, src):
    """瓶子裡的相依引用 → 暫存前綴裡的實檔（需要就先抓那個 formula 的瓶子）"""
    f = formula_of(ref)
    if f: fetch(f); p = subst(ref, src)
    elif ref.startswith('@rpath/'):
        for rp in rpaths(src):
            g = formula_of(rp)
            if g: fetch(g)
            c = os.path.join(subst(rp, src), ref[7:])
            if os.path.exists(c): return os.path.realpath(c)
        sys.exit('解不開 %s（%s）' % (ref, src))
    elif ref.startswith('@loader_path/'): p = os.path.join(os.path.dirname(src), ref[13:])
    else: sys.exit('瓶子裡有預期外的引用 %s（%s）' % (ref, src))
    if not os.path.exists(p): sys.exit('找不到 %s（%s 引用 %s）' % (p, src, ref))
    return os.path.realpath(p)

def collect(roots, LIB, BIN=None):
    """roots：[(暫存實檔, 目的地)] → 連同相依全部複製、改 @loader_path／@executable_path、刪絕對 rpath、ad-hoc 簽"""
    done, todo = {}, []
    def add(s, d):
        if s in done: return
        shutil.copyfile(s, d); os.chmod(d, 0o755); done[s] = d; todo.append((s, d))
    for s, d in roots: add(s, d)
    while todo:
        s, d = todo.pop(); isbin = BIN and os.path.dirname(d) == BIN; me = dylib_id(s)
        for ref in deps(s):
            if ref.startswith(SYS) or ref == me: continue
            real = resolve(ref, s); name = os.path.basename(ref)
            add(real, os.path.join(LIB, name))
            subprocess.run(['install_name_tool', '-change', ref, ('@executable_path/../lib/' if isbin else '@loader_path/') + name, d], check=True, capture_output=True)
        if not isbin: subprocess.run(['install_name_tool', '-id', '@loader_path/' + os.path.basename(d), d], check=True, capture_output=True)
        for rp in rpaths(d):
            if not rp.startswith(('@loader_path', '@executable_path')) or rp.startswith('@loader_path/..'): subprocess.run(['install_name_tool', '-delete_rpath', rp, d], check=True, capture_output=True)
    for d in done.values(): subprocess.run(['codesign', '-s', '-', '--force', d], check=True, capture_output=True)
    bad = [(d, r) for d in done.values() for r in deps(d) + rpaths(d) if '@@HOMEBREW' in r or r.startswith(('/opt/homebrew', '/usr/local')) or r.startswith('@rpath/')]
    if bad: sys.exit('還有外部引用：' + repr(bad[:5]))
    return done

def write_manifest(out, extra=None):
    j = {'tag': TAG, 'bottles': {f: {'version': v, 'sha256': d} for f, (v, d) in sorted(staged.items())}}
    if extra: j.update(extra)
    json.dump(j, open(os.path.join(out, 'BOTTLES.json'), 'w'), ensure_ascii=False, indent=1)
    for f, (v, d) in sorted(staged.items()): print('  %-16s %-16s %s' % (f, v, d[:16]))

def mode_bundle(B):
    BIN, LIB = os.path.join(B, 'bin'), os.path.join(B, 'lib')
    for d in (BIN, LIB): shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    for f in ('ffmpeg', 'mpv', 'molten-vk'): fetch(f)
    C = lambda f, *p: os.path.realpath(os.path.join(STAGE, 'opt', f, *p))
    done = collect([(C('ffmpeg', 'bin', 'ffmpeg'), BIN + '/ffmpeg'), (C('ffmpeg', 'bin', 'ffprobe'), BIN + '/ffprobe'),
                    (C('mpv', 'lib', 'libmpv.2.dylib'), LIB + '/libmpv.2.dylib'), (C('molten-vk', 'lib', 'libMoltenVK.dylib'), LIB + '/libMoltenVK.dylib')], LIB, BIN)
    icd = os.path.join(LIB, 'vulkan', 'icd.d'); os.makedirs(icd, exist_ok=True)   # Vulkan ICD：MoltenVK 那份，library_path 改相對（main.js 設 VK_ICD_FILENAMES）
    j = json.load(open(C('molten-vk', 'etc', 'vulkan', 'icd.d', 'MoltenVK_icd.json'))); j['ICD']['library_path'] = '../../libMoltenVK.dylib'
    json.dump(j, open(os.path.join(icd, 'MoltenVK_icd.json'), 'w'), indent=4)
    print(len(done), 'files →', B); write_manifest(B)

def mode_monvsync(M):
    """build.sh 已把 Homebrew 相依複製進 mon_vsync（BUNDLED_DEPS.txt 記來源）；這裡把每個來源換成同 formula 同版本的瓶子檔"""
    rows = [l.rstrip('\n').split('\t') for l in open(os.path.join(M, 'BUNDLED_DEPS.txt')) if '\t' in l]
    roots = []
    for name, src in rows:
        f = formula_of(src)
        if not f: continue                                    # 自編的（libmpv、libplacebo、libmonvsync）不動
        fetch(f); ver = staged[f][0]; mv = re.match(r'/opt/homebrew/Cellar/[^/]+/([^/]+)/', src)
        if mv and mv.group(1) != ver: print('  注意：%s 建置時是 %s，瓶子抓本機現在的 %s' % (name, mv.group(1), ver))
        rel = re.sub(r'^/opt/homebrew/Cellar/[^/]+/[^/]+/', '', src)
        p = os.path.join(STAGE, 'opt', f, rel)
        if not os.path.exists(p): sys.exit('瓶子裡沒有 %s（%s）' % (rel, f))
        roots.append((os.path.realpath(p), os.path.join(M, name)))
    tmp = os.path.join(M, '.bottle_tmp'); shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    done = collect([(s, os.path.join(tmp, os.path.basename(d))) for s, d in roots], tmp)
    have = set(r[0] for r in rows)
    extra = [os.path.basename(d) for d in done.values() if os.path.basename(d) not in have]
    if extra: sys.exit('瓶子版多出 build.sh 沒帶的相依（要先確認）：' + ', '.join(extra))
    for d in done.values(): os.replace(d, os.path.join(M, os.path.basename(d)))
    shutil.rmtree(tmp)
    for name, src in rows:                                     # 自編的三個也重簽（相依檔換了，簽章本身不受影響，保險）
        if not formula_of(src): subprocess.run(['codesign', '-s', '-', '--force', os.path.join(M, name)], check=True, capture_output=True)
    print('mon_vsync：換成瓶子版 %d 個庫' % len(done)); write_manifest(M)

def mode_wheels(PY, floor):
    """site-packages 裡任何 Mach-O 的 minos 高於地板 → 找出所屬套件（dist-info/RECORD），抓同版本 macosx_<地板> wheel 重裝"""
    sp = next((os.path.join(r, d) for r, ds, _ in os.walk(os.path.join(PY, 'lib')) for d in ds if d == 'site-packages'), None)
    if not sp: sys.exit('找不到 site-packages：' + PY)
    scan = json.loads(subprocess.run(['node', '-e', 'const m=require(process.argv[1]);process.stdout.write(JSON.stringify(m.scanTree(process.argv[2]).map(x=>[x.file,x.minos])))', os.path.join(os.path.dirname(__file__), 'macos_floor.js'), sp], capture_output=True, text=True, check=True).stdout)
    fl = tuple(int(x) for x in floor.split('.'))
    high = {os.path.realpath(f) for f, mn in scan if mn and tuple(int(x) for x in mn.split('.')) > fl}
    pk = {}
    for di in os.listdir(sp):
        if not di.endswith('.dist-info'): continue
        for line in open(os.path.join(sp, di, 'RECORD'), encoding='utf-8'):
            p = os.path.realpath(os.path.join(sp, line.split(',')[0]))
            if p in high:
                m = open(os.path.join(sp, di, 'METADATA'), encoding='utf-8').read()
                pk[re.search(r'^Name: (.+)$', m, re.M).group(1).strip()] = re.search(r'^Version: (.+)$', m, re.M).group(1).strip()
    if not pk: print('wheels：沒有超過 %s 的套件' % floor); return
    dl = os.path.join(CACHE, 'wheels'); os.makedirs(dl, exist_ok=True)
    plat = 'macosx_%s_%s_arm64' % (fl[0], fl[1] if len(fl) > 1 else 0)
    py = os.path.join(PY, 'bin', 'python3')
    env = {'HOME': os.path.join(CACHE, 'home'), 'PIP_CONFIG_FILE': '/dev/null', 'PATH': '/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1'}   # 不留 .pyc（現有全包版也沒有；.pyc 會寫進建置機路徑）
    os.makedirs(env['HOME'], exist_ok=True)
    reqs = ['%s==%s' % kv for kv in sorted(pk.items())]
    subprocess.run([py, '-I', '-B', '-m', 'pip', 'download', '--timeout', '60', '--no-deps', '--only-binary=:all:', '--platform', plat, '--python-version', '3.12', '--implementation', 'cp', '--index-url', 'https://pypi.org/simple', '-d', dl, *reqs], env=env, check=True)
    whls = []
    for n, v in sorted(pk.items()):
        k = re.sub(r'[-_.]+', '_', n).lower()
        c = sorted(f for f in os.listdir(dl) if f.lower().startswith(k + '-' + v + '-') and f.endswith('.whl') and re.search(r'macosx_(\d+)_(\d+)_arm64', f) and tuple(map(int, re.search(r'macosx_(\d+)_(\d+)_arm64', f).groups())) <= fl[:2])
        if not c: sys.exit('沒抓到 %s %s 的 %s（或更舊）wheel' % (n, v, plat))
        whls.append(os.path.join(dl, c[-1]))
    subprocess.run([py, '-I', '-B', '-m', 'pip', 'install', '--no-deps', '--force-reinstall', '--no-cache-dir', '--no-compile', *whls], env=env, check=True)
    bdir = os.path.join(PY, 'bin')   # 同全包版做法：bin 只留 python 本體（pip 產的入口腳本 shebang 帶建置機路徑）；direct_url.json 記本機 wheel 路徑，也拿掉
    for f in os.listdir(bdir):
        if not re.match(r'^python3?(\.\d+)?$', f): os.remove(os.path.join(bdir, f))
    for di in os.listdir(sp):
        du = os.path.join(sp, di, 'direct_url.json')
        if di.endswith('.dist-info') and os.path.exists(du) and CACHE in open(du, encoding='utf-8').read():   # 只有這次從快取裝的
            os.remove(du); rec = os.path.join(sp, di, 'RECORD')
            open(rec, 'w', encoding='utf-8').writelines(l for l in open(rec, encoding='utf-8').readlines() if not l.startswith(di + '/direct_url.json'))
    sums = {os.path.basename(w): hashlib.sha256(open(w, 'rb').read()).hexdigest() for w in whls}
    print('wheels：重裝', ', '.join(os.path.basename(w) for w in whls))
    json.dump({'floor': floor, 'wheels': sums}, open(os.path.join(PY, 'WHEELS_FLOOR.json'), 'w'), indent=1)

if __name__ == '__main__':
    if len(args) < 2 or args[0] not in ('bundle', 'monvsync', 'wheels'): sys.exit(__doc__)
    if args[0] == 'bundle': mode_bundle(os.path.abspath(args[1]))
    elif args[0] == 'monvsync': mode_monvsync(os.path.abspath(args[1]))
    else: mode_wheels(os.path.abspath(args[1]), args[2] if len(args) > 2 else json.load(open(os.path.join(ROOT, 'desktop', 'package.json')))['macosFloor'])
