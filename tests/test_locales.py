"""語言檔檢查（N3）：locales/zh-TW.json 是基準，en／ja 的鍵要是它的子集、佔位符一致；
缺的鍵一定要列在 locales/_known_gaps.json（＝待翻譯清單，畫面先回退繁中），沒列就紅；列了卻已經有翻譯也紅（清單要跟著更新）。
另外：_notes.json 的鍵都要存在、原始碼用到的 group 前綴都有鍵、載入器行為（node）。格式見 knowledge/設計_語言檔.md。"""
import json, os, re, subprocess, shutil, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); LD = os.path.join(ROOT, 'locales')
J = lambda f: json.load(open(os.path.join(LD, f), encoding='utf-8'))
PH = lambda s: sorted(re.findall(r'\{(\w+)\}', s))
errs = []
zh = J('zh-TW.json'); gaps = J('_known_gaps.json'); notes = J('_notes.json')   # _placeholder_exempt＝佔位符只在繁中有、譯文刻意不放的鍵（export.noApp：繁中帶軟體名稱，英日原文沒有）
for k, v in zh.items():
    if not isinstance(v, str) or not v: errs.append('zh-TW 空值或不是字串：' + k)
for lang in ('en', 'ja'):
    d = J(lang + '.json'); g = set(gaps.get(lang, []))
    for k, v in d.items():
        if k not in zh: errs.append('%s 多出 zh-TW 沒有的鍵：%s' % (lang, k))
        elif not isinstance(v, str) or not v: errs.append('%s 空值：%s' % (lang, k))
        elif PH(v) != PH(zh[k]) and k not in gaps.get('_placeholder_exempt', []): errs.append('%s 佔位符不一致 %s：%s vs %s' % (lang, k, PH(zh[k]), PH(v)))
    pre = tuple(p + '.' for p in gaps.get('_gap_prefixes', {}).get(lang, []))   # 整區還沒翻（N3b）：這些前綴底下沒有譯文的鍵算「待翻譯」，不是錯誤
    for k in zh:
        if k not in d and k not in g and not k.startswith(pre): errs.append('%s 缺 %s（補翻譯，或暫時列進 _known_gaps.json）' % (lang, k))
    for k in g:
        if k not in zh: errs.append('_known_gaps.%s 列了不存在的鍵：%s' % (lang, k))
        elif k in d: errs.append('_known_gaps.%s 已經有翻譯，請從清單移除：%s' % (lang, k))
for k in notes:
    if k not in zh: errs.append('_notes 的鍵不存在：' + k)
# 原始碼用到的 group 前綴
used = set()
SRC = ['desktop/main.js', 'desktop/side.html', 'desktop/export.html', 'core/logic_console.v3.template.html', 'desktop/preview.html', 'desktop/envcheck.html', 'desktop/setup.html', 'desktop/repair.html', 'desktop/boot.html', 'desktop/projlist.html', 'desktop/mediamap.html', 'desktop/syncalign.html', 'desktop/tasks.js', 'desktop/tlshared.js'] + ['desktop/reel/' + f for f in sorted(os.listdir(os.path.join(ROOT, 'desktop', 'reel'))) if f.endswith('.js')]
for rel in SRC:
    t = open(os.path.join(ROOT, rel), encoding='utf-8').read()
    used |= set(re.findall(r"(?:LC|LOC)\.group\('(\w[\w.]*\w)'", t)) | set(re.findall(r"LC\.group\('([\w.]+)' \+", t))
for pre in {u.rstrip('.') for u in used}:
    if not any(k.startswith(pre + '.') for k in zh): errs.append('原始碼用 group(%r) 但語言檔沒有這個前綴' % pre)
# 原始碼裡 LC.t('鍵') 的鍵都要在 zh-TW（打錯字畫面會顯示鍵名）
for rel in SRC:
    t = open(os.path.join(ROOT, rel), encoding='utf-8').read()
    for k in sorted(set(re.findall(r"\b(?:LC|LOC)\.t\('(\w[\w.-]*\w)'", t))):
        if k not in zh: errs.append('%s 用了 LC.t(%r) 但 zh-TW 沒有這個鍵' % (rel, k))
# i18n2：Python 端（core/*.py）取字 `_t('np.001')`／`common.msg('ex.001')`／`msg('cm.001')` 的鍵都要在 zh-TW；值是 %s／%d 格式，三語的格式符號必須一致（`msg(鍵) % 參數` 才不會炸）
import glob
_pf = lambda v: sorted(re.findall(r'%[-+0-9.#]*[sdfg]|%%', v))
_pk = set()
for f in glob.glob(os.path.join(ROOT, 'core', '*.py')):
    for k in re.findall(r"\b(?:_t|msg|common\.msg)\('((?:np|cm|ex)\.\d+)'\)", open(f, encoding='utf-8').read()): _pk.add((os.path.basename(f), k))
