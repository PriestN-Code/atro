#!/usr/bin/env python3
"""S1：公開樹（export.py 匯出＋atro-alg）對私有樹的訪談主流程輸出比對，附 K3 證據。無頭、不開 Electron、不跑 ASR／看圖模型。
python3 -I tools/release/s1_pubcmp.py [--work 暫存夾] [--mp4] [--priv-engine py|rust] [--alg atro-alg路徑] [--fixture 夾具] [--py 有 numpy 的 python] [--keep] [--json 結果檔]
做法：匯出公開樹 → 小安夾具 APFS clone 兩份（清掉分析產物、保留逐字稿；HOME 各自隔離）→ 各跑
      重掃／對齊／機位／字幕／切機位／清理／切點／套用／交棒（--mp4 再加輸出 MP4）→ 逐檔比對。
可忽略差異（pubalg 報告 §3）：FCPXML asset uid、lv_cam 快取檔名的路徑雜湊、時間戳／計時欄位；其餘不同＝FAIL。
結束碼：0＝PASS、1＝FAIL。s6_family／s7_relink 也引用本檔的共用函式。"""
import argparse, glob, json, os, re, shutil, subprocess, sys, tempfile, time
from urllib.parse import quote, unquote

HERE = os.path.dirname(os.path.abspath(__file__))
ZONE = os.path.dirname(os.path.dirname(HERE))
FIXTURE = '~/Developer/kacha_fixtures/小安_frozen_20261202'
PROJ_NAME = '20261207_小安預錄'                 # 兩邊同名（序列名、輸出檔名取自資料夾名）
STEPS = ['rescan', 'sync', 'cam_check', 'captions', 'switch', 'cleanup', 'cuts', 'apply_cuts', 'project']
TEXT_EXT = ('.json', '.jsonl', '.src', '.edl', '.xml', '.fcpxml', '.srt', '.ass', '.txt', '.cube', '.vtt', '.otio', '.bak')


# ---------- 共用 ----------
def base_parser(desc):
    ap = argparse.ArgumentParser(description=desc)
    ap.add_argument('--work', help='暫存夾（給了就在裡面建子資料夾；預設系統暫存）')
    ap.add_argument('--fixture', default=os.path.expanduser(FIXTURE))
    ap.add_argument('--py', default=os.path.expanduser('~/venvs/editdesk/bin/python'))
    ap.add_argument('--alg', help='atro-alg 路徑（預設挑 ~/Developer/*/rust/target/release 裡最新的）')
    ap.add_argument('--keep', action='store_true', help='跑完不刪暫存')
    ap.add_argument('--json', help='結果另存 JSON')
    return ap


def find_alg(given=None):
    exe = 'atro-alg.exe' if os.name == 'nt' else 'atro-alg'
    if given: c = [os.path.abspath(given)]
    else:
        own = os.path.join(ZONE, 'rust', 'target', 'release', exe)
        c = [own] if os.path.isfile(own) else sorted(glob.glob(os.path.join(os.path.dirname(ZONE), '*', 'rust', 'target', 'release', exe)), key=os.path.getmtime, reverse=True)
    if not c or not os.path.isfile(c[0]): raise SystemExit('找不到 atro-alg（用 --alg 指定）')
    return c[0]


