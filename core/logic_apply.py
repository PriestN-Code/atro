"""把專案設定上改的內容（從網頁資料庫匯出的 JSON）合併進專案的 logic.json，並產生待辦清單給 Claude。
用法（由 Claude 在你說「套用邏輯」時執行；匯出用 ArtifactData 的 out_dir）：
  python -I core\\logic_apply.py --project <專案資料夾> --from <匯出資料夾>      （資料夾內有 modules\\*.json、stages\\*.json）
行為：
  - 有路徑的參數：寫進 logic.json 的 params（之後所有核心腳本讀專案設定時自動套用）；與 project.json 原值相同就移除覆蓋
  - 中文指令：記在 logic.json 的 modules，並列入 <專案>\\logic_pending.md，由 Claude 讀懂後改程式或參數
  - 選用模組（生成文本、多機剪輯…）的「這次要用」開關：記在 logic.json 的 features（{模組id: true/false}）
  - 大框說明：記在 logic.json 的 stages
  - 參數或開關有變：logic.json 的 stale_from 記下最早受影響的步驟，下次 run_pipeline 從那步重跑
  - --params-only（Kiri 本機版改值即存）：只處理 modules，不改 logic_pending.md
輸出：變更摘要。不會動 project.json。"""
import glob, json, os, sys, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8')
PROJ, args = common.parse_project()
src = args[args.index('--from') + 1]
T = common.load_json(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logic_template.json'))
tm = {m['id']: m for m in T['modules']}
base = common.load_json(os.path.join(PROJ, 'project.json'))
for _p, _v in common.load_habits(common.habits_mode(base)).items(): common.set_path(base, _p, _v)   # 剪輯習慣（2026-11-12）：專案設定顯示的是含習慣檔的值，比對基準也要含，否則存一次就把習慣值抄進 logic.json
if common.exp_switch_engine(common.get_path(common.load_spec(PROJ), 'podcast.switch.engine')) == 'content':   # content 引擎的原值不同：不然使用者存 4.0 秒／開全景轉場會被當成「跟原本一樣」刪掉
    for _k, _v in common.content_switch_over(PROJ, base, mine=set(common.load_habits(common.habits_mode(base)))).items(): common.set_path(base, 'podcast.switch.' + _k, _v)
lp = os.path.join(PROJ, 'logic.json')
logic = common.load_logic(PROJ) if os.path.exists(lp) else {}   # 檔壞了（寫到一半斷電、被改壞）＝換回備份或當成沒設定過（common.heal_json）；以前每次存設定都失敗「設定寫不進專案資料夾」
logic.setdefault('params', {}); _lp0 = dict(logic['params']); logic.setdefault('modules', {}); logic.setdefault('stages', {}); logic.setdefault('features', {})


def docs(coll):
    out = {}
    for f in glob.glob(os.path.join(src, coll, '*.json')):
        d = common.load_json(f)
        out[os.path.splitext(os.path.basename(f))[0]] = d.get('data', d) if isinstance(d, dict) else {}
    return out


changes, pending = [], []
flow = T['flows'][common.mode(base)]['steps']; flow_ids = [s['id'] for s in flow]


def mark_stale(mid):
    step = next((s for s in flow if mid in s['modules']), None)
    if not step: return
    sid = step.get('applies_at') or step['id']                      # 設定型步驟：實際在哪一步才用到
    if sid not in flow_ids: return                                  # 只在輸出時才用到（如多機排列 applies_at project：交棒／MP4 已移到輸出視窗、不在流程裡）→ 不算流程過期
    old = logic.get('stale_from')
    if old not in flow_ids or flow_ids.index(sid) < flow_ids.index(old): logic['stale_from'] = sid


for mid, d in docs('modules').items():
    m = tm.get(mid)
    if not m:
        continue
    n0 = len(changes)
    rec = logic['modules'].setdefault(mid, {})
    for i, p in enumerate(m['params']):
        k = 'p%d' % i
        if k not in (d.get('params') or {}):
            continue
        v = d['params'][k]
        if p.get('path') == 'language':                            # asrlang：專案語言是唯一設定——舊的分開設定清掉，不然會蓋回來
            for _k in common.LANG_LEGACY: logic['params'].pop(_k, None)
        if p.get('path'):
            orig = common.get_path(base, p['path'])
            old = logic['params'].get(p['path'], orig)
            if v == orig:
                if p['path'] in logic['params']:
                    del logic['params'][p['path']]; changes.append('還原 %s → %s' % (p['path'], orig))
            elif v != old:
                logic['params'][p['path']] = v; changes.append('%s：%s → %s' % (p['path'], old, v))
        else:
            rec.setdefault('params', {})[p['label']] = v
    if m.get('optional') and d.get('enabled') is not None:           # 這次要不要用（選用模組）
        if d['enabled'] != logic['features'].get(mid, bool(m.get('default_on'))):
            changes.append('%s：%s' % (m['name'], '這次使用' if d['enabled'] else '這次不使用'))
        logic['features'][mid] = bool(d['enabled'])
    if len(changes) > n0: mark_stale(mid)
    ins = (d.get('instructions') or '').strip()
    rec.update({'name': m['name'], 'instructions': ins, 'status': d.get('status'), 'note': d.get('note', ''), 'updated': d.get('updated')})
    if d.get('status') == 'pending' and ins:
        pending.append((mid, m['name'], ins, d.get('note', '')))
inbox = sorted(docs('inbox').items(), key=lambda kv: (kv[1] or {}).get('at', ''))        # 全域指令框（v3）：{text, step, at, status}
inbox = [(k, d) for k, d in inbox if (d or {}).get('status', 'pending') == 'pending' and (d or {}).get('text', '').strip()]
notes = sorted(docs('memory').items(), key=lambda kv: (kv[1] or {}).get('at', ''))         # 記憶畫面「記一筆」：{text, at, status}
notes = [(k, d) for k, d in notes if (d or {}).get('status', 'pending') == 'pending' and (d or {}).get('text', '').strip()]
for sid, d in docs('stages').items():
    if d.get('description'):
        logic['stages'][sid] = d['description']
FPS_BLOCK = None                                                     # exportsync 追加（12/17 小美）：已剪過的訪談改輸出 fps＝格數被讀錯 → 這兩項不寫、其他照存，結束碼 3＋白話原因
_eff = lambda k: logic['params'].get('output.' + k, common.get_path(base, 'output.' + k))
if any(p_ in logic['params'] or p_ in _lp0 for p_ in ('output.fps_num', 'output.fps_den')) and (logic['params'].get('output.fps_num'), logic['params'].get('output.fps_den')) != (_lp0.get('output.fps_num'), _lp0.get('output.fps_den')):
    FPS_BLOCK = common.fps_guard(PROJ, new=(_eff('fps_num') or 30, _eff('fps_den') or 1))
    if FPS_BLOCK:
        for k_ in ('output.fps_num', 'output.fps_den'):
            if k_ in _lp0: logic['params'][k_] = _lp0[k_]
            else: logic['params'].pop(k_, None)
        changes = [c for c in changes if not c.startswith(('output.fps_num', 'output.fps_den', '還原 output.fps'))]
logic['synced'] = dt.datetime.now().strftime('%Y-%m-%d %H:%M')
common.save_json(lp, logic, ensure_ascii=False, indent=1)
if FPS_BLOCK: sys.stderr.write(FPS_BLOCK + '\n'); print(FPS_BLOCK)
if '--params-only' in args:
    print('參數變更 %d 項：' % len(changes)); [print('  -', c) for c in changes]
    sys.exit(3 if FPS_BLOCK else 0)
with open(os.path.join(PROJ, 'logic_pending.md'), 'w', encoding='utf-8') as f:
    f.write('# 待套用的中文指令（%s）\n\n' % logic['synced'])
    for mid, name, ins, note in pending:
        f.write('## %s（%s）\n\n%s\n\n' % (name, mid, ins) + ('備註：%s\n\n' % note if note else ''))
    if inbox:
        f.write('# 對話框指令（inbox，處理完用 ArtifactData update 標 status=applied）\n\n')
        for k, d in inbox: f.write('- [%s] %s（步驟：%s，%s）\n' % (k, d['text'].strip().replace('\n', ' '), d.get('step') or '—', (d.get('at') or '')[:16]))
        f.write('\n')
    if notes:
        f.write('# 記憶待寫入 knowledge/（處理完標 status=applied）\n\n')
        for k, d in notes: f.write('- [%s] %s（%s）\n' % (k, d['text'].strip().replace('\n', ' '), (d.get('at') or '')[:16]))
        f.write('\n')
print('參數變更 %d 項：' % len(changes)); [print('  -', c) for c in changes]
print('待套用的中文指令 %d 條、對話框指令 %d 條、記憶待寫入 %d 條 → logic_pending.md' % (len(pending), len(inbox), len(notes))); [print('  -', p[1], ':', p[2][:50].replace('\n', ' ')) for p in pending]
if FPS_BLOCK: sys.exit(3)
