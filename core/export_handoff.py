"""交棒剪輯軟體：用同一份 cutlist_final 產交換檔。Premiere Pro 與 DaVinci Resolve 共用 FCP7 XML（premiere_stack.xml）、Final Cut Pro 用 FCPXML。
python -I core/export_handoff.py --project <專案資料夾> [--cutlist 清單.json]
deliver.project.targets：清單，元素 premiere／resolve／fcp／fcp_mc（Final Cut 多機位版，2026-11-05）／otio（OpenTimelineIO .otio，DaVinci 等，2026-11-06）／capcut（剪映尚未支援，只印提示）。
沒有 targets 的舊專案依 deliver.project.output_type 換算：「只 Premiere XML」→premiere、「只 Final Cut FCPXML」→fcp、其他→兩者。輸出都在 <專案>/exports/。
交棒檢查（2026-11-13）：產完呼叫 core/handoff_check.py 檢查這次產出的 .fcpxml／.xml（素材路徑、範圍、幀率、聲道），有問題用白話說明、結束碼 1 擋下；
  Final Cut 版通過且本機有 Final Cut Pro → 自動 open -a 送進去（多機位版優先，不行就疊軌版）。
字幕（2026-11-08）：有 captions/captions.srt 就複製成 exports/<專案名>_captions.srt（＋.ass 樣式版）並印匯入方法——FCP7 XML／FCPXML 不內嵌字幕軌（Premiere 對 XML 字幕軌支援不穩），改附檔。"""
import os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8')
PROJ, args = common.parse_project()
spec = common.load_spec(PROJ)
HERE = os.path.dirname(os.path.abspath(__file__))
cl = common.cutlist_arg(PROJ, args[args.index('--cutlist') + 1]) if '--cutlist' in args else common.final_cutlist(PROJ)
if not os.path.exists(cl): sys.exit(common.no_cutlist_msg(PROJ, cl))
tg = common.get_path(spec, 'deliver.project.targets', None)
if not isinstance(tg, list) or not tg:
    t = str(common.get_path(spec, 'deliver.project.output_type', '') or '')
    tg = ['fcp', 'fcp_mc'] if t.startswith('只 Final Cut') else ['premiere'] if t.startswith('只 Premiere') else ['premiere', 'fcp', 'fcp_mc']   # 2026-11-12 作者：FCP 多機位版預設也要產
tg = [str(x) for x in tg]
jobs = []
if 'premiere' in tg or 'resolve' in tg:
    jobs.append(('＋'.join(n for k, n in [('premiere', 'Premiere Pro'), ('resolve', 'DaVinci Resolve')] if k in tg) + '（FCP7 XML，共用 premiere_stack.xml）', 'export_pr_stack.py'))
if 'fcp' in tg: jobs.append(('Final Cut Pro（FCPXML）', 'export_fcpxml.py'))
if 'fcp_mc' in tg: jobs.append(('Final Cut Pro 多機位（FCPXML multicam）', 'export_fcpxml.py', '--multicam'))
if 'otio' in tg: jobs.append(('OpenTimelineIO（DaVinci／其他）', 'export_otio.py'))
if 'capcut' in tg: print(common.msg('ex.073'), flush=True)
if not jobs: sys.exit(common.msg('ex.074'))
rc = 0; T0 = time.time() - 1; FAIL = []
for label, script, *extra in jobs:
    print('==', label, flush=True)
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(HERE, script), '--project', PROJ, '--cutlist', cl] + extra, cwd=os.path.dirname(HERE), stderr=subprocess.PIPE, encoding='utf-8', errors='replace')
    if r.stderr: print(r.stderr.rstrip(), flush=True)      # 失敗原因（sys.exit 的白話訊息）照常顯示
    if r.returncode: FAIL.append((label.split('（')[0], ' '.join(l.strip() for l in (r.stderr or '').strip().splitlines()[-2:])))
    rc = rc or r.returncode
# 退路（F5，2026-11-25）：多機位版沒做出來或檢查沒過，就補一份疊軌版（單軌版，規則同一套、最不容易出錯）
FALLBACK = []


def fallback_single(why):
    print(common.msg('ex.075') % why, flush=True)
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(HERE, 'export_fcpxml.py'), '--project', PROJ, '--cutlist', cl], cwd=os.path.dirname(HERE), stderr=subprocess.PIPE, encoding='utf-8', errors='replace')
    if r.stderr: print(r.stderr.rstrip(), flush=True)
    if r.returncode == 0: FALLBACK.append('已另外產出疊軌版：%s；疊軌版內容一樣，只是換機位要在時間軸上啟用／停用片段' % why)
    else: print(common.msg('ex.076'), flush=True)
    return r.returncode == 0