class Run:
    """一次情境：暫存夾、隔離 HOME、假的 open／osascript（不讓任何 App 被叫起來）、檢查清單與耗時。"""
    def __init__(self, a, tag):
        self.a = a; self.t0 = time.time(); self.checks = []; self.times = []
        if a.work: os.makedirs(a.work, exist_ok=True)
        self.work = os.path.realpath(tempfile.mkdtemp(prefix=tag + '_', dir=a.work))
        self.shim = os.path.join(self.work, '_shim'); os.makedirs(self.shim)
        for n in ('open', 'osascript'):
            p = os.path.join(self.shim, n); open(p, 'w').write('#!/bin/sh\nexit 0\n'); os.chmod(p, 0o755)
        if not os.path.isfile(a.py): raise SystemExit('找不到 python：%s（用 --py 指定）' % a.py)

    def env(self, home='h', **extra):
        h = os.path.join(self.work, '_home_' + home); app = os.path.join(h, 'atro'); os.makedirs(app, exist_ok=True)
        e = {k: v for k, v in os.environ.items() if not k.startswith(('EDITDESK_', 'ATRO_', 'PYTHON'))}
        e.update(HOME=h, CFFIXED_USER_HOME=h, EDITDESK_HOME=app, EDITDESK_APPDIR=app, EDITDESK_HABITS_DIR=app,
                 PATH=self.shim + os.pathsep + e.get('PATH', ''), PYTHONDONTWRITEBYTECODE='1')
        e.update({k: v for k, v in extra.items() if v is not None})
        return e

    def core(self, tree, env, script, *args, label=None, ok=True):
        t = time.time()
        r = subprocess.run([self.a.py, '-I', '-B', '-X', 'utf8', os.path.join(tree, 'core', script)] + list(args), cwd=tree, env=env,
                           capture_output=True, encoding='utf-8', errors='replace', timeout=3600)
        if label: self.times.append((label, round(time.time() - t, 1)))
        if ok and r.returncode: raise RuntimeError('%s %s 結束碼 %d\n%s' % (script, ' '.join(args), r.returncode, (r.stdout + r.stderr)[-2500:]))
        return r

    def cli(self, tree, env, *args, **kw):
        """new_project.py 的家族／重新連結入口（最後一行 JSON）。"""
        r = self.core(tree, env, 'new_project.py', *args, **kw)
        lines = [l for l in r.stdout.splitlines() if l.startswith('{')]
        if not lines: raise RuntimeError('沒有 JSON 回應：' + (r.stdout + r.stderr)[-800:])
        return json.loads(lines[-1])

    def step(self, tree, env, proj, step, tag=''):
        self.core(tree, env, 'run_pipeline.py', '--project', proj, '--only', step, label=tag + step)
        rec = (rj(proj, 'run_state.json').get('steps') or {}).get(step) or {}
        if rec.get('state') != 'done':
            log = os.path.join(proj, 'run_logs', step + '.log')
            tail = open(log, encoding='utf-8', errors='replace').read()[-1500:] if os.path.isfile(log) else ''
            raise RuntimeError('步驟 %s%s 狀態 %s：%s\n%s' % (tag, step, rec.get('state'), rec.get('note'), tail))
        return rec

    def check(self, name, ok, detail=''):
        self.checks.append((name, bool(ok), str(detail)))
        print('%s %s%s' % ('PASS' if ok else 'FAIL', name, ('　' + str(detail)) if detail else ''), flush=True)
        return bool(ok)

    def finish(self, extra=None):
        bad = [c for c in self.checks if not c[1]]
        res = dict(ok=not bad, total_s=round(time.time() - self.t0, 1), checks=self.checks, times=self.times, work=self.work, **(extra or {}))
        if self.a.json: wj(res, self.a.json)
        print('耗時：' + '、'.join('%s %.1fs' % t for t in self.times))
        print('結果：%s（%d 項檢查、%d 項失敗、共 %.0f 秒）' % ('PASS' if not bad else 'FAIL', len(self.checks), len(bad), res['total_s']))
        if self.a.keep: print('暫存保留：' + self.work)
        else: shutil.rmtree(self.work, ignore_errors=True)
        return 0 if not bad else 1


def rj(*p):
    with open(os.path.join(*p), encoding='utf-8') as f: return json.load(f)


def wj(obj, *p):
    f = os.path.join(*p); os.makedirs(os.path.dirname(f) or '.', exist_ok=True)
    with open(f, 'w', encoding='utf-8') as h: json.dump(obj, h, ensure_ascii=False, indent=1)


def text_files(root, skip=('media', 'run_logs', 'logs', 'exports', '.alg', '.autosave', 'proxy_tmp')):
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in skip]
        for n in fn:
            if n.lower().endswith(TEXT_EXT): yield os.path.join(dp, n)


