#!/usr/bin/env python3
"""S7：素材搬家 → 重新連結 → 重新輸出（含「有子專案/正片」的家族版）。無頭，用 App 同一個入口 core/new_project.py --relink-*。
python3 -I tools/release/s7_relink.py [--work 暫存夾] [--no-rename] [--make-fixture 資料夾] [--keep] [--json 結果檔]（其餘同 s1_pubcmp）
做法：小安夾具 APFS clone（素材放在專案外）→ 清理／切點／套用／字幕／交棒 → 家族交棒產正片並輸出
      → 素材夾搬到另一個路徑（含空白與中文）、一台特寫改名 → 確認離線 → 掃描 → 套用 → 驗路徑 → 母子專案重產交棒檔。
--make-fixture DIR：做到「素材已搬走」就停，留下給 Electron 的 EDITDESK_RELINKTEST 用的夾具（DIR 要不存在）。
結束碼：0＝PASS、1＝FAIL。"""
import glob, os, re, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.dont_write_bytecode = True
from s1_pubcmp import (ZONE, PROJ_NAME, Run, base_parser, find_alg, clone_project, check_xml, handoff_files, text_files, norm_text, rj, wj)

CAM_A, CAM_B, NEW_A = '20260821_FX3_A7734.MP4', '20260821_FX3_B7733.MP4', '小安特寫.MP4'


def edl_refs(proj):
    """preview/*.edl 裡的 %長度%路徑：回 (總數, 壞掉的清單)。長度不符或檔案不在＝壞。"""
    n, bad = 0, []
    for f in glob.glob(os.path.join(glob.escape(proj), 'preview', '*.edl')):
        b = open(f, 'rb').read()
        for m in re.finditer(rb'%(\d+)%', b):
            p = b[m.end():m.end() + int(m.group(1))]; n += 1
            after = b[m.end() + len(p):m.end() + len(p) + 1]
            s = p.decode('utf-8', 'replace')
            if after not in (b',', b'\n', b'') or not os.path.exists(s if os.path.isabs(s) else os.path.join(os.path.dirname(f), s)): bad.append('%s: %s' % (os.path.basename(f), s[-60:]))
    return n, bad


def exports_snapshot(proj, subs):
    """交棒檔內容（路徑正規化後）：搬家前後除了素材位置以外應該一樣。"""
    out = {}
    for f in handoff_files(proj):
        t = norm_text(open(f, encoding='utf-8').read(), proj)
        for a, b in subs: t = t.replace(a, b)
        out[os.path.basename(f)] = re.sub(r'uid="[0-9A-Fa-f-]{32,36}"', 'uid="<UID>"', t)
    return out


def subs_for(media, cam_a):
    from urllib.parse import quote
    s = []
    for a in (os.path.join(media, cam_a),): s += [(a, '<CAM_A>'), (quote(a, safe='/'), '<CAM_A>')]
    s += [(media, '<MEDIA>'), (quote(media, safe='/'), '<MEDIA>'), (cam_a, '<CAM_A名>'), (quote(cam_a), '<CAM_A名>'), (os.path.splitext(cam_a)[0], '<CAM_A主檔名>'), (quote(os.path.splitext(cam_a)[0]), '<CAM_A主檔名>')]
    return s


