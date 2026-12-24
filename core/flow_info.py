"""給桌面版預覽頁的「流程」分頁：這個專案走哪條流程、有哪些步驟（id／名稱／種類／說明）。
python -I core\\flow_info.py --project <專案資料夾>  → stdout 一行 JSON {mode, name, steps:[{id,name,kind,help,button,hidden}], groups:[{id,name,steps,help}], exports:[{id,name}]}"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJ, args = common.parse_project()
spec = common.load_spec(PROJ); mode = common.mode(spec)
T = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logic_template.json'), encoding='utf-8'))
flow = T['flows'][mode]
steps = [{'id': s['id'], 'name': s['name'], 'kind': s.get('kind') or 'run', 'help': s.get('help', ''), 'button': s.get('button', ''), 'auto': s.get('auto', True) is not False, 'after': s.get('after', ''), 'locked': s.get('locked', ''), 'hidden': bool(s.get('hidden'))} for s in flow['steps']]
print(json.dumps({'mode': mode, 'name': flow.get('name', mode), 'steps': steps, 'groups': flow.get('groups', []), 'exports': [{'id': s['id'], 'name': s['name']} for s in flow.get('exports', [])]}, ensure_ascii=False))   # groups：AI自動分析分頁的群組鈕（#25）；hidden：專案設定藏起來的步驟，編輯器只放在「進階」