def clone_project(fixture, dst, media_at=None, fresh=False):
    """APFS clone 夾具 → dst；絕對路徑改指到複本（夾具本身只讀）。media_at＝素材改放專案外的這個資料夾。fresh＝清掉分析產物（逐字稿保留）。"""
    fixture = os.path.abspath(fixture)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    subprocess.run(['cp', '-c', '-R', '-p', fixture, dst], check=True)
    drop = ['preview', 'proxy', 'run_logs', 'logs', 'exports', 'run_state.json']
    if fresh: drop += ['speaker_switch', 'captions/captions*', 'talk/lv_*', 'talk/av_sync.json', 'talk/cam_assign.json']
    for g in drop:
        for p in glob.glob(os.path.join(glob.escape(dst), g)):
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    media = os.path.join(dst, 'media')
    if media_at:
        os.makedirs(os.path.dirname(media_at), exist_ok=True); os.rename(media, media_at); media = media_at
    pairs = [(os.path.join(fixture, 'media'), media), (fixture, dst)]
    for f in list(text_files(dst)):
        t = open(f, encoding='utf-8', errors='surrogateescape').read(); u = t
        for a, b in pairs: u = u.replace(a, b)
        if u != t:
            st = os.stat(f); open(f, 'w', encoding='utf-8', errors='surrogateescape').write(u); os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
    return media


def xml_refs(f):
    """交棒檔裡所有 file:// 素材路徑。"""
    t = open(f, encoding='utf-8').read()
    urls = set(re.findall(r'="(file://[^"]+)"', t)) | set(re.findall(r'>\s*(file://[^<]+?)\s*<', t))
    return sorted(unquote(re.sub(r'^file://(localhost)?', '', u.replace('&amp;', '&'))) for u in urls)


def check_xml(R, label, files, must=None, mustnot=None):
    """每個交棒檔：xmllint 合法、file:// 全部存在；must＝至少要指到這個資料夾；mustnot＝完全不能出現的舊路徑。"""
    if not files: return R.check(label + '：有交棒檔', False, '一個都沒有')
    ok = True
    for f in sorted(files):
        lint = subprocess.run(['xmllint', '--noout', f], capture_output=True).returncode == 0
        refs = xml_refs(f); miss = [p for p in refs if not os.path.exists(p)]
        bad = [p for p in refs if mustnot and any(p.startswith(m + os.sep) for m in mustnot)]
        hit = not must or any(p.startswith(must + os.sep) for p in refs)
        ok &= R.check('%s：%s' % (label, os.path.basename(f)), lint and refs and not miss and not bad and hit,
                      'xmllint %s、file:// %d 個、缺 %d、舊路徑 %d%s%s' % ('OK' if lint else '失敗', len(refs), len(miss), len(bad), '' if hit else '、沒指到新素材夾', ('、缺：' + miss[0]) if miss else ''))
    return ok


def handoff_files(proj):
    d = os.path.join(proj, 'exports')
    return [os.path.join(d, n) for n in (os.listdir(d) if os.path.isdir(d) else []) if n.lower().endswith(('.xml', '.fcpxml'))]


# ---------- S1 比對 ----------
SKIP_DIRS = {'media', 'run_logs', 'logs', '.alg', '__pycache__'}
SKIP_FILES = {'run_state.json', '.DS_Store'}
TIME_KEYS = {'at', 'saved_at', 'checked_at', 'updated', 'started', 'ended', 'started_at', 'created', 'generated', 'generated_at', 'ts', 'mtime', 'seconds_taken', 'elapsed_s', 'took_s', 'seconds_to_analyze'}


def listing(root):
    out = {}
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP_DIRS]
        for n in fn:
            if n in SKIP_FILES or n.endswith('.lock'): continue
            rel = os.path.relpath(os.path.join(dp, n), root)
            key = re.sub(r'(lv_cam_.*)_[0-9a-f]{8}(\.json)', r'\1_<雜湊>\2', rel)
            out[key] = os.path.join(dp, n)
    return out


