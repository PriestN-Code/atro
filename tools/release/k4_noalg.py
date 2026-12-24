#!/usr/bin/env python3
"""K4 無頭部分：公開版沒有 atro-alg（打包前合規檢查表 E-4、E-5、E-6）。不開 Electron、不跑逐字稿／看圖模型。

用法：python3 -I tools/release/k4_noalg.py [--fixture 專案資料夾] [--alg atro-alg 路徑] [--venv ~/venvs/editdesk]
                                            [--work 暫存資料夾] [--mp4] [--keep]
  --alg   E-6 用的真 atro-alg；不給就用本倉庫 `cargo build --release -p atro-alg`（編到暫存資料夾，不動倉庫）
  --mp4   E-4 另外實際輸出一支 MP4（慢）　--keep　結束不刪暫存（之後可對裡面的專案跑 k3_check.py）
結束碼：0＝全部 PASS（可有 WARN）、1＝有 FAIL、2＝環境錯誤。

做法：export.py 匯出公開樹（沒有保密 .py、沒有 rust/）→ 夾具 `cp -cR` 一份、把裡面指向夾具的路徑改指到副本 →
隔離 HOME／CFFIXED_USER_HOME／EDITDESK_HOME → E-4 產交棒檔 → E-5 EDITDESK_ALG_BIN=/不存在 跑需要演算法的步驟 → E-6 指回真的再跑。
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.expanduser('~/Developer/kacha_fixtures/小安_frozen_20261202')
NOALG = '/不存在/atro-alg'
STEPS = ('cam_check', 'switch', 'cleanup', 'cuts')                     # 照流程順序：E-6 後面的步驟吃前面的結果
PLAIN = ('演算法元件', 'Atro algorithm')                                # 白話提示（locales ex.needAlg／ex.needAlgMod）
QUIET = ('run_state.json', 'run_logs/', 'logs/', '.run.lock', 'run.lock', '.journal.json')   # 失敗時本來就會寫的紀錄，不算半成品
ROWS = []


def add(st, item, msg, t=None):
    ROWS.append((st, item, msg))
    print('%-4s %-18s %s%s' % (st, item, msg, '（%.1f 秒）' % t if t is not None else ''), flush=True)


def snapshot(d):
    out = {}
    for r, _, fs in os.walk(d):
        for f in fs:
            p = os.path.join(r, f); k = os.path.relpath(p, d)
            if any(k == q or q.endswith('/') and k.startswith(q) for q in QUIET) or f.endswith('.lock'): continue
            s = os.lstat(p); out[k] = (s.st_size, s.st_mtime_ns)
    return out


def diff(a, b):
    return sorted(['+' + k for k in b.keys() - a.keys()] + ['-' + k for k in a.keys() - b.keys()] + ['~' + k for k in a.keys() & b.keys() if a[k] != b[k]])


def run(cmd, env, cwd, timeout=1800):
    t0 = time.time()
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, errors='replace', timeout=timeout)
    return r.returncode, r.stdout + r.stderr, time.time() - t0


def step_rec(proj, sid):
    try:
        with open(os.path.join(proj, 'run_state.json'), encoding='utf-8') as f: return json.load(f)['steps'].get(sid) or {}
    except (OSError, ValueError, KeyError): return {}


def step_log(proj, sid):
    try:
        with open(os.path.join(proj, 'run_logs', sid + '.log'), encoding='utf-8', errors='replace') as f: return f.read()
    except OSError: return ''


def tail(text, n=3):
    return ' | '.join(l.strip() for l in text.strip().splitlines()[-n:])[:300]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--fixture', default=FIXTURE); ap.add_argument('--alg'); ap.add_argument('--venv', default='~/venvs/editdesk')
    ap.add_argument('--work'); ap.add_argument('--mp4', action='store_true'); ap.add_argument('--keep', action='store_true')
    a = ap.parse_args()
    venv = os.path.abspath(os.path.expanduser(a.venv)); py = os.path.join(venv, 'bin', 'python')
    if not os.path.isfile(py) or not os.path.isfile(os.path.join(a.fixture, 'project.json')):
        print('缺 venv（%s）或夾具（%s）' % (py, a.fixture)); sys.exit(2)
    work = os.path.abspath(a.work) if a.work else tempfile.mkdtemp(prefix='k4.')
    os.makedirs(work, exist_ok=True)
    print('K4（無頭）公開版沒有 atro-alg；暫存 %s' % work)
    try:
        body(a, work, venv, py)
    finally:
        if a.keep: print('暫存保留：%s' % work)
        else: shutil.rmtree(work, ignore_errors=True)
    n = {k: sum(1 for r in ROWS if r[0] == k) for k in ('PASS', 'WARN', 'FAIL', 'SKIP')}
    print('結果：PASS %(PASS)d／WARN %(WARN)d／FAIL %(FAIL)d／SKIP %(SKIP)d' % n)
    sys.exit(1 if n['FAIL'] else 0)


def body(a, work, venv, py):
    # ── 準備：公開樹、真的 atro-alg、專案副本、隔離家目錄 ──
    pub = os.path.join(work, 'pub')
    rc, out, t = run([sys.executable, '-I', os.path.join(ROOT, 'tools', 'public_export', 'export.py'), '--dest', pub,
                      '--report', os.path.join(work, 'export.md'), '--no-commit', '--force'], dict(os.environ), ROOT)
    if rc != 0: add('FAIL', '匯出公開樹', tail(out)); return
    m = re.search(r'漏網 (\d+)', out)
    add('PASS', '匯出公開樹', '完成（掃描漏網 %s 筆，由 k2_check 判定）' % (m.group(1) if m else '?'), t)
    if os.path.exists(os.path.join(pub, 'rust')) or os.path.exists(os.path.join(pub, 'core', 'speaker_switch.py')):
        add('FAIL', '公開樹內容', '公開樹還有 rust/ 或保密模組，下面的測試不成立'); return

    alg = a.alg
    if not alg:
        env = dict(os.environ, CARGO_TARGET_DIR=os.path.join(work, 'cargo'), PATH=os.path.expanduser('~/.cargo/bin') + os.pathsep + os.environ.get('PATH', ''))
        rc, out, t = run(['cargo', 'build', '--release', '-p', 'atro-alg'], env, os.path.join(ROOT, 'rust'))
        alg = os.path.join(work, 'cargo', 'release', 'atro-alg')
        if rc != 0: add('FAIL', '編譯 atro-alg', tail(out)); return
        add('PASS', '編譯 atro-alg', 'cargo build --release 完成', t)
    alg = os.path.abspath(os.path.expanduser(alg))
    if not os.path.isfile(alg): add('FAIL', 'atro-alg', '找不到 %s' % alg); return

    fixture = os.path.abspath(a.fixture)
    proj = os.path.join(work, '專案')
    if subprocess.run(['cp', '-cR', fixture, proj]).returncode != 0: add('FAIL', '專案副本', 'cp -cR 失敗'); return
    n = 0
    for r, _, fs in os.walk(proj):                                      # 副本裡指回夾具的絕對路徑改指副本（絕不寫到夾具）
        for f in fs:
            if not f.endswith(('.json', '.edl', '.src')): continue
            p = os.path.join(r, f)
            with open(p, 'rb') as fh: d = fh.read()
            if fixture.encode() in d:
                st = os.stat(p)
                with open(p, 'wb') as fh: fh.write(d.replace(fixture.encode(), proj.encode()))
                os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns)); n += 1
    add('PASS', '專案副本', 'cp -cR 夾具，改寫 %d 個檔裡的絕對路徑' % n)

    home, edh = os.path.join(work, 'home'), os.path.join(work, 'editdesk_home')
    os.makedirs(home); os.makedirs(edh)
    os.symlink(venv, os.path.join(edh, 'venv'))                          # tools.json 的 @app/venv
    base = {'HOME': home, 'CFFIXED_USER_HOME': home, 'EDITDESK_HOME': edh, 'PATH': '/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin',
            'LANG': 'zh_TW.UTF-8', 'TMPDIR': work, 'PYTHONDONTWRITEBYTECODE': '1', 'HF_HUB_OFFLINE': '1'}
    off = dict(base, EDITDESK_ALG_BIN=NOALG)
    on = dict(base, EDITDESK_ALG_BIN=alg)
    pipe = [py, '-I', '-X', 'utf8', os.path.join(pub, 'core', 'run_pipeline.py'), '--project', proj]

    # ── E-4 沒有 atro-alg 也能輸出（用夾具既有的剪輯清單）──
    for sid, label in (('project', 'E-4 交棒檔'),) + ((('mp4', 'E-4 MP4'),) if a.mp4 else ()):
        t_start = time.time() - 2
        rc, out, t = run(pipe + ['--only', sid], off, pub, timeout=7200)
        rec = step_rec(proj, sid)
        fresh = [os.path.relpath(os.path.join(r, f), proj) for r, _, fs in os.walk(proj) for f in fs
                 if f.lower().endswith(('.xml', '.fcpxml', '.mp4') if sid == 'mp4' else ('.xml', '.fcpxml')) and os.path.getmtime(os.path.join(r, f)) >= t_start]
        if rec.get('state') != 'done':
            add('FAIL', label, '狀態 %s：%s｜%s' % (rec.get('state'), rec.get('note'), tail(step_log(proj, sid))), t); continue
        if sid == 'mp4':
            v = [f for f in fresh if f.endswith('.mp4')]
            add('PASS' if v else 'FAIL', label, '產出 %s' % (' '.join(v) or '（沒有 mp4）'), t)
        else:
            x, f = [p for p in fresh if p.endswith('.xml')], [p for p in fresh if p.endswith('.fcpxml')]
            add('PASS' if x and f else 'FAIL', label, 'Premiere XML %d 個、FCPXML %d 個：%s' % (len(x), len(f), ' '.join(map(os.path.basename, x + f))), t)
    if not a.mp4: add('SKIP', 'E-4 MP4', '沒加 --mp4')

    # ── E-5 沒有 atro-alg：白話提示、不丟例外、不留半成品 ──
    for sid in STEPS:
        before = snapshot(proj)
        rc, out, t = run(pipe + ['--only', sid], off, pub)
        rec = step_rec(proj, sid); note = str(rec.get('note') or ''); changed = diff(before, snapshot(proj))
        bad = []
        if rec.get('state') != 'failed': bad.append('狀態是 %s（應 failed）' % rec.get('state'))
        if not rec.get('needs_alg'): bad.append('沒有 needs_alg')
        if not any(k in note for k in PLAIN): bad.append('沒有白話提示：%s' % note[:120])
        if 'Traceback (most recent call last)' in out: bad.append('有 Python traceback：%s' % tail(out))
        if changed: bad.append('動到專案檔：%s' % ' '.join(changed[:6]))
        add('FAIL' if bad else 'PASS', 'E-5 ' + sid, '；'.join(bad) if bad else 'failed＋needs_alg、提示「%s」、沒動到任何專案檔' % note[:60], t)
    # App／漏斗的入口（alg_prepare run <模組>）每支都要一樣乾淨
    with open(os.path.join(pub, 'core', 'alg_prepare.py'), encoding='utf-8') as fh:
        mods = re.findall(r"'(\w+)'", re.search(r'^MODULES = \((.*?)\)', fh.read(), re.S | re.M).group(1))
    before = snapshot(proj); bad = []; t0 = time.time()
    for mod in mods:
        rc, out, _ = run([py, '-I', '-X', 'utf8', os.path.join(pub, 'core', 'alg_prepare.py'), 'run', mod, '--project', proj], off, pub)
        if rc != 1 or 'Traceback' in out or not any(k in out for k in PLAIN): bad.append('%s rc%d %s' % (mod, rc, tail(out, 1)[:80]))
    changed = diff(before, snapshot(proj))
    if changed: bad.append('動到專案檔：%s' % ' '.join(changed[:6]))
    add('FAIL' if bad else 'PASS', 'E-5 alg_prepare', '；'.join(bad) if bad else '%d 支模組入口都回 rc1＋白話提示、沒動到專案檔' % len(mods), time.time() - t0)

    # ── E-6 放回 atro-alg：同一個入口可以跑 ──
    for sid in STEPS:
        rc, out, t = run(pipe + ['--only', sid], on, pub)
        rec = step_rec(proj, sid); log = step_log(proj, sid)
        ok = rec.get('state') == 'done' and rec.get('rc') == 0 and 'Traceback (most recent call last)' not in log
        add('PASS' if ok else 'FAIL', 'E-6 ' + sid, 'rc0、done' if ok else '狀態 %s rc %s：%s｜%s' % (rec.get('state'), rec.get('rc'), rec.get('note'), tail(log)), t)
        if ok and rec.get('needs_alg'):
            add('WARN', 'E-6 ' + sid, 'run_state.json 這步已完成，但上次失敗的 needs_alg=true 沒清掉（2026-12-07 時 desktop 沒有程式讀它，暫無影響）')
    rc, out, t = run([sys.executable, '-I', os.path.join(HERE, 'k3_check.py'), proj], dict(os.environ), ROOT)
    for l in out.splitlines(): print('    | ' + l)
    add('PASS' if rc == 0 else 'FAIL', 'K3（同一專案）', tail(out, 1), t)


if __name__ == '__main__':
    main()