mc_failed = any(n.startswith('Final Cut Pro 多機位') for n, _m in FAIL)
if 'fcp_mc' in tg and 'fcp' not in tg and mc_failed and fallback_single('多機位版沒做出來') and all(n.startswith('Final Cut Pro 多機位') for n, _m in FAIL): rc = 0      # 只有多機位版失敗、疊軌版補上了＝降級成功（說明照印）
cap = os.path.join(PROJ, 'captions', 'captions.srt')
if os.path.exists(cap):
    import shutil
    nm = os.path.basename(os.path.normpath(PROJ)).split('_', 1)[-1] or 'output'; ex = os.path.join(PROJ, 'exports'); os.makedirs(ex, exist_ok=True)
    sys.path.insert(0, HERE); import caption_style
    try: trs = caption_style.tr_srt(PROJ)           # C4：字幕「翻譯英文內容」開關開＝輸出譯文版 SRT
    except Exception as e: trs = None; print(common.msg('ex.077'), e, flush=True)
    if trs is not None: caption_style.write_text(os.path.join(ex, nm + '_captions.srt'), trs)
    else: shutil.copyfile(cap, os.path.join(ex, nm + '_captions.srt'))
    if os.path.exists(cap[:-4] + '.ass'): shutil.copyfile(cap[:-4] + '.ass', os.path.join(ex, nm + '_captions.ass'))
    print(common.msg('ex.078') % nm, flush=True)