for f, k in sorted(_pk):
    if k not in zh: errs.append('%s 用了 msg(%r) 但 zh-TW 沒有這個鍵' % (f, k))
for k in [k for k in zh if re.match(r'(np|cm|ex)\.\d+$', k)]:
    for lang in ('en', 'ja'):
        v = J(lang + '.json').get(k)
        if v is not None and _pf(v) != _pf(zh[k]): errs.append('%s.%s 的 %% 格式符號跟繁中不一致' % (lang, k))
# 載入器
node = shutil.which('node')
if node:
    js = ("const L=require(%r);const c=L.create({'zh-TW':{'a.b':'x{n}','g.t.m':'M'},en:{'a.b':'E{n}'}});"
          "const r=[c.t('a.b',{n:1}),c.t('a.b',{n:2},'en'),c.t('a.b',{n:3},'ja'),c.t('zz'),JSON.stringify(c.group('g')),c.supports('zh'),c.supports('fr')];"
          "console.log(JSON.stringify(r))" % os.path.join(LD, 'i18n.js'))
    out = subprocess.run([node, '-e', js], capture_output=True, text=True).stdout.strip()
    if out != json.dumps(['x1', 'E2', 'x3', 'zz', '{"t":{"m":"M"}}', True, False], separators=(',', ':')): errs.append('載入器行為不對：' + out)
# fix52b：畫面字串不得殘留 {xxx} 佔位符。①包裝函式 `L = k => LOC.t('前綴.' + k)` 只收一個參數會吃掉 {app}（自動回報授權框就中過）→ 一律要轉傳參數
for rel in ['desktop/main.js']:   # 原生對話框沒有「取字串後再 fmt」的後置代換；頁面端（TRS／CXp）是刻意先取再代換，不掃
    t = open(os.path.join(ROOT, rel), encoding='utf-8').read()
    for m in re.finditer(r"=>\s*(?:LC|LOC)\.t\('[\w.]+'\s*\+\s*\w+\s*\)", t):
        errs.append('%s 有只收一個參數的 LOC.t 包裝（會吃掉 {app} 等佔位符，請改成 (k, p) => LOC.t(前綴 + k, p)）：%s' % (rel, m.group(0)))
# ②三語每個鍵：給齊它自己的佔位符後不得再殘留 {xxx}；沒給參數時 {app} 這類佔位符確實會殘留（確認偵測本身有效）
if node:
    js = ("const L=require(%r).create({'zh-TW':JSON.parse(require('fs').readFileSync(%r,'utf8')),en:JSON.parse(require('fs').readFileSync(%r,'utf8')),ja:JSON.parse(require('fs').readFileSync(%r,'utf8'))});"
          "const bad=[];for(const lg of ['zh-TW','en','ja'])for(const k of Object.keys(L.data['zh-TW'])){const raw=L.data[lg][k]||L.data['zh-TW'][k];const names=[...raw.matchAll(/\\{(\\w+)\\}/g)].map(m=>m[1]);const p={};names.forEach(n=>p[n]='X');if(/\\{\\w+\\}/.test(L.t(k,p,lg)))bad.push(lg+':'+k)}"
          "console.log(JSON.stringify([bad,/\\{app\\}/.test(L.t('autoreport.askLead',undefined,'zh-TW')),L.t('autoreport.askLead',{app:'Atro'},'zh-TW').includes('Atro 的 AI 助手')]))" % (os.path.join(LD, 'i18n.js'), os.path.join(LD, 'zh-TW.json'), os.path.join(LD, 'en.json'), os.path.join(LD, 'ja.json')))
    out = subprocess.run([node, '-e', js], capture_output=True, text=True).stdout.strip()
    if out != '[[],true,true]': errs.append('佔位符掃描：' + out)
if errs:
    print('✗ 語言檔檢查失敗 %d 項：' % len(errs)); [print('  ' + e) for e in errs[:40]]; sys.exit(1)
NT = set(gaps.get('_no_translate', []))   # i18nfix：刻意不譯（中文斷行詞表等，程式當資料用；理由見 _known_gaps._no_translate_note），不算待翻譯
todo = {l: sum(1 for k in zh if k not in J(l + '.json') and k not in NT) for l in ('en', 'ja')}   # 待翻譯＝沒有譯文、畫面回退繁中的鍵（含 _gap_prefixes 整區）
print('✓ 語言檔：zh-TW %d 鍵；en %d／ja %d；待翻譯 en %d／ja %d（回退繁中，非錯誤）；刻意不譯 %d；佔位符一致、前綴齊全' % (len(zh), len(J('en.json')), len(J('ja.json')), todo['en'], todo['ja'], len(NT)))
