"""改講話者名稱，整個專案聯動（2026-11-02 作者：剪輯頁點兩下講話者可改名，全部要連動）。
python -I core\\rename_speaker.py --project <專案資料夾> --from 講話者1 --to 小安
做法：講話者名稱在專案裡就是「鍵」——project.json 的 podcast.speakers[].name、剪輯清單的 camera／speaker、proxies.json 的 key、
      logic.json 參數（如 talk.apply.interject.speaker）、逐字稿檔名 talk/transcript_<名>.json、音量檔 lv_<名>.json、lv_sync_cam_<名>.json。
      所以：走訪專案內所有 .json，把「字串值＝舊名」與「物件鍵＝舊名」都改成新名（只比對完全相等，不做子字串），
      檔名含 _<舊名>.json 的改名；project.json 先備份成 project.before_rename.json。review_table.html／cleanup_plan.md 這類報表不動。
輸出：JSON {ok, files_changed, files_renamed, values}"""
import json, os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJ, args = common.parse_project()
def opt(name, default=None): return args[args.index(name) + 1] if name in args else default
OLD, NEW = opt('--from', ''), (opt('--to', '') or '').strip()
def fail(msg, code=None): print(json.dumps(dict({'ok': False, 'error': msg}, **({'code': code} if code else {})), ensure_ascii=False)); sys.exit(1)
if not OLD or not NEW: fail('要給 --from 與 --to')
if OLD == NEW: fail('名稱沒變')
if re.search(r'[\\/:*?"<>|\r\n\t]', NEW) or NEW in ('.', '..') or len(NEW) > 24: fail('名稱不能有 \\ / : * ? " < > | 等符號，且 24 字以內')
if NEW.lower() in ('wide', 'mix'): fail('這個名稱保留給全景／主混音')
spec = common.load_spec(PROJ)
names = [s.get('name') for s in spec.get('podcast', {}).get('speakers', [])]
if OLD not in names: fail(common.msg('ex.232') % OLD, 'nospk')   # dual：畫面上的舊標籤（素材對應改過名、逐字稿還沒重分）；code 讓前端重載講者清單
if NEW in names: fail('已經有講話者叫「%s」' % NEW)
if common.family_locked(PROJ): fail(common.family_locked(PROJ))

shutil.copy2(os.path.join(PROJ, 'project.json'), os.path.join(PROJ, 'project.before_rename.json'))
SKIP_DIRS = {'run_logs', '_stale', '_mp4_segs', 'exports', common.FAMILY_DIR}   # 子專案開啟時自己重抄母專案的講話者
changed, renamed, values = [], [], 0


def walk(x, cnt):
    if isinstance(x, dict): return {(NEW if k == OLD else k): walk(v, cnt) for k, v in x.items()} if not _bump_keys(x, cnt) else {(NEW if k == OLD else k): walk(v, cnt) for k, v in x.items()}
    if isinstance(x, list): return [walk(v, cnt) for v in x]
    if isinstance(x, str) and x == OLD: cnt[0] += 1; return NEW
    return x


def _bump_keys(d, cnt):
    cnt[0] += sum(1 for k in d if k == OLD); return False


for root, dirs, files in os.walk(PROJ):
    dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
    for f in sorted(files):
        p = os.path.join(root, f)
        if f.endswith('.json') and f != 'project.before_rename.json':
            try: txt = open(p, encoding='utf-8').read(); d = json.loads(txt)
            except Exception: continue
            cnt = [0]; d2 = walk(d, cnt)
            if cnt[0]:
                indent = 1 if '\n' in txt.strip() else None
                common.save_json(p, d2, ensure_ascii=False, indent=indent)
                changed.append(os.path.relpath(p, PROJ)); values += cnt[0]
        if ('_' + OLD + '.') in f or f.endswith('_' + OLD):
            q = os.path.join(root, f.replace('_' + OLD, '_' + NEW, 1))
            if not os.path.exists(q): os.replace(p, q); renamed.append(os.path.relpath(q, PROJ))
print(json.dumps({'ok': True, 'from': OLD, 'to': NEW, **({'hint': common.msg('ex.233')} if re.search(r'[+＋]', NEW) else {}), 'files_changed': changed, 'files_renamed': renamed, 'values': values}, ensure_ascii=False))