def norm_text(t, proj):
    for a, b in ((proj, '<PROJ>'), (quote(proj, safe='/'), '<PROJ>')): t = t.replace(a, b)
    t = re.sub(r'(lv_cam_[^"\\/]*?)_[0-9a-f]{8}(\.json)', r'\1_<雜湊>\2', t)
    return t


def json_diff(a, b, path, real, ignored):
    if a == b: return
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k in TIME_KEYS and k in a and k in b:
                if a[k] != b[k]: ignored.append(path + '.' + k)
                continue
            if k not in a or k not in b: real.append('%s.%s 只有一邊有' % (path, k)); continue
            json_diff(a[k], b[k], path + '.' + k, real, ignored)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)): json_diff(x, y, '%s[%d]' % (path, i), real, ignored)
    else: real.append('%s：%s ≠ %s' % (path, str(a)[:60], str(b)[:60]))


def compare(pa, pb):
    A, B = listing(pa), listing(pb)
    same, ignored, bad = 0, [], []
    for k in sorted(set(A) | set(B)):
        if k not in A or k not in B: bad.append((k, '只有%s有' % ('私有樹' if k in A else '公開樹'))); continue
        if k.lower().endswith(('.mp4', '.mov')): continue                       # 另用解碼比對
        x, y = open(A[k], 'rb').read(), open(B[k], 'rb').read()
        if x == y: same += 1; continue
        try: tx, ty = norm_text(x.decode('utf-8'), pa), norm_text(y.decode('utf-8'), pb)
        except UnicodeDecodeError: bad.append((k, '二進位內容不同')); continue
        if tx == ty: same += 1; continue
        if k.endswith('.fcpxml'):
            ux, uy = (re.sub(r'uid="[0-9A-Fa-f-]{32,36}"', 'uid="<UID>"', s) for s in (tx, ty))
            if ux == uy: ignored.append((k, 'FCPXML asset uid')); continue
        if k.endswith(('.json', '.bak', '.src')):
            try:
                real, ig = [], []; json_diff(json.loads(tx), json.loads(ty), '', real, ig)
                if not real: ignored.append((k, '時間欄位 ' + '、'.join(sorted(set(ig))[:4]) if ig else '只差鍵順序／排版')); continue
                bad.append((k, '；'.join(real[:3]) + ('…共 %d 處' % len(real) if len(real) > 3 else ''))); continue
            except ValueError: pass
        lx, ly = tx.splitlines(), ty.splitlines()
        i = next((i for i, (p, q) in enumerate(zip(lx, ly)) if p != q), min(len(lx), len(ly)))
        bad.append((k, '第 %d 行起不同：%s ≠ %s' % (i + 1, (lx[i:i + 1] or [''])[0].strip()[:80], (ly[i:i + 1] or [''])[0].strip()[:80])))
    return same, ignored, bad


def compare_mp4(R, pa, pb):
    fa, fb = (sorted(glob.glob(os.path.join(glob.escape(p), 'exports', '*.mp4'))) for p in (pa, pb))
    if not (fa and fb): return R.check('MP4 兩邊都有', False, '%d／%d' % (len(fa), len(fb)))
    md5 = [subprocess.run(['ffmpeg', '-v', 'error', '-i', f, '-map', '0:a', '-f', 'md5', '-'], capture_output=True, text=True).stdout.strip() for f in (fa[0], fb[0])]
    R.check('MP4 聲音解碼後逐位元相同', md5[0] and md5[0] == md5[1], md5[0])
    t = time.time()
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', fa[0], '-i', fb[0], '-lavfi', '[0:v][1:v]psnr', '-an', '-f', 'null', '-'], capture_output=True, text=True)
    R.times.append(('PSNR', round(time.time() - t, 1)))
    m = re.search(r'PSNR .*average:(\S+)', r.stderr)
    R.check('MP4 影像解碼後 PSNR＝inf', m and m.group(1) == 'inf', 'average:%s' % (m.group(1) if m else r.stderr[-200:]))