def main():
    ap = base_parser('S7 素材搬家')
    ap.add_argument('--no-rename', action='store_true', help='只搬資料夾，不改任何檔名')
    ap.add_argument('--make-fixture', help='做出 RELINKTEST 用的「素材已搬走」夾具到這個資料夾後停止')
    a = ap.parse_args()
    if a.make_fixture:
        a.work = os.path.abspath(a.make_fixture)
        if os.path.exists(a.work): raise SystemExit('--make-fixture 的資料夾已存在：' + a.work)
        a.keep = True
    R = Run(a, 's7'); alg = find_alg(a.alg)
    env = R.env('s7', EDITDESK_ALG_BIN=alg)
    core = lambda script, *x, **kw: R.core(ZONE, env, script, *x, **kw)
    cli = lambda P, *x, **kw: R.cli(ZONE, env, *x, '--project', P, **kw)
    try:
        P = os.path.join(R.work, 'proj', PROJ_NAME); C = os.path.join(P, '子專案', '正片')
        old = os.path.join(R.work, '舊位置', '小安素材')
        clone_project(a.fixture, P, media_at=old)
        for s in ('captions', 'switch', 'cleanup', 'cuts', 'apply_cuts', 'project'): R.step(ZONE, env, P, s, tag='搬家前:')
        core('edl_build.py', '--project', P, label='搬家前:edl_build')
        res = cli(P, '--family-handoff', '--mode', 'new', label='家族交棒（建正片）')
        R.check('家族交棒建出 子專案/正片', os.path.isfile(os.path.join(C, 'project.json')), '%s 段' % res.get('clips'))
        core('reel_xml.py', '--project', C, '--format', 'both', label='搬家前:正片 XML')
        check_xml(R, '搬家前 訪談', handoff_files(P), must=old)
        check_xml(R, '搬家前 正片', handoff_files(C), must=old)
        items = cli(P, '--relink-items')['items']
        R.check('搬家前素材全部在線', items and all(i['exists'] for i in items), '%d 個素材' % len(items))
        before = (exports_snapshot(P, subs_for(old, CAM_A)), exports_snapshot(C, subs_for(old, CAM_A)))

        # ---- 搬家 ----
        newroot = os.path.join(R.work, '新位置'); new = os.path.join(newroot, '小安素材') if a.make_fixture else os.path.join(newroot, '外接碟 T7', '小安素材')
        os.makedirs(os.path.dirname(new), exist_ok=True); os.rename(old, new)
        cam_a = CAM_A
        if not a.no_rename:
            cam_a = NEW_A; os.rename(os.path.join(new, CAM_A), os.path.join(new, NEW_A))
        if a.make_fixture:
            R.check('RELINKTEST 夾具就緒', True, '見下方指令')
            print('EDITDESK_RELINKTEST=%s\nEDITDESK_PROJECT=%s\nEDITDESK_RL_WRONG=%s' % (newroot, P, os.path.join(new, CAM_B)))
            sys.exit(R.finish())
        off = cli(P, '--relink-items')['items']
        R.check('搬走後全部離線', off and not any(i['exists'] for i in off), '%d／%d 離線' % (sum(not i['exists'] for i in off), len(off)))

        # ---- 掃描、套用 ----
        sc = cli(P, '--relink-scan', newroot, label='relink-scan')
        rows = sc['rows']
        for r in rows: print('  %s → %s（%s、%s、%s）' % (r['name'], os.path.basename(r['new']) or '找不到', r['how'], r['fp'], r['score']))
        R.check('掃描：每個離線素材都配到且聲音吻合', len(rows) == len(off) and all(r['state'] == 'ok' for r in rows), '%d 列' % len(rows))
        a_row = next((r for r in rows if r['name'] == CAM_A), None)
        R.check('改名那支配到對的檔', a_row and os.path.basename(a_row['new']) == cam_a, a_row and os.path.basename(a_row['new']))
        if a_row:
            wrong = cli(P, '--relink-check', a_row['old'], '--file', os.path.join(new, CAM_B), label='relink-check（故意選錯）')
            print('  故意把 %s 指給 A 機：state=%s score=%s fp=%s' % (CAM_B, wrong.get('state'), wrong.get('score'), wrong.get('fp')))
            R.check('選錯檔會判「對不上」', wrong.get('state') == 'diff', 'score %s' % wrong.get('score'))
        req = os.path.join(R.work, 'rows.json'); wj({'rows': [{'old': r['old'], 'new': r['new'], 'same': True} for r in rows]}, req)
        ap_ = cli(P, '--relink-apply', req, label='relink-apply')
        R.check('套用成功', ap_.get('ok') and ap_.get('n') == len(rows), '改寫 %d 檔、改名衍生檔 %d 個' % (len(ap_.get('changed') or []), len(ap_.get('renamed') or [])))

        # ---- 驗路徑 ----
        for tag, pp in (('母專案', P), ('正片', C)):
            j = rj(pp, 'project.json')
            R.check('%s project.json 指到新素材夾' % tag, j['media']['dir'] == new and os.path.exists(os.path.join(pp, 'project.json.bak')), j['media']['dir'])
        R.check('講話者機位檔名跟著改', rj(P, 'project.json')['podcast']['speakers'][0]['camera'] == cam_a, rj(P, 'project.json')['podcast']['speakers'][0]['camera'])
        on = cli(P, '--relink-items')['items']
        R.check('套用後全部在線', all(i['exists'] for i in on), '%d 個' % len(on))
        stale = stale_paths(P)
        R.check('專案檔裡沒有殘留舊路徑（不含 .bak、備份、紀錄、舊輸出、relinked 歷史）', not stale, stale[:6])
        n, bad = edl_refs(P)
        R.check('預覽 EDL（套用後、未重產）路徑與長度正確', n and not bad, '%d 個引用、壞 %d %s' % (n, len(bad), bad[:2]))
        ren = cli(C, '--family-sync', label='family-sync', ok=False)
        R.check('正片 family-sync 不出錯', not ren.get('error'), ren.get('error', ''))

        # ---- 重新輸出 ----
        shutil.rmtree(os.path.join(P, 'exports'), ignore_errors=True); shutil.rmtree(os.path.join(C, 'exports'), ignore_errors=True)
        core('apply_cuts.py', '--project', P, label='搬家後:apply_cuts')
        R.step(ZONE, env, P, 'project', tag='搬家後:')
        core('edl_build.py', '--project', P, label='搬家後:edl_build')
        core('reel_xml.py', '--project', C, '--format', 'both', label='搬家後:正片 XML')
        gone = [os.path.join(R.work, '舊位置')]
        check_xml(R, '搬家後 訪談', handoff_files(P), must=new, mustnot=gone)
        check_xml(R, '搬家後 正片', handoff_files(C), must=new, mustnot=gone)
        after = (exports_snapshot(P, subs_for(new, cam_a)), exports_snapshot(C, subs_for(new, cam_a)))
        for tag, x, y in (('訪談', before[0], after[0]), ('正片', before[1], after[1])):
            d = sorted(k for k in set(x) | set(y) if x.get(k) != y.get(k))
            for k in d:
                lx, ly = x.get(k, '').splitlines(), y.get(k, '').splitlines()
                i = next((i for i, (p, q) in enumerate(zip(lx, ly)) if p != q), min(len(lx), len(ly)))
                print('  %s %s 第 %d 行：%s ≠ %s' % (tag, k, i + 1, (lx[i:i + 1] or [''])[0].strip()[:110], (ly[i:i + 1] or [''])[0].strip()[:110]))
            R.check('%s交棒檔搬家前後只差素材位置' % tag, x and not d, d or '%d 檔一致' % len(x))
        n, bad = edl_refs(P)
        R.check('預覽 EDL（重產後）路徑與長度正確', n and not bad, '%d 個引用、壞 %d' % (n, len(bad)))
        chk = core('reel_data.py', '--project', C, '--no-thumbs', label='正片 reel_data')
        import json
        j = json.loads(chk.stdout)
        R.check('正片素材清單有東西（剪輯畫面開得出來）', j.get('media') and j.get('story'), '素材 %d、時間軸 %d 段' % (len(j.get('media') or []), len(j.get('story') or [])))
    except SystemExit: raise
    except Exception as e:
        R.check('腳本跑完', False, str(e)[-2500:])
    sys.exit(R.finish())


def stale_paths(proj):
    """還指著舊素材位置的檔（relink 自己留的歷史紀錄 project.json 的 relinked[] 不算）。"""
    out = []
    for f in text_files(proj):
        if f.endswith('.bak'): continue
        t = open(f, encoding='utf-8', errors='replace').read()
        if os.path.basename(f) == 'project.json':
            j = rj(f); j.pop('relinked', None)
            import json
            t = json.dumps(j, ensure_ascii=False)
        if '/舊位置/' in t: out.append(os.path.relpath(f, proj))
    return out


if __name__ == '__main__':
    main()