# 機位調色交棒（intcol，2026-11-30 作者批准計畫_訪談調色 §7 第 2 點）：每台機附一顆 .cube＋套用說明，素材照樣交原檔、XML 不寫調色（寫進 XML 要先實機試驗，見 內部開發報告）。
#   cube＝訪談 MP4 輸出用的同一顆（reel_text.color_cube：Log 還原→拉桿→預設→風格 LUT 整條烘成一顆，709 全範圍 RGB）。暈影不在 cube（畫布遮罩），說明裡提醒。
#   HDR 機位（HLG／PQ）一期不出 cube、只提示：Atro 是在自己色調映射後的 SDR 上調色，剪輯軟體的色調映射不同，同一顆套上去不會一樣。
#   沒有任何機位調色＝什麼都不產（交棒產物跟以前逐位元相同）；每次重產整個 <名>_luts 資料夾。
def cam_luts():
    import json, shutil, re as _re, reel_text, hdr_lut
    pc = common.get_path(spec, 'podcast', {}) or {}; cc = pc.get('cam_colors') or {}
    nm = os.path.basename(os.path.normpath(PROJ)).split('_', 1)[-1] or 'output'; ex = os.path.join(PROJ, 'exports'); d = os.path.join(ex, nm + '_luts')
    if os.path.isdir(d): shutil.rmtree(d, ignore_errors=True)
    if not cc: return
    labels = {}
    if (pc.get('wide') or {}).get('camera'): labels[pc['wide']['camera']] = '全景'
    for g in common.cam_groups(pc): labels.setdefault(g['source'], g['label'])
    ffp = common.load_tools().get('ffprobe', 'ffprobe'); rows, notes = [], []
    for main in sorted(cc, key=lambda k: list(labels).index(k) if k in labels else 99):
        c, lg = common.cam_color(pc, main); lab = labels.get(main, os.path.splitext(main)[0])
        try:
            st = json.loads(subprocess.run([ffp, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=color_transfer', '-of', 'json', common.source_path(spec, {'source': main})], capture_output=True, text=True, timeout=30).stdout or '{}')
            tr = ((st.get('streams') or [{}])[0]).get('color_transfer')
        except Exception: tr = None
        if hdr_lut.kind_of(tr):
            notes.append(common.msg('ex.079') % (lab, main)); continue
        n = reel_text.grade_only(reel_text.norm_color(c))
        p = reel_text.color_cube(n, lg, PROJ)
        if not p:
            if c and c.get('on') is False and not lg: notes.append(common.msg('ex.080') % (lab, main))
            elif n or lg: notes.append(common.msg('ex.081') % (lab, main))
            continue
        os.makedirs(d, exist_ok=True); fn = _re.sub(r'[\\/:*?"<>|]', '_', lab) + '.cube'
        shutil.copyfile(p, os.path.join(d, fn)); rows.append((lab, main, fn, bool(lg), reel_text.vig_amount(c) != 0))
    if not rows and not notes: return
    os.makedirs(d, exist_ok=True)
    L = ['Atro 機位調色 LUT（%s）' % time.strftime('%Y-%m-%d %H:%M'), '', '每台機一顆 .cube＝Atro 監視器與 MP4 輸出用的同一份調色（Log 還原→各拉桿→預設→風格 LUT，整條烘成一顆，Rec.709）。素材交的是原檔，請把 LUT 套在該機位那一軌的所有片段上。', '']
    for lab, main, fn, haslog, vig in rows:
        L.append('・%s（素材 %s）→ %s%s%s' % (lab, main, fn, '　〔含 Log 還原〕' if haslog else '', '　〔有暈影：不在 LUT 裡，請在剪輯軟體另外加〕' if vig else ''))
    for x in notes: L.append(common.msg('ex.082') + x)
    L += ['', '怎麼套：',
          '・Premiere Pro：選該軌全部片段 → Lumetri 顏色 › 基本校正 › 輸入 LUT › 瀏覽 → 選這顆 .cube（或建一個調整圖層只蓋那一軌）。',
          '・DaVinci Resolve：調色頁 → 該機位片段（可先用「片段群組」）→ 節點右鍵 › LUT › 這顆 .cube（先把 .cube 放進 Resolve 的 LUT 資料夾再「更新 LUT 清單」）。',
          '・Final Cut Pro：選該機位片段 → 效果 › 色彩 › 自訂 LUT → LUT › 選取自訂 LUT… → 這顆 .cube（多機位片段：在角度編輯器裡對那個角度套）。',
          '', '注意：',
          '・含 Log 還原的機位：LUT 裡已經做了 Log→709，剪輯軟體的自動色彩管理／Log 偵測要關掉（素材覆寫成 Rec.709），不然會還原兩次。',
          '・HDR 機位不附 LUT（見上）。',
          '・這份 LUT 照 Rec.709 全範圍烘；若剪輯軟體套上去跟 Atro 的 MP4 比明顯偏灰或偏暗，先檢查素材的資料範圍設定。']
    open(os.path.join(d, '套用說明.txt'), 'w', encoding='utf-8', newline='\n').write('\n'.join(L) + '\n')
    print(common.msg('ex.083') % (nm, len(rows)) + ''.join('\n   ⚠ ' + x for x in notes), flush=True)


try: cam_luts()
except Exception as e: print(common.msg('ex.084') % str(e)[:200], flush=True)
ex = os.path.join(PROJ, 'exports')
made = sorted(os.path.join(ex, n) for n in (os.listdir(ex) if os.path.isdir(ex) else []) if n.lower().endswith(('.fcpxml', '.xml')) and not n.startswith(('.', '_')) and os.path.getmtime(os.path.join(ex, n)) >= T0)   # 這次產出的交棒檔
if made:
    print(common.msg('ex.085'), flush=True)
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(HERE, 'handoff_check.py'), '--project', PROJ, '--open-fcp', '--files'] + made, cwd=os.path.dirname(HERE))
    rc = rc or r.returncode
    if r.returncode and 'fcp_mc' in tg and 'fcp' not in tg and not FALLBACK and fallback_single('多機位版檢查沒過'):
        made = sorted(set(made) | {os.path.join(ex, n) for n in os.listdir(ex) if n.lower().endswith('.fcpxml') and not n.endswith('_multicam.fcpxml') and os.path.getmtime(os.path.join(ex, n)) >= T0})
        print(common.msg('ex.086'), flush=True)
        r2 = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(HERE, 'handoff_check.py'), '--project', PROJ, '--open-fcp', '--files'] + made, cwd=os.path.dirname(HERE))
        rc = r2.returncode                                   # 疊軌版＋多機位版一起檢查：疊軌版能用＝不擋（handoff_check 規則）
for m in FALLBACK: print('⚠ ' + m, flush=True)
if FAIL and not (FALLBACK and rc == 0):                           # 最後一行＝失敗原因（run_pipeline 記成步驟的說明，輸出視窗顯示）
    by = {}
    for n, m in FAIL: by.setdefault(m, []).append(n)       # 同一個原因（例如外接碟沒接上）只講一次
    print(common.msg('ex.087') + common.msg('ex.010').join(common.msg('ex.088') % (common.msg('ex.017').join(ns), '——' + m if m else '') for m, ns in by.items()), flush=True)
sys.exit(rc)
