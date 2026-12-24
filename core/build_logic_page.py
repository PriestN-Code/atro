"""由模組模板＋專案目前設定產生「專案設定」網頁（v3：專案／剪／記憶 三個畫面，單一 HTML，資料內嵌）。
python -X utf8 core\\build_logic_page.py --project <專案資料夾>   →  <專案>\\logic_console.html
參數的『目前值』來自 project.json（已套用 logic.json 的覆蓋）；沒有路徑的參數用模板的預設值。
記憶畫面內嵌 knowledge/ 的檔案（建頁當下的內容）。流程定義在 logic_template.json 的 flows／screens。"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__)); ZONE = os.path.dirname(HERE)
PROJ, _ = common.parse_project()
common.migrate_asr_model(PROJ)                                  # asrst：開專案就把舊預設 large-v3 換掉，專案設定頁才顯示得對
spec = common.load_spec(PROJ)
T = common.load_json(os.path.join(HERE, 'logic_template.json'))
content_ = common.exp_switch_engine(common.get_path(spec, 'podcast.switch.engine')) == 'content'
if content_:   # 畫面顯示 content 引擎實際會用的值
    for k_, v_ in common.content_switch_over(PROJ, spec).items(): common.set_path(spec, 'podcast.switch.' + k_, v_)
for m in T['modules']:
    for p in m['params']:
        if (p.get('default_by_platform') or {}).get(common.platform_key()) is not None: p['default'] = p['default_by_platform'][common.platform_key()]   # 平台不同預設（逐字稿引擎：Windows 沒有 MLX → whisper）
        k_ = (p.get('path') or '').replace('podcast.switch.', '', 1)
        if content_ and k_ in common.CONTENT_SWITCH: p['default'] = common.CONTENT_SWITCH[k_]   # 「預設 N 秒」與簡易模式的基準跟著引擎走
        v = common.get_path(spec, p['path']) if p.get('path') else None
        p['value'] = v if v is not None else p.get('default', '')
T['project_name'] = spec.get('name', '')
T['cameras'] = [{'key': s['name'], 'name': s['name'], 'file': s['camera']} for s in common.get_path(spec, 'podcast.speakers', []) or [] if s.get('camera')]     # 軌道排列順序用
w_ = common.get_path(spec, 'podcast.wide') or {}
if w_.get('camera'): T['cameras'].insert(0, {'key': 'wide', 'name': '全景', 'file': w_['camera']})
T['project_dir'] = PROJ.replace('\\', '/')
md = (spec.get('media') or {}).get('dir', ''); T['media_dir'] = (md.get(common.platform_key()) if isinstance(md, dict) else md) or ''   # {windows, mac} 依平台取（原本固定取 windows，Mac 的「選擇…」起始資料夾會錯）
import datetime as _dt
bp = os.path.join(ZONE, 'brand.json')
T['brand'] = common.load_json(bp) if os.path.exists(bp) else {'name': 'Kiri', 'version': 'dev'}     # 品牌／授權設定（brand.json）
T['version'] = 'v' + str(T['brand'].get('version', '')); T['built'] = _dt.datetime.now().strftime('%Y-%m-%d %H:%M')
T['subtitle'] = '專案：%s。改參數會自動存檔並標「待套用」；對 Claude 說「套用邏輯」就寫進專案。' % spec.get('name', '')
KT = {'rules.md': '規則（已驗證）', 'gotchas.md': '踩坑', 'decisions.log': '決定紀錄', 'privacy.md': '護欄與隱私'}
T['knowledge'] = []
for name in T.get('screens', {}).get('memory', {}).get('files', []):
    f = os.path.join(ZONE, 'knowledge', name)
    if os.path.exists(f):
        txt = open(f, encoding='utf-8').read()
        if name == 'decisions.log':                                    # 只嵌最後 60 條，避免頁面太大
            lines = txt.splitlines(); head = [l for l in lines[:4]]; items = [l for l in lines if l.startswith('- ')]
            txt = '\n'.join(head + ['（只顯示最近 %d 條，共 %d 條）' % (min(60, len(items)), len(items)), ''] + items[-60:])
        T['knowledge'].append({'name': name, 'title': KT.get(name, name), 'text': txt})
data = json.dumps(T, ensure_ascii=False).replace('</', '<\\/')
tpl = open(os.path.join(HERE, 'logic_console.v3.template.html'), encoding='utf-8').read()
out = os.path.join(PROJ, 'logic_console.html')
def _locales():
    """語言檔（locales/*.json）內嵌進頁面：只帶指令台用到的 settings.*／con.*／flow.* 鍵；載入器 locales/i18n.js 原樣內嵌（與桌面共用同一份）。"""
    ld = os.path.join(ZONE, 'locales'); d = {}
    try:
        for f in sorted(os.listdir(ld)):
            if f.endswith('.json') and not f.startswith('_'):
                d[f[:-5]] = {k: v for k, v in common.load_json(os.path.join(ld, f)).items() if k.startswith(('settings.', 'con.', 'flow.'))}   # con.*＝原模板內嵌 I18N 表（i18nfix）；flow.x.*＝流程定義的步驟名／模組名譯文（i18n2，模板讀取時依介面語言換）
        js = open(os.path.join(ld, 'i18n.js'), encoding='utf-8').read().replace('</', '<\\/')
    except OSError:
        return '{}', ''
    return json.dumps(d, ensure_ascii=False).replace('</', '<\\/'), js
_loc, _locjs = _locales()
open(out, 'w', encoding='utf-8').write(tpl.replace('/*DATA*/', data).replace('/*LOCALES*/', _loc).replace('/*LOCALE_JS*/', _locjs))
fl = T.get('flows', {})
print('已產生', out, '|', ' / '.join('%s %d 步＋輸出 %d 項' % (f['name'], len(f['steps']), len(f.get('exports', []))) for f in fl.values()), '| 記憶檔', len(T['knowledge']), '|', round(os.path.getsize(out) / 1024), 'KB')