def main():
    ap = base_parser('S1 公開樹 vs 私有樹')
    ap.add_argument('--mp4', action='store_true', help='另外輸出 MP4 並比對聲音與影像')
    ap.add_argument('--priv-engine', choices=('py', 'rust'), default='py', help='私有樹用哪個引擎（預設 py＝Python 版當標準答案）')
    a = ap.parse_args()
    alg = find_alg(a.alg); R = Run(a, 's1')
    print('atro-alg：%s（%s）' % (alg, time.strftime('%m-%d %H:%M', time.localtime(os.path.getmtime(alg)))))
    try:
        pub = os.path.join(R.work, 'pubtree'); t = time.time()
        r = subprocess.run([sys.executable, '-I', os.path.join(ZONE, 'tools', 'public_export', 'export.py'), '--src', ZONE, '--dest', pub, '--no-commit',
                            '--report', os.path.join(R.work, 'export_report.md')], capture_output=True, text=True, encoding='utf-8', errors='replace')
        R.times.append(('匯出公開樹', round(time.time() - t, 1)))
        R.check('公開匯出漏網 0', r.returncode == 0, (r.stdout.strip().splitlines() or [r.stderr[-300:]])[-1].split('；報告')[0])
        conf = rj(ZONE, 'tools', 'public_export', 'manifest.json')['confidential_modules']
        left = [m for m in conf if os.path.exists(os.path.join(pub, 'core', m + '.py'))]
        R.check('公開樹沒有保密 .py', not left, left or '%d 支都不在' % len(conf))
        sides = {'priv': (ZONE, R.env('priv', ATRO_ALG=a.priv_engine, EDITDESK_ALG_BIN=alg if a.priv_engine == 'rust' else None)),
                 'pub': (pub, R.env('pub', EDITDESK_ALG_BIN=alg))}
        proj = {}
        for k, (tree, env) in sides.items():
            P = proj[k] = os.path.join(R.work, k, PROJ_NAME)
            clone_project(a.fixture, P, fresh=True)
            for s in STEPS + (['mp4'] if a.mp4 else []): R.step(tree, env, P, s, tag=k + ':')
            R.check('%s 訪談主流程全部 done' % ('私有樹（%s）' % a.priv_engine if k == 'priv' else '公開樹'), True, ' '.join(STEPS + (['mp4'] if a.mp4 else [])))
        same, ignored, bad = compare(proj['priv'], proj['pub'])
        print('比對：相同 %d 檔、可忽略 %d 檔、不同 %d 檔' % (same, len(ignored), len(bad)))
        for k, why in ignored: print('  忽略 %s（%s）' % (k, why))
        for k, why in bad: print('  不同 %s：%s' % (k, why))
        R.check('公開樹與私有樹輸出相同', not bad and same > 20, '相同 %d、忽略 %d、不同 %d' % (same, len(ignored), len(bad)))
        check_xml(R, '公開樹交棒', handoff_files(proj['pub']))
        if a.mp4: compare_mp4(R, proj['priv'], proj['pub'])
        # K3：公開樹真的走 atro-alg、沒有偷偷退回
        P = proj['pub']
        R.check('K3 公開樹沒有 logs/alg_fallback.jsonl', not os.path.exists(os.path.join(P, 'logs', 'alg_fallback.jsonl')))
        ins = sorted(os.path.basename(f)[:-8] for f in glob.glob(os.path.join(glob.escape(P), '.alg', '*.in.json')))
        need = {'cam_assign', 'speaker_switch', 'talk_cleanup', 'cut_refine'}
        R.check('K3 .alg/ 有輸入清單（atro-alg 被叫到）', need <= set(ins), ' '.join(ins))
        hit = [os.path.basename(f) for f in glob.glob(os.path.join(glob.escape(P), 'run_logs', '*.log')) if '改用 Python 版' in open(f, encoding='utf-8', errors='replace').read()]
        R.check('K3 run_logs 沒有「改用 Python 版」', not hit, hit)
        extra = {'alg': alg, 'same': same, 'ignored': ignored, 'diff': bad}
    except Exception as e:
        R.check('腳本跑完', False, str(e)[-2500:]); extra = {'alg': alg}
    sys.exit(R.finish(extra))


if __name__ == '__main__':
    main()
