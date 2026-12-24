"""逐字稿外包校對（proof1，2026-12-01 作者批准；計畫 內部計畫文件）。
  python -I core/caption_proof.py --project <專案> --export [--mode cut|master] [--names] [--lang zh-TW|en|ja] [--fmt docx|txt|srt]
  python -I core/caption_proof.py --project <專案> --analyze <外包回傳檔> [--batch <批次>]
  python -I core/caption_proof.py --project <專案> --apply <請求.json>     請求＝{batch, picks:[{k, take:'ext'|'own', text?}]}
  python -I core/caption_proof.py --project <專案> --save <請求.json>      審到一半的勾選＝{batch, sha, state:{k:{...}}}
  python -I core/caption_proof.py --project <專案> --undo                 （整批復原＝transcript_edit.py undo＋重產字幕＋更新交棒 SRT）
  python -I core/caption_proof.py --project <專案> --ext <外部 SRT> [--out <路徑>]   （第二期：PR／FCP 匯出的字幕只換字）
最後一行印 JSON（{ok…} 或 {error: 代碼, msg: 白話}；畫面用 prev.proof.err.<代碼> 三語顯示）。

做法（計畫 §2～§5）：
  匯出＝先由 App 重產字幕；給外包 exports/<專案名>_<校對>_<MMDD-HHMM>/<專案名>_<校對>.srt（UTF-8 BOM＋CRLF，標準 SRT，不放隱藏 ID）＋說明檔；
        自己留 captions/proof/<批次>/base.json（每條＝哪幾個詞：講者、錄音機秒、當時顯示的字）＋sent.srt＋meta.json。
  比對＝第一層「快照 vs 外包」：先以條對位（沒動的條是錨點）、錨點之間的區塊接成一串逐字比 → 修正（哪幾個詞 → 改成什麼）＋分類；
        第二層「修正 vs 目前」：用講者＋詞起點毫秒（±2）找到現在同一批詞，三方比較（可直接套／已經一樣／衝突／同詞以外的改動自動合併）；
        找不到（重跑過逐字稿）＝前後文備援（同講者、±30 秒、唯一才套）。只看文字：時間碼、編號、斷行、逗號句號、空白都不算修改。
  套回＝寫入前再驗一次舊字 → 沿用 transcript_edit 的規則寫回詞（時間不動、詞尾藏的標點與開頭空白保留）→ 備份 → 復原紀錄算一筆 → 重產字幕 → 驗算 → 更新 exports 的 SRT（不重產 XML）。"""
import codecs, difflib, hashlib, json, os, re, shutil, subprocess, sys, time, zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape as _xesc
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common, caption_style

ZONE = os.path.dirname(HERE)
CTX = 8                                                # 前後文字數（備援找位置、比對檢視）
WIN_S = 30.0                                           # 備援：原本錄音時間 ±30 秒
GAP_MERGE = 2                                          # 同一條裡兩處修改只隔 ≤2 個字＝同一筆（避免重寫被拆成很多小「錯字」）
OK_KINDS = ('typo', 'word', 'minor', 'punct')          # 預設打勾的分類（計畫 §4.3；門檻集中在 classify，R1）
MSG = {'nocap': '還沒有字幕：先按「產生字幕」', 'nobatch': '找不到對應的匯出紀錄：先匯出一份外包校對檔', 'enc': '這份檔案讀不出文字（編碼不認得或檔案壞了）',
       'empty': '這份檔案裡沒有字幕文字', 'lowsim': '這份跟匯出的差太多，可能不是同一份', 'noreview': '找不到這次的比對結果，請重新匯入', 'nofile': '找不到檔案',
       'nohist': '沒有可復原的校對', 'build': '字幕重產失敗',
       'gdoc': '這是 Google 文件的捷徑檔，不是內容。請在 Google 文件選「檔案 → 下載 → Microsoft Word (.docx)」再匯入', 'baddoc': '這份 Word 檔打不開（檔案壞了或不是 .docx）'}


class ProofError(Exception):
    def __init__(self, code, **kw): super().__init__(code); self.code = code; self.kw = kw


def err(code, **kw): return dict({'ok': False, 'error': code, 'msg': MSG.get(code, code)}, **kw)


# ---------- 文字正規化（只為了比，不改任何存檔；§4.1）----------
_TAG = re.compile(r'\{[^}]*\}|<[^>]*>')
_WS = re.compile(r'\s+')
_FOLD = str.maketrans({'‘': "'", '’': "'", '‚': "'", 'ʼ': "'", '“': '"', '”': '"', '„': '"', '…': '...', '\u200b': '', '\ufeff': ''})   # Google 文件的智慧引號／刪節號自動換：比的時候先攤平
def norm(s): return _WS.sub('', caption_style.DROP.sub('', _TAG.sub('', str(s or '').translate(_FOLD))))


def ms(t): return int(round(float(t) * 1000))


def proj_name(proj): return os.path.basename(os.path.normpath(proj)).split('_', 1)[-1] or 'output'


def pdir(proj, *a): return os.path.join(proj, 'captions', 'proof', *a)


def _loc(lang):
    out = {}
    for lg in ('zh-TW', lang):
        try: out.update(json.load(open(os.path.join(ZONE, 'locales', lg + '.json'), encoding='utf-8')))
        except Exception: pass
    return out


def tr(lang, k, **p):
    s = _loc(lang).get('prev.proof.' + k, k)
    for a, b in p.items(): s = s.replace('{%s}' % a, str(b))
    return s


def readme_name(lang): return tr(lang, 'file.readme') + '.txt'


# ---------- 讀檔 ----------
def decode(b):
    """BOM → UTF-8 → UTF-16（沒 BOM，看 0 位元組）→ Big5（cp950）。都不行＝ProofError('enc')。回 (文字, 編碼名)。"""
    if b.startswith(codecs.BOM_UTF8): return b[3:].decode('utf-8', 'replace'), 'utf-8-sig'
    if b.startswith(codecs.BOM_UTF16_LE) or b.startswith(codecs.BOM_UTF16_BE): return b.decode('utf-16'), 'utf-16'
    if len(b) >= 4 and b[1::2].count(0) > len(b) // 4:
        try: return b.decode('utf-16-le'), 'utf-16-le'
        except Exception: pass
    if len(b) >= 4 and b[0::2].count(0) > len(b) // 4:
        try: return b.decode('utf-16-be'), 'utf-16-be'
        except Exception: pass
    try: return b.decode('utf-8'), 'utf-8'
    except Exception: pass
    try:
        t = b.decode('cp950')
        if sum(1 for c in t if 0x4E00 <= ord(c) <= 0x9FFF) >= max(1, len(t) // 20): return t, 'big5'
    except Exception: pass
    raise ProofError('enc')


_TC = re.compile(r'(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)')   # 標準 SRT（第二期 ext_update 讀 PR／FCP 的檔用）
# Google 文件／Word 會自動改的符號：全形數字與冒號、箭頭變 → 或長破折號、毫秒前的逗號變句點或全形逗號 → 讀回傳檔時都認
_N = r'([0-9０-９]{1,3})'; _COL = r'\s*[:：∶﹕]\s*'; _MS = r'\s*[,.，．。]\s*'
_ARW = r'\s*(?:[-–—−‐‑－]{1,3}\s*[>＞›»]|[→⟶⇒⟹➔➜➝➞▶]|[-–—−‐‑－]{1,3}|[~～〜])\s*'
_TCL = re.compile(_N + _COL + _N + _COL + _N + _MS + r'([0-9０-９]{1,3})' + _ARW + _N + _COL + _N + _COL + _N + _MS + r'([0-9０-９]{1,3})')
_MARK = re.compile(r'(?:[?？]{2,}|[#＃]{2,})\s*$')
_SEPS = r'[\s｜|¦│]'                                    # 編號｜時間碼｜（講者）｜文字 的分隔（貼進記事本／表格再貼回來，可能變成空白或 tab）
_LS = re.compile(r'[\x0b\x0c  \x85]')          # Google 文件的軟換行（下載純文字＝\x0b）
_SPK = re.compile(r'^[（(\[【［][^（）()\[\]【】［］｜|]{1,24}[）)\]】］]\s*[｜|¦│\t]\s*')


def _tcsec(g):
    f = lambda x: str(x).strip(); fr = lambda x: f(x).ljust(3, '0')[:3]
    return (int(f(g[0])) * 3600 + int(f(g[1])) * 60 + int(f(g[2])) + int(fr(g[3])) / 1000, int(f(g[4])) * 3600 + int(f(g[5])) * 60 + int(f(g[6])) + int(fr(g[7])) / 1000)


def parse_text(txt, speakers=()):
    """SRT／文件文字（編號｜時間碼｜（講者）｜字幕文字，一條一段）／純文字 → [{s, e, text, flags, lines}]。
    拿掉樣式標籤、講者名（方括號或全形括號；文件格式的「（講者）｜」）、行尾 ??（不確定）／##（建議刪）；
    時間碼容忍全形冒號、→、長破折號、毫秒前句點；編號被 Google 文件自動清單吃掉也行（沒有編號就只看時間碼）。"""
    txt = _LS.sub('\n', txt.replace('\r\n', '\n').replace('\r', '\n').lstrip('﻿'))
    sp = [re.escape(n) for n in speakers if n]
    pre = re.compile(r'^\s*[\[【［（(]\s*(?:%s)\s*[\]】］）)]\s*' % '|'.join(sp)) if sp else None
    out = []
    def add(lines, s=None, e=None):
        L = [_TAG.sub('', l).strip() for l in lines]
        if pre: L = [pre.sub('', l) for l in L]
        L = [l for l in L if l]
        flags = []
        while L:
            m = _MARK.search(L[-1])
            if not m: break
            flags.append('del' if m.group(0).strip()[0] in '#＃' else 'unsure'); L[-1] = L[-1][:m.start()].rstrip()
            if not L[-1]: L.pop()
        if L or flags: out.append({'s': s, 'e': e, 'text': ''.join(L), 'lines': L, 'flags': sorted(set(flags))})
    def rest_of(r):                                       # 時間碼後面同一行的字（文件格式）：去分隔、去「（講者）｜」
        r = re.sub(r'^%s+' % _SEPS, '', r)
        r = _SPK.sub('', r); return re.sub(r'^%s+' % _SEPS, '', r)
    if _TCL.search(txt):
        cur = None
        for line in txt.split('\n'):
            m = _TCL.search(line)
            if m:
                if cur is not None:
                    while not cur['inl'] and cur['L'] and re.fullmatch(r'\s*\d+\s*', cur['L'][-1] or ''): cur['L'].pop()   # SRT：下一條的編號行
                    add(cur['L'], cur['s'], cur['e'])
                s0, e0 = _tcsec(m.groups()); first = rest_of(line[m.end():]); lead = line[:m.start()].strip(' \t｜|')
                cur = {'s': s0, 'e': e0, 'L': [first] if first else [], 'inl': bool(first or lead)}
            elif cur is not None: cur['L'].append(line)
        if cur is not None:
            while not cur['inl'] and cur['L'] and re.fullmatch(r'\s*\d+\s*', cur['L'][-1] or ''): cur['L'].pop()
            add(cur['L'], cur['s'], cur['e'])
    else:
        for line in txt.split('\n'):
            if line.strip(): add([line])
    return out


# ---------- Word（.docx）讀：Google 文件「下載 → Microsoft Word」----------
_W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def _ptext(p):
    """一個 w:p 的文字：w:t 串起來、w:tab→tab、w:br／w:cr→換行、w:noBreakHyphen→-；刪除線追蹤變更（w:delText）本來就不是 w:t；自動清單的編號不在文字裡"""
    o = []
    for e in p.iter():
        t = e.tag
        if t == _W + 't': o.append(e.text or '')
        elif t == _W + 'tab': o.append('\t')
        elif t in (_W + 'br', _W + 'cr'): o.append('\n')
        elif t == _W + 'noBreakHyphen': o.append('-')
    return ''.join(o)


def docx_text(b):
    try:
        z = zipfile.ZipFile(__import__('io').BytesIO(b)); root = ET.fromstring(z.read('word/document.xml'))
    except Exception: raise ProofError('baddoc')
    out = []
    def walk(el):
        for c in el:
            if c.tag == _W + 'p': out.append(_ptext(c))
            elif c.tag == _W + 'tbl':                      # 表格：一列＝一行，欄之間用 ｜（編號｜時間碼｜講者｜文字 兩欄版也能讀）
                for tr in c.iter(_W + 'tr'):
                    cells = [' '.join(_ptext(p) for p in tc.iter(_W + 'p')).strip() for tc in tr if tc.tag == _W + 'tc']
                    out.append('｜'.join(x for x in cells))
            elif c.tag in (_W + 'sdt', _W + 'sdtContent', _W + 'body', _W + 'customXml', _W + 'ins', _W + 'smartTag'): walk(c)
    walk(root.find(_W + 'body') if root.find(_W + 'body') is not None else root)
    return '\n'.join(out)


def read_proof(path, speakers=()):
    if not os.path.exists(path): raise ProofError('nofile')
    b = open(path, 'rb').read()
    if path.lower().endswith('.gdoc'): raise ProofError('gdoc')
    if b[:4] == b'PK\x03\x04': txt, enc = docx_text(b), 'docx'      # Word（Google 文件「下載→Microsoft Word」）：認檔頭不認副檔名
    else: txt, enc = decode(b)
    blocks = parse_text(txt, speakers)
    if not any(norm(x['text']) for x in blocks) and not any(x['flags'] for x in blocks): raise ProofError('empty')
    return blocks, enc, hashlib.sha1(b).hexdigest()[:16]


# ---------- 快照／目前 ----------
def load_cur(proj):
    """目前的字：母版（含剪掉的）每個詞的顯示字＋目前輸出條看得到的詞。回 (master 條清單, visible {(講者, 毫秒)})"""
    C = os.path.join(proj, 'captions')
    try: master = common.load_json(os.path.join(C, 'captions_master.json')); cues = common.load_json(os.path.join(C, 'captions_cues.json'))
    except Exception: raise ProofError('nocap')
    vis = {((c.get('who') or [''])[0], ms(w[0])) for c in cues for w in c.get('wk') or []}
    cur = [{'who': (m.get('who') or [''])[0], 'wk': m.get('wk') or [], 'r': m.get('r0')} for m in master]
    return cur, vis


def snapshot(proj, mode):
    """匯出用：mode=cut＝目前時間軸上的條（節目秒）；master＝全部條（錄音機秒，含剪掉的）。→ [{i, id, who, s, e, lines, wk, cut}]"""
    C = os.path.join(proj, 'captions')
    try: master = common.load_json(os.path.join(C, 'captions_master.json')); cues = common.load_json(os.path.join(C, 'captions_cues.json'))
    except Exception: raise ProofError('nocap')
    out = []
    if mode == 'master':
        for m in master:
            if not m.get('wk'): continue
            out.append({'id': m['id'], 'who': m['who'][0], 's': m['r0'], 'e': m['r1'], 'lines': m.get('lines') or [''.join(w[2] for w in m['wk'])], 'wk': m['wk'], 'cut': m.get('cut', '')})
    else:
        cues = caption_style.sync_srt(proj, cues)
        for c in cues:
            if not c.get('wk'): continue
            out.append({'id': c.get('id', ''), 'who': c['who'][0], 's': c['s'], 'e': c['e'], 'lines': c.get('lines') or [''], 'wk': c['wk'], 'cut': ''})
    for n, c in enumerate(out, 1): c['i'] = n
    return out


def _srt(cues, names=False):
    ts = caption_style._srt_ts
    return '\r\n'.join('%d\r\n%s --> %s\r\n%s\r\n' % (c['i'], ts(c['s']), ts(c['e']), '\r\n'.join((('[%s] ' % c['who']) if names and k == 0 else '') + l.strip() for k, l in enumerate(c['lines']))) for c in cues)


FMTS = ('docx', 'txt', 'srt')
_CJK = re.compile(r'[぀-ヿ㐀-鿿豈-﫿＀-￯、-〿]')


def _join(lines):
    """一條的多行接成一行（文件格式一條一段）：兩邊有中日文就直接接，英文之間補一個空白"""
    o = ''
    for l in (x.strip() for x in lines):
        if not l: continue
        if o and not (_CJK.search(o[-1]) or _CJK.search(l[0])): o += ' '
        o += l
    return o


def _doc_lines(cues, names):
    """→ [(編號, 時間碼, 講者或空, [字幕各行])]：編號｜時間碼｜（講者）｜字幕文字"""
    ts = caption_style._srt_ts
    return [(c['i'], '%s --> %s' % (ts(c['s']), ts(c['e'])), c['who'] if names and c.get('who') else '', [l.strip() for l in c['lines'] if l.strip()] or ['']) for c in cues]


def _txt(cues, names=False):
    """記事本開得了、貼進 Google 文件一條一段不壞：每條一行「編號｜時間碼｜（講者）｜字幕文字」，CRLF"""
    return '\r\n'.join('｜'.join([str(i), tc] + (['（%s）' % who] if who else []) + [_join(L)]) for i, tc, who, L in _doc_lines(cues, names)) + '\r\n'


def _rpr(sz=None, color=None, bold=False, mono=False):
    x = ''
    if mono: x += '<w:rFonts w:ascii="Menlo" w:hAnsi="Menlo" w:cs="Menlo" w:eastAsia="Noto Sans TC"/>'
    if bold: x += '<w:b/><w:bCs/>'
    if color: x += '<w:color w:val="%s"/>' % color
    if sz: x += '<w:sz w:val="%d"/><w:szCs w:val="%d"/>' % (sz, sz)
    return '<w:rPr>%s</w:rPr>' % x if x else ''


def _run(t, **kw): return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (_rpr(**kw), _xesc(t))


def _docx_xml(title, head, cues, names):
    P = []
    P.append('<w:p><w:pPr><w:spacing w:after="120"/></w:pPr>%s</w:p>' % _run(title, sz=34, bold=True))
    for h in head: P.append('<w:p><w:pPr><w:spacing w:after="40" w:line="300" w:lineRule="auto"/></w:pPr>%s</w:p>' % _run(h, sz=19, color='555555'))
    P.append('<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="4" w:color="999999"/></w:pBdr><w:spacing w:after="200"/></w:pPr></w:p>')
    for i, tc, who, L in _doc_lines(cues, names):
        r = _run(str(i), sz=19, color='777777', bold=True, mono=True) + _run('｜', sz=19, color='999999') + _run(tc, sz=19, color='777777', mono=True) + _run('｜', sz=19, color='999999')
        if who: r += _run('（%s）' % who, sz=22, color='2F5D8C', bold=True) + _run('｜', sz=19, color='999999')
        r += '<w:r>%s%s</w:r>' % (_rpr(sz=24), '<w:br/>'.join('<w:t xml:space="preserve">%s</w:t>' % _xesc(l) for l in L))
        P.append('<w:p><w:pPr><w:keepLines/><w:spacing w:after="160" w:line="360" w:lineRule="auto"/></w:pPr>%s</w:p>' % r)
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    sect = '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>'
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document %s><w:body>%s%s</w:body></w:document>' % (ns, ''.join(P), sect)


def write_docx(path, title, head, cues, names=False):
    """最小 .docx（不依賴 python-docx）：Google 文件可直接上傳轉成 Google 文件、Word／Pages 可開、可列印（A4）。
    版面＝標題＋說明＋分隔線＋每條一段「編號｜時間碼｜（講者）｜字幕文字」；多行字幕用換行（w:br）不另開段。"""
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    drels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:docDefaults><w:rPrDefault><w:rPr>'
              '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial" w:eastAsia="Noto Sans TC"/><w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-US" w:eastAsia="zh-TW"/></w:rPr></w:rPrDefault>'
              '<w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style></w:styles>')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', ct); z.writestr('_rels/.rels', rels); z.writestr('word/_rels/document.xml.rels', drels)
        z.writestr('word/styles.xml', styles); z.writestr('word/document.xml', _docx_xml(title, head, cues, names))


def export(proj, mode='cut', names=False, lang='zh-TW', now=None, fmt='srt'):
    """fmt：docx（Google 文件／Word，每條一段）｜txt（記事本，一條一行）｜srt（標準 SRT）。三種比對都一樣；batch 裡一律另存 sent.srt 當比對基準。"""
    fmt = fmt if fmt in FMTS else 'srt'
    try:
        cues = snapshot(proj, 'master' if mode == 'master' else 'cut')
        if not cues: raise ProofError('nocap')
    except ProofError as e: return err(e.code)
    now = now or time.localtime(); bid = time.strftime('%Y%m%d-%H%M%S', now)
    while os.path.exists(pdir(proj, bid)): bid += 'b'
    nm = proj_name(proj); tag = tr(lang, 'file.tag')
    gd = os.path.join(proj, 'exports', '%s_%s_%s' % (nm, tag, time.strftime('%m%d-%H%M', now)))
    k = 1
    while os.path.exists(gd): k += 1; gd = os.path.join(proj, 'exports', '%s_%s_%s_%d' % (nm, tag, time.strftime('%m%d-%H%M', now), k))
    os.makedirs(gd); os.makedirs(pdir(proj, bid))
    srt = _srt(cues, names)
    sent = os.path.join(pdir(proj, bid), 'sent.srt')
    with open(sent, 'wb') as f: f.write(codecs.BOM_UTF8 + srt.encode('utf-8'))
    give = os.path.join(gd, '%s_%s.%s' % (nm, tag, fmt))
    spec = common.load_spec(proj)
    if mode == 'master': media = os.path.basename(common.main_audio_src(spec) or '') or tr(lang, 'readme.noMedia')
    else:
        ex = os.path.join(proj, 'exports'); mp4 = sorted((f for f in os.listdir(ex) if f.lower().endswith('.mp4')), key=lambda f: os.path.getmtime(os.path.join(ex, f))) if os.path.isdir(ex) else []
        media = mp4[-1] if mp4 else tr(lang, 'readme.noMedia')
    keys = {'srt': ['1', '2', '3', '4', '5', '6'], 'txt': ['1', 'doc', '2', '3', '4', '5', '6'], 'docx': ['1', 'doc', '2', '3', '4', '5g', '6']}[fmt]
    lines = [tr(lang, 'readme.' + x, media=media) for x in keys]
    if fmt == 'srt': shutil.copyfile(sent, give)
    elif fmt == 'txt':
        with open(give, 'wb') as f: f.write(codecs.BOM_UTF8 + _txt(cues, names).encode('utf-8'))
    else: write_docx(give, '%s　%s' % (nm, tr(lang, 'readme.title')), lines, cues, names)
    rd = '\r\n'.join([tr(lang, 'readme.title')] + lines) + '\r\n'
    with open(os.path.join(gd, readme_name(lang)), 'wb') as f: f.write(codecs.BOM_UTF8 + rd.encode('utf-8'))
    common.save_json(pdir(proj, bid, 'base.json'), [{'i': c['i'], 'id': c['id'], 'who': c['who'], 's': c['s'], 'e': c['e'], 'wk': c['wk'], 'cut': c['cut']} for c in cues], ensure_ascii=False)
    common.save_json(pdir(proj, bid, 'meta.json'), {'mode': mode, 'names': bool(names), 'at': time.strftime('%Y-%m-%d %H:%M:%S', now), 'n': len(cues), 'give': give, 'lang': lang, 'fmt': fmt}, ensure_ascii=False)
    return {'ok': True, 'batch': bid, 'n': len(cues), 'give': give, 'dir': gd, 'mode': mode, 'fmt': fmt}


def batches(proj):
    d = pdir(proj)
    if not os.path.isdir(d): return []
    out = []
    for b in sorted(os.listdir(d)):
        if os.path.exists(os.path.join(d, b, 'base.json')):
            try: meta = common.load_json(os.path.join(d, b, 'meta.json'))
            except Exception: meta = {}
            out.append(dict(meta, batch=b))
    return out


# ---------- 逐字對齊：最少編輯（換字優先）----------
DP_MAX = 250000                                        # 錨點之間的區塊兩邊字數相乘超過這個就退回 difflib（整份對不起來的大區塊）


def _lev(A, B):
    """Levenshtein（換字＝1、增刪＝1，回溯時換字優先）→ 每個字的操作 [('=',i,j)|('s',i,j)|('d',i,None)|('i',None,j)]"""
    n, m = len(A), len(B); D = [list(range(m + 1))] + [[i] + [0] * m for i in range(1, n + 1)]
    for i in range(1, n + 1):
        a = A[i - 1]; Di, Dp = D[i], D[i - 1]
        for j in range(1, m + 1): Di[j] = min(Dp[j - 1] + (a != B[j - 1]), Dp[j] + 1, Di[j - 1] + 1)
    out = []; i, j = n, m
    while i or j:
        if i and j and D[i][j] == D[i - 1][j - 1] + (A[i - 1] != B[j - 1]): out.append(('=' if A[i - 1] == B[j - 1] else 's', i - 1, j - 1)); i -= 1; j -= 1
        elif i and D[i][j] == D[i - 1][j] + 1: out.append(('d', i - 1, None)); i -= 1
        else: out.append(('i', None, j - 1)); j -= 1
    return out[::-1]


def align(A, B):
    """→ difflib 格式的 opcodes。小區塊整塊 Levenshtein；大區塊先用 difflib 找 ≥4 字的錨點，錨點之間再 Levenshtein（difflib 會把「換一個字」拆成插入＋刪除，字對但掛錯詞）"""
    if A == B: return [('equal', 0, len(A), 0, len(B))] if A else []
    if len(A) * len(B) <= DP_MAX: mb = [difflib.Match(len(A), len(B), 0)]    # 小區塊：整塊最少編輯（短字串裡的重複字會讓錨點錨錯）
    else: mb = [x for x in difflib.SequenceMatcher(None, A, B, autojunk=False).get_matching_blocks() if x.size >= 4 or x.size == 0]
    ops = []; ia = ib = 0
    def gap(a0, a1, b0, b1):
        if a0 == a1 and b0 == b1: return
        if (a1 - a0) * (b1 - b0) > DP_MAX:
            for t in difflib.SequenceMatcher(None, A[a0:a1], B[b0:b1], autojunk=False).get_opcodes(): ops.append((t[0], a0 + t[1], a0 + t[2], b0 + t[3], b0 + t[4]))
            return
        cur = None
        for op, i, j in _lev(A[a0:a1], B[b0:b1]):
            eq = op == '='; x = (i + a0 if i is not None else None, j + b0 if j is not None else None)
            if cur and cur[0] == eq: cur[1].append(x)
            else: cur = [eq, [x]]; ops.append(cur)
    for x in mb:
        gap(ia, x.a, ib, x.b)
        if x.size: ops.append(('equal', x.a, x.a + x.size, x.b, x.b + x.size))
        ia, ib = x.a + x.size, x.b + x.size
    out = []; pa = pb = 0                               # 收成 (tag, i1, i2, j1, j2)，連續的併起來
    for o in ops:
        if isinstance(o, tuple): t, i1, i2, j1, j2 = o
        else:
            ii = [p[0] for p in o[1] if p[0] is not None]; jj = [p[1] for p in o[1] if p[1] is not None]
            i1, i2 = (min(ii), max(ii) + 1) if ii else (pa, pa); j1, j2 = (min(jj), max(jj) + 1) if jj else (pb, pb)
            t = 'equal' if o[0] else ('replace' if ii and jj else 'delete' if ii else 'insert')
        if out and out[-1][0] == t and t == 'equal': out[-1] = (t, out[-1][1], i2, out[-1][3], j2)
        elif out and out[-1][0] != 'equal' and t != 'equal':
            q = out[-1]; i1n, j1n = q[1], q[3]; out[-1] = ('replace' if (i2 - i1n) and (j2 - j1n) else 'delete' if i2 - i1n else 'insert', i1n, i2, j1n, j2)
        else: out.append((t, i1, i2, j1, j2))
        pa, pb = i2, j2
    return out


# ---------- 第一層：快照 vs 外包 ----------
def _stream(cues):
    """快照條 → (每條正規化文字, 字元串, 每個字的擁有者 (條序, 詞序))"""
    T, S, own = [], [], []
    for ci, c in enumerate(cues):
        t = ''
        for ti, w in enumerate(c['wk']):
            v = norm(w[2]); t += v; S.extend(v); own.extend([(ci, ti)] * len(v))
        T.append(t)
    return T, ''.join(S), own


def _owner_tok(own, i): return own[i] if 0 <= i < len(own) else None


TC_TOL = 0.12                                          # 時間碼輔助對位：起迄各差 ≤0.12 秒算「沒動」
TC_NEED = 0.95                                         # 至少 95% 的條時間碼沒動、而且條數一樣，才採「照順序一條對一條」


def tc_hint(base, blocks):
    """外包基本不動時間碼 → 條數一樣、時間碼幾乎都對得上＝一條對一條。只是輔助：條數不同、時間碼被改光、沒有時間碼（純文字）都回 False，走原本的文字對位。"""
    if not base or len(base) != len(blocks) or any(b.get('s') is None for b in blocks): return False
    ok = sum(1 for c, b in zip(base, blocks) if abs(c['s'] - b['s']) <= TC_TOL and abs(c['e'] - b['e']) <= TC_TOL)
    return ok >= TC_NEED * len(base)


def _cue_ops(base, blocks, BT, PT):
    """條對位的 opcodes（difflib 格式）。時間碼對得上就一條對一條（整條重寫時不會被文字相似度帶歪）；否則照原本只看文字。"""
    if tc_hint(base, blocks):
        ops = []
        for k in range(len(BT)):
            t = 'equal' if BT[k] == PT[k] else 'replace'
            if ops and ops[-1][0] == t: ops[-1] = (t, ops[-1][1], k + 1, ops[-1][3], k + 1)
            else: ops.append((t, k, k + 1, k, k + 1))
        return ops
    return difflib.SequenceMatcher(None, BT, PT, autojunk=False).get_opcodes()


def first_layer(base, blocks):
    """→ (修正清單, 相似度, 每塊用到哪些外包條)。修正＝{a, b（快照字元範圍）, new, blocks（外包條序）, region}"""
    BT, BS, own = _stream(base)
    PT = [norm(b['text']) for b in blocks]
    PS = ''.join(PT); pown = [j for j, t in enumerate(PT) for _ in t]
    bpos = [0]
    for t in BT: bpos.append(bpos[-1] + len(t))
    ppos = [0]
    for t in PT: ppos.append(ppos[-1] + len(t))
    edits = []; matched = 0
    for tag, i1, i2, j1, j2 in _cue_ops(base, blocks, BT, PT):
        if tag == 'equal': matched += bpos[i2] - bpos[i1]; continue
        a0, a1, b0, b1 = bpos[i1], bpos[i2], ppos[j1], ppos[j2]
        A, B = BS[a0:a1], PS[b0:b1]
        ops = align(A, B); m = sum(x[2] - x[1] for x in ops if x[0] == 'equal'); matched += m
        region = (len(A) + len(B) >= 20) and (2.0 * m / max(1, len(A) + len(B)) < 0.6)
        for t2, x1, x2, y1, y2 in ops:
            if t2 == 'equal': continue
            jb = sorted({pown[b0 + y] for y in range(y1, y2)} | ({pown[b0 + y1 - 1]} if y1 == y2 and b0 + y1 > 0 else set()) | ({pown[b0 + y1]} if y1 == y2 and b0 + y1 < len(pown) else set()))
            edits.append({'a': a0 + x1, 'b': a0 + x2, 'new': B[y1:y2], 'blocks': jb, 'region': region})
    sim = 2.0 * matched / max(1, len(BS) + len(PS))
    # 跨條的修改切開（每條各自一筆，新字依舊字長度比例分配）；同條、相鄰（隔 ≤GAP_MERGE 字或動到同一個詞）的併成一筆
    cut = []
    for e in edits:
        if e['a'] == e['b']: cut.append(e); continue
        cs = sorted({own[i][0] for i in range(e['a'], e['b'])})
        if len(cs) == 1: cut.append(e); continue
        n_old = e['b'] - e['a']; n_new = len(e['new']); k = 0
        for ci in cs:
            a, b = max(e['a'], bpos[ci]), min(e['b'], bpos[ci + 1]); take = round((b - e['a']) * n_new / n_old) - k
            cut.append(dict(e, a=a, b=b, new=e['new'][k:k + take], split=True)); k += take
    def tok_of(e):
        if e['a'] < e['b']: return {own[i] for i in range(e['a'], e['b'])}
        o = _owner_tok(own, e['a'] - 1) or _owner_tok(own, e['a'])
        return {o} if o else set()
    def cue_of(e): return next(iter(tok_of(e)))[0] if tok_of(e) else None
    def cues_in(a, b): return {own[i][0] for i in range(a, b)}
    merged = []
    for e in sorted(cut, key=lambda e: (e['a'], e['b'])):
        p = merged[-1] if merged else None
        # 插入緊接著（≤GAP_MERGE 字）一處刪改＝其實是換字（difflib 有時把「條頭換一個字」拆成上一條尾巴插入＋這條刪除）→ 併成同一條裡的一筆
        ins_join = p and p['a'] == p['b'] and e['a'] < e['b'] and e['a'] - p['b'] <= GAP_MERGE and len(cues_in(p['a'], e['b'])) == 1
        if p and not p.get('split') and not e.get('split') and (ins_join or (cue_of(p) == cue_of(e) and (e['a'] - p['b'] <= GAP_MERGE or tok_of(p) & tok_of(e)))):
            p['new'] = p['new'] + BS[p['b']:e['a']] + e['new']; p['b'] = max(p['b'], e['b']); p['blocks'] = sorted(set(p['blocks']) | set(e['blocks'])); p['region'] = p['region'] or e['region']
        else: merged.append(dict(e))
    return merged, sim, (BT, BS, own, bpos)


def classify(old, new, cue_len, gone=False):
    """分類（計畫 §4.3 初始門檻；R1：門檻集中在這裡）"""
    q = lambda s: re.sub(r'[?？!！]', '', s)
    if old and new and re.fullmatch(r'[?�]+', new) and len(new) == len(old) and '?' not in old: return 'enc'
    if '�' in new: return 'enc'
    if q(old) == q(new): return 'punct'
    if gone: return 'gone'
    if not old: return 'minor' if len(new) <= 2 else 'add'
    if not new: return 'minor' if len(old) <= 2 else 'major'
    big = max(len(old), len(new))
    if big > 6 or (cue_len >= 5 and big > 0.4 * cue_len): return 'major'
    if len(old) == len(new) and len(old) <= 4: return 'typo'
    if len(old) <= 8 and abs(len(old) - len(new)) <= 2: return 'word'
    return 'major'


# ---------- 第二層：修正 vs 目前 ----------
class Cur:
    def __init__(self, cur, visible):
        self.at, self.stream = {}, {}
        for c in cur:
            for w in c['wk']:
                k = (c['who'], ms(w[0]))
                if k not in self.at: self.at[k] = norm(w[2])
        for (who, m), t in sorted(self.at.items(), key=lambda z: (z[0][0], z[0][1])):
            st = self.stream.setdefault(who, {'S': '', 'own': [], 'keys': []}); st['keys'].append((who, m)); st['S'] += t; st['own'] += [len(st['keys']) - 1] * len(t)
        self.vis = visible

    def find(self, who, m):
        for d in (0, -1, 1, -2, 2):
            if (who, m + d) in self.at: return (who, m + d)
        return None


def _three(O, E, C, p0, p1):
    """O＝快照的這幾個詞、E＝外包版、C＝目前。O→C（作者後來的改動）跟外包改的 [p0, p1) 不重疊＝自動合併（回合併後文字）；重疊＝None（衝突）"""
    ops = [x for x in align(O, C) if x[0] != 'equal']
    for t, a1, a2, b1, b2 in ops:
        if a1 < a2 and p0 < p1 and a1 < p1 and a2 > p0: return None
        if p0 == p1 and (a1 < p0 < a2 or a1 == a2 == p0): return None
        if a1 == a2 and p0 < a1 < p1: return None
    def mapi(i, start):                                # O 的位置 → C 的位置（作者插在 p0 的字放在外包的字前面、插在 p1 的放後面）
        d = 0
        for t, a1, a2, b1, b2 in ops:
            if a2 < i or (a2 == i and (a1 < a2 or start)): d += (b2 - b1) - (a2 - a1)
        return i + d
    q0, q1 = mapi(p0, True), mapi(p1, False)
    return C[:q0] + E[p0:len(E) - (len(O) - p1)] + C[q1:]


def _ctx(BS, own, base, i, who, step):
    out = ''; k = i
    while 0 <= k < len(BS) and len(out) < CTX:
        if base[own[k][0]]['who'] == who: out = (BS[k] + out) if step < 0 else (out + BS[k])
        k += step
    return out


def second_layer(base, edits, L1, cur, blocks):
    BT, BS, own, bpos = L1
    items = []
    for n, e in enumerate(edits):
        a, b = e['a'], e['b']
        if a < b: toks = sorted({own[i] for i in range(a, b)})
        else:
            o = _owner_tok(own, a - 1) or _owner_tok(own, a); toks = [o] if o else []
        if not toks: continue
        ci = toks[0][0]; c = base[ci]; who = c['who']
        tk = list(range(toks[0][1], toks[-1][1] + 1))     # 跨條的已在第一層切開：同一條裡連續的詞
        O = ''.join(norm(c['wk'][t][2]) for t in tk)
        t0 = bpos[ci] + sum(len(norm(c['wk'][t][2])) for t in range(tk[0]))
        p0, p1 = a - t0, b - t0
        E = O[:p0] + e['new'] + O[p1:]
        old = BS[a:b]; cue_len = len(BT[ci])
        gone = bool(old) and not e['new'] and old == BT[ci]
        flags = sorted({f for j in e['blocks'] for f in blocks[j]['flags']} - {'del'}) if e['blocks'] else []
        kind = 'region' if e['region'] else classify(old, e['new'], cue_len, gone)
        it = {'k': 'e%d' % n, 'who': who, 'i': c['i'], 'r': c['wk'][tk[0]][0], 'kind': kind, 'flags': flags, 'old': old, 'new': e['new'],
              'O': O, 'E': E, 'p': [p0, p1], 'ctx': [_ctx(BS, own, base, t0 - 1, who, -1), _ctx(BS, own, base, t0 + len(O), who, 1)]}
        bk = [(who, ms(c['wk'][t][0])) for t in tk]
        locs = [cur.find(*k) for k in bk]
        if all(locs):
            C = ''.join(cur.at[k] for k in locs); it['toks'] = [list(k) for k in locs]; it['fb'] = False
            if C == O: it['st'] = 'ok'; it['C'] = C
            elif C == E: it['st'] = 'same'; it['C'] = C
            else:
                M = _three(O, E, C, p0, p1)
                if M is None: it['st'] = 'conflict'; it['C'] = C
                else: it['st'] = 'ok'; it['C'] = C; it['E'] = M; it['merged'] = True
        else: _fallback(it, cur, base, c, tk, p0, p1)
        it['cut'] = bool(it.get('toks')) and cur.vis is not None and not all(tuple(t) in cur.vis for t in it['toks'])
        it['chk'] = it['st'] == 'ok' and kind in OK_KINDS and not flags and not (it.get('fb') and it.get('fbw'))
        items.append(it)
    return items


def _fallback(it, cur, base, c, tk, p0, p1):
    """穩定 ID 找不到（重跑過逐字稿／改過講者名）：前 8 字＋舊字＋後 8 字到同講者、原時間 ±30 秒內的目前文字找；唯一才套（§4.5）"""
    st = cur.stream.get(it['who']); it['fb'] = True
    if not st: it['st'] = 'lost'; return
    r0 = float(c['wk'][tk[0]][0]); S = st['S']; keys = st['keys']; own = st['own']
    lo = next((i for i, o in enumerate(own) if keys[o][1] >= ms(r0 - WIN_S)), len(S)); hi = next((i for i, o in enumerate(own) if keys[o][1] > ms(r0 + WIN_S)), len(S))
    old = it['O'][p0:p1]; pre_all, post_all = it['ctx'][0] + it['O'][:p0], it['O'][p1:] + it['ctx'][1]
    for n_ctx, weak in ((CTX, False), (4, True)):
        pre, post = pre_all[-n_ctx:] if n_ctx else '', post_all[:n_ctx]
        pat = pre + old + post
        hits = [m.start() for m in re.finditer('(?=%s)' % re.escape(pat), S[lo:hi])] if pat else []
        if len(hits) == 1:
            x0 = lo + hits[0] + len(pre); x1 = x0 + len(old)
            ks = [own[x0 - 1] if x0 > 0 else own[x0]] if x0 == x1 else sorted({own[i] for i in range(x0, x1)})
            ks = list(range(ks[0], ks[-1] + 1))
            start = own.index(ks[0]); C = ''.join(cur.at[keys[q]] for q in ks)
            q0 = x0 - start; q1 = x1 - start
            it.update(toks=[list(keys[q]) for q in ks], C=C, O=C, E=C[:q0] + it['new'] + C[q1:], p=[q0, q1], st='ok', fbw=weak)
            return
    it['st'] = 'lost'


def notes(blocks, edits):
    """外包標了 ??／## 但那條字沒改：列成提示（不會寫入）"""
    used = {j for e in edits for j in e['blocks']}; out = []
    for j, b in enumerate(blocks):
        if not b['flags']: continue
        if 'del' in b['flags'] or j not in used:
            out.append({'k': 'n%d' % j, 'kind': 'note', 'flags': b['flags'], 'text': b['text'], 'st': 'note', 'chk': False, 'j': j})
    return out


def analyze_data(base, blocks, cur, visible=None):
    """純資料版（測試用）：base／cur＝[{who, wk}]、blocks＝parse_text 的結果"""
    edits, sim, L1 = first_layer(base, blocks)
    C = Cur(cur, visible)
    items = second_layer(base, edits, L1, C, blocks)
    items += notes(blocks, edits)
    return {'items': items, 'sim': sim}


def _implicit_batch(proj, now=None):
    """subrest C7：外包沒用我們給的校對檔、直接改 SRT 傳回來——還沒有任何匯出批次時，用「目前的字幕」當基準自己開一個批次（SRT 的條數與時間碼就是比對依據）。不產生交付檔。"""
    cues = snapshot(proj, 'cut')
    if not cues: raise ProofError('nocap')
    now = now or time.localtime(); bid = time.strftime('%Y%m%d-%H%M%S', now) + 'i'
    while os.path.exists(pdir(proj, bid)): bid += 'b'
    os.makedirs(pdir(proj, bid))
    with open(os.path.join(pdir(proj, bid), 'sent.srt'), 'wb') as f: f.write(codecs.BOM_UTF8 + _srt(cues, False).encode('utf-8'))
    common.save_json(pdir(proj, bid, 'base.json'), [{'i': c['i'], 'id': c['id'], 'who': c['who'], 's': c['s'], 'e': c['e'], 'wk': c['wk'], 'cut': c['cut']} for c in cues], ensure_ascii=False)
    common.save_json(pdir(proj, bid, 'meta.json'), {'mode': 'cut', 'names': False, 'at': time.strftime('%Y-%m-%d %H:%M:%S', now), 'n': len(cues), 'give': '', 'lang': 'zh-TW', 'fmt': 'srt', 'implicit': True}, ensure_ascii=False)


def _pick_batch(proj, blocks, want=None):
    bs = batches(proj)
    if not bs and not want:
        _implicit_batch(proj); bs = batches(proj)
    if not bs: raise ProofError('nobatch')
    if want:
        if not any(b['batch'] == want for b in bs): raise ProofError('nobatch')
        return want, bs
    P = ''.join(norm(b['text']) for b in blocks); best = None
    for b in bs:
        base = common.load_json(pdir(proj, b['batch'], 'base.json')); S = ''.join(norm(w[2]) for c in base for w in c['wk'])
        r = difflib.SequenceMatcher(None, S, P, autojunk=False).quick_ratio()
        if best is None or r > best[0] + 1e-9 or (abs(r - best[0]) < 1e-9 and b['batch'] > best[1]): best = (r, b['batch'])
    return best[1], bs


def analyze(proj, path, batch=None):
    spec = common.load_spec(proj); spk = [s['name'] for s in common.get_path(spec, 'podcast.speakers', []) or []]
    try:
        blocks, enc, sha = read_proof(path, spk)
        bid, bs = _pick_batch(proj, blocks, batch)
        base = common.load_json(pdir(proj, bid, 'base.json'))
        cur, vis = load_cur(proj)
    except ProofError as e: return err(e.code)
    res = analyze_data(base, blocks, cur, vis)
    if res['sim'] < 0.6 and len(blocks) > 3: return err('lowsim', sim=round(res['sim'], 3), batch=bid)
    sent = caption_style.read_srt(pdir(proj, bid, 'sent.srt')) or []; tcs = {(round(x['s'], 3), round(x['e'], 3)) for x in sent}
    tc = sum(1 for b in blocks if b['s'] is not None and (round(b['s'], 3), round(b['e'], 3)) not in tcs)
    items = res['items']; S = {}
    for x in items: S[x['st']] = S.get(x['st'], 0) + 1
    base_keys = {(c['who'], ms(w[0])) for c in base for w in c['wk']}
    cues = common.load_json(os.path.join(proj, 'captions', 'captions_cues.json'))
    outside = sum(1 for c in cues if c.get('wk') and not any(((c['who'] or [''])[0], ms(w[0])) in base_keys for w in c['wk']))
    meta = next((b for b in bs if b['batch'] == bid), {})
    summ = {'n': len([x for x in items if x['kind'] != 'note']), 'st': S, 'cut': sum(1 for x in items if x.get('cut') and x['st'] in ('ok', 'conflict')), 'tc': tc,
            'enc': enc == 'big5' and any(x['kind'] == 'enc' for x in items) or any(x['kind'] == 'enc' for x in items), 'encoding': enc, 'outside': outside,
            'review': sum(1 for x in items if x['st'] in ('ok', 'conflict', 'lost') and not x['chk'] or x['kind'] == 'note'), 'checked': sum(1 for x in items if x['chk'])}
    out = {'ok': True, 'batch': bid, 'at': meta.get('at', ''), 'mode': meta.get('mode', 'cut'), 'sim': round(res['sim'], 3), 'file': os.path.abspath(path), 'sha': sha,
           'sum': summ, 'items': items, 'batches': [{'batch': b['batch'], 'at': b.get('at', ''), 'n': b.get('n', 0)} for b in bs]}
    common.save_json(pdir(proj, bid, 'review.json'), out, ensure_ascii=False)
    try: out['state'] = common.load_json(pdir(proj, bid, 'state_%s.json' % sha)).get('state') or {}
    except Exception: out['state'] = {}
    return out


def save_state(proj, req):
    bid = str(req.get('batch') or ''); sha = re.sub(r'[^0-9a-f]', '', str(req.get('sha') or ''))
    if not bid or not os.path.isdir(pdir(proj, bid)) or not sha: return err('noreview')
    common.save_json(pdir(proj, bid, 'state_%s.json' % sha), {'state': req.get('state') or {}}, ensure_ascii=False)
    return {'ok': True}


# ---------- 套回 ----------
def realign(old_toks, new):
    """同 transcript_edit.realign 的規則（相同的字留在原本的詞、換掉的字依位置分給原本那幾個詞、插入的字跟前一個詞），對齊改用 align（換字優先，字才不會掛錯詞）"""
    old = ''.join(old_toks); owner = [i for i, w in enumerate(old_toks) for _ in w]; res = [''] * len(old_toks)
    for tag, i1, i2, j1, j2 in align(old, new):
        if tag == 'equal':
            for k in range(i2 - i1): res[owner[i1 + k]] += new[j1 + k]
        elif tag == 'replace':
            n_old = i2 - i1
            for k in range(j2 - j1): res[owner[i1 + min(n_old - 1, k * n_old // (j2 - j1))]] += new[j1 + k]
        elif tag == 'insert':
            tgt = owner[i1 - 1] if i1 > 0 else (owner[0] if owner else 0)
            res[tgt] += new[j1:j2]
    if not owner and old_toks: res[0] = new
    return res


_WRAP = re.compile(r'^(\s*)(.*?)([，。、；：;,.:]*)$', re.S)


def _build(proj):
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(HERE, 'caption_build.py'), '--project', proj, '--srt', '--timeline'], capture_output=True, text=True, encoding='utf-8', errors='replace',
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode or not re.search(r'SRT \d+ 條', r.stdout or ''): raise ProofError('build', detail=((r.stderr or r.stdout or '').strip().splitlines() or [''])[-1][:240])


def update_exports(proj):
    """exports/<專案名>_captions.srt 已經有＝照交棒的規則更新（同 export_handoff：翻譯開關開＝譯文版）＋.ass；沒有＝不產。不重產 XML。"""
    nm = proj_name(proj); ex = os.path.join(proj, 'exports'); dst = os.path.join(ex, nm + '_captions.srt'); cap = os.path.join(proj, 'captions', 'captions.srt')
    if not os.path.exists(dst) or not os.path.exists(cap): return None
    try: trs = caption_style.tr_srt(proj)
    except Exception: trs = None
    if trs is not None: caption_style.write_text(dst, trs)
    else: shutil.copyfile(cap, dst)
    if os.path.exists(cap[:-4] + '.ass') and os.path.exists(os.path.join(ex, nm + '_captions.ass')): shutil.copyfile(cap[:-4] + '.ass', os.path.join(ex, nm + '_captions.ass'))
    return dst


def _aux_move(proj, gone_keys, words_by):
    """R6：外包刪掉某條第一個字、那條有手動斷點／手動時間 → 鍵移到同講者下一個還有字的詞（breaks.json r／timing.json ws）。回改了哪些檔"""
    C = os.path.join(proj, 'captions'); changed = []
    def nxt(who, m):
        L = words_by.get(who) or []
        for a, t in L:
            if ms(a) > m and _WRAP.match(t).group(2).strip(): return a
        return None
    for fn, key in (('breaks.json', 'r'), ('timing.json', 'ws')):
        p = os.path.join(C, fn)
        if not os.path.exists(p): continue
        try: L = common.load_json(p)
        except Exception: continue
        hit = False
        for x in L or []:
            k = (str(x.get('who')), ms(x.get(key, -1)))
            if any(k[0] == g[0] and abs(k[1] - g[1]) <= 5 for g in gone_keys):
                a = nxt(*k)
                if a is not None: x[key] = round(float(a), 3); hit = True
        if hit: changed.append((p, L))
    return changed


def apply(proj, req):
    bid = str(req.get('batch') or ''); rp = pdir(proj, bid, 'review.json')
    if not bid or not os.path.exists(rp): return err('noreview')
    rv = common.load_json(rp); byk = {x['k']: x for x in rv['items']}
    try:
        _build(proj)                                   # 寫入前先照目前狀態重產一次（比對到現在之間可能又改過字）
        cur, vis = load_cur(proj)
    except ProofError as e: return err(e.code, **e.kw)
    C = Cur(cur, vis)
    T = os.path.join(proj, 'talk'); segs_of = {}; at_of = {}
    def segs(who):
        if who not in segs_of:
            p = os.path.join(T, 'transcript_%s.json' % who)
            segs_of[who] = common.load_json(p) if os.path.exists(p) else None
            at = {}
            for i, g in enumerate(segs_of[who] or []):
                for k, w in enumerate(g.get('w') or []): at.setdefault(ms(w[0]), (i, k))
            at_of[who] = at
        return segs_of[who]
    todo, skipped = [], []
    for p in req.get('picks') or []:
        it = byk.get(p.get('k'))
        if not it or not it.get('toks'): skipped.append({'k': p.get('k'), 'why': 'gone'}); continue
        tgt = it['E'] if p.get('take', 'ext') == 'ext' else norm(p.get('text', ''))
        locs = [C.find(t[0], t[1]) for t in it['toks']]
        if not all(locs) or ''.join(C.at[k] for k in locs) != it['C']: skipped.append({'k': it['k'], 'why': 'changed'}); continue   # 寫入前再驗舊字（§4.5 寧可不套）
        if tgt == it['C']: continue
        who = it['who']
        if segs(who) is None: skipped.append({'k': it['k'], 'why': 'nofile'}); continue
        wl = []
        for k in locs:
            hit = next((at_of[who][k[1] + d] for d in (0, -1, 1, -2, 2) if k[1] + d in at_of[who]), None)
            if hit is None: break
            wl.append(hit)
        if len(wl) != len(locs): skipped.append({'k': it['k'], 'why': 'changed'}); continue
        todo.append((it, who, wl, [C.at[k] for k in locs], tgt))
    if not todo: return {'ok': True, 'applied': 0, 'skipped': skipped, 'drift': [], 'cut': 0, 'exports': None, 'segs': [], 'none': True}
    stamp = time.strftime('%Y%m%d-%H%M%S'); bk = pdir(proj, bid, 'backup_' + stamp); os.makedirs(bk, exist_ok=True)
    who_set = sorted({t[1] for t in todo}); bak = {}
    for who in who_set:
        p = os.path.join(T, 'transcript_%s.json' % who); bak[who] = os.path.join(bk, os.path.basename(p)); shutil.copyfile(p, bak[who])
        orig = os.path.join(T, 'transcript_%s.orig.json' % who)
        if not os.path.exists(orig): shutil.copyfile(p, orig)
    touched = {w: set() for w in who_set}; old_seg = {w: {} for w in who_set}; gone = []; kept = {w: {} for w in who_set}
    for it, who, wl, olds, tgt in todo:
        S = segs_of[who]
        for i, _ in wl:
            if i not in old_seg[who]: old_seg[who][i] = {'i': i, 's': S[i]['s'], 'old_w': [list(w) for w in S[i]['w']], 'old_t': S[i].get('t', ''), 'old_k': S[i].get('kept')}; kept[who][i] = common.kept_words(S[i])
        res = realign(olds, tgt)
        for (i, k), o, r in zip(wl, olds, res):
            if r == o: continue
            w = S[i]['w'][k]; m = _WRAP.match(str(w[2]))
            S[i]['w'][k] = [w[0], w[1], m.group(1) + r + m.group(3)]; touched[who].add(i); kept[who][i][k] = True   # 採用的字原樣保留（同改字）
            if not r: gone.append((who, ms(w[0])))
    for who in who_set:
        for i in touched[who]: segs_of[who][i]['t'] = ''.join(w[2] for w in segs_of[who][i]['w']); common.set_kept(segs_of[who][i], kept[who][i])
    aux = {}
    if gone:
        words_by = {w: [(x[0], x[2]) for g in segs_of[w] for x in g['w']] for w in who_set}
        for p, L in _aux_move(proj, gone, words_by):
            b = os.path.join(bk, os.path.basename(p)); shutil.copyfile(p, b); aux[p] = b; common.save_json(p, L, ensure_ascii=False, indent=1)
    for who in who_set: common.save_json(os.path.join(T, 'transcript_%s.json' % who), segs_of[who], ensure_ascii=False)
    HIST = os.path.join(T, 'transcript_edits.json'); hist = common.load_json(HIST) if os.path.exists(HIST) else []
    grp = [{'speaker': w, 'segs': [old_seg[w][i] for i in sorted(old_seg[w])]} for w in who_set]
    g0 = grp[0]['segs'][0]
    hist.append({'speaker': grp[0]['speaker'], 's': g0['s'], 'old_w': g0['old_w'], 'old_t': g0['old_t'], 'segs': grp[0]['segs'], 'batch': grp, 'proof': bid,
                 'bak': {w: bak[w] for w in who_set}, 'aux': aux, 'n': len(todo)}); hist = hist[-200:]
    common.save_json(HIST, hist, ensure_ascii=False)
    try: _build(proj); cur2, vis2 = load_cur(proj)
    except ProofError as e: return err(e.code, applied=len(todo), **e.kw)
    C2 = Cur(cur2, vis2); drift = []
    for it, who, wl, olds, tgt in todo:                # 驗算：新字真的出現在字幕（被用語對照表又換掉＝列出來）
        got = ''.join(C2.at.get(C2.find(t[0], t[1]) or ('', 0), '') for t in it['toks'])
        if got != tgt: drift.append({'k': it['k'], 'want': tgt, 'got': got, 'who': who, 'r': it['r']})
    ex = update_exports(proj)
    out_segs = [{'speaker': w, 's': segs_of[w][i]['s'], 'w': segs_of[w][i]['w'], 'text': segs_of[w][i]['t']} for w in who_set for i in sorted(touched[w])]
    return {'ok': True, 'applied': len(todo), 'cut': sum(1 for it, *_ in todo if it.get('cut')), 'skipped': skipped, 'drift': drift, 'exports': ex, 'backup': bk, 'segs': out_segs, 'count': len(hist),
            'handoff_old': handoff_old(proj)}


def handoff_old(proj):
    """上次交棒（exports 的 XML／FCPXML）之後 Atro 的剪輯又改過＝PR／FCP 那邊是舊剪輯，要用「更新外部 SRT」（計畫 §5.1 第 6 步）"""
    ex = os.path.join(proj, 'exports'); cl = os.path.join(proj, 'speaker_switch', 'cutlist_final.json')
    if not os.path.isdir(ex) or not os.path.exists(cl): return False
    xs = [os.path.getmtime(os.path.join(ex, f)) for f in os.listdir(ex) if f.lower().endswith(('.xml', '.fcpxml', '.otio'))]
    try:   # onb34：交棒檔搬到「影片/Atro」後也要算
        pj = common.load_json(os.path.join(ex, '.placed.json')) or {}
        xs += [os.path.getmtime(q) for k in pj for q in (pj[k] or []) if isinstance(q, str) and q.lower().endswith(('.xml', '.fcpxml', '.otio')) and os.path.isfile(q)]
    except Exception: pass
    return bool(xs) and os.path.getmtime(cl) > max(xs) + 1


def undo(proj):
    """整批復原＝transcript_edit.py undo（它認得校對那筆：多位講者、還原後跟套用前逐位元相同）→ 重產字幕 → 更新交棒 SRT"""
    HIST = os.path.join(proj, 'talk', 'transcript_edits.json')
    try: h = common.load_json(HIST)
    except Exception: h = []
    if not h or not h[-1].get('proof'): return err('nohist')
    f = os.path.join(proj, 'talk', '_proof_undo.json'); common.save_json(f, {'op': 'undo'})
    try:
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(HERE, 'transcript_edit.py'), '--project', proj, '--file', f], capture_output=True, text=True, encoding='utf-8', errors='replace',
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    finally:
        try: os.remove(f)
        except Exception: pass
    try: j = json.loads((r.stdout or '').strip().splitlines()[-1])
    except Exception: return err('nohist', detail=(r.stderr or '')[-240:])
    if not j.get('ok'): return dict(j, ok=False)
    try: _build(proj)
    except ProofError as e: return err(e.code, **e.kw)
    j['exports'] = update_exports(proj); j['proof'] = True
    return j


# ---------- 第二期：外部 SRT 只換字 ----------
def _blocks_raw(txt):
    """外部 SRT 原樣切塊：[{head: [編號行, 時間行] 原字串, lines: [文字行]}]；時間行以外的東西一個字都不動"""
    nl = '\r\n' if '\r\n' in txt else '\n'
    out = []
    for b in re.split(r'\r?\n[ \t]*\r?\n', txt.strip('\r\n')):
        L = re.split(r'\r?\n', b)
        k = next((n for n, l in enumerate(L) if _TC.search(l)), None)
        if k is None: continue
        out.append({'head': L[:k + 1], 'lines': L[k + 1:]})
    return out, nl


def ext_update(proj, path, out=None):
    """外部 SRT（PR／FCP 匯出、那邊可能又剪過）：時間碼、條數、編號、行數照原檔，每條的字換成 Atro 目前的字（Atro 是字的正本）。
    對位：整份外部文字 vs Atro 母版文字逐字比（先整體、對不上的條再單條找唯一處），相似 ≥ 0.8 才換；對不上的原樣保留、列出。另存 <原檔名>_<校對後>.srt，不覆蓋原檔。"""
    if not os.path.exists(path): return err('nofile')
    try:
        b = open(path, 'rb').read(); txt, enc = decode(b)
        cur, vis = load_cur(proj)
    except ProofError as e: return err(e.code)
    lang = str(os.environ.get('EDITDESK_LANG') or 'zh-TW')
    bom = b.startswith(codecs.BOM_UTF8) or enc != 'utf-8'
    blocks, nl = _blocks_raw(txt.lstrip('﻿'))
    if not blocks: return err('empty')
    disp, dn = [], []                                  # Atro 目前的字：顯示字元（含英文空白）＋每個正規化字對到第幾個顯示字元
    for c in cur:
        for w in c['wk']:
            for ch in str(w[2]):
                disp.append(ch)
                if norm(ch): dn.append(len(disp) - 1)
        disp.append('\x00')                            # 條界（不會出現在輸出）
    A = ''.join(disp[i] for i in dn)
    X = [norm(''.join(bk['lines'])) for bk in blocks]; XS = ''.join(X); xo = [0]
    for t in X: xo.append(xo[-1] + len(t))
    mp = [None] * len(XS)
    for t, i1, i2, j1, j2 in difflib.SequenceMatcher(None, XS, A, autojunk=False).get_opcodes():
        if t == 'equal':
            for k in range(i2 - i1): mp[i1 + k] = j1 + k
        elif t == 'replace':
            for k in range(i2 - i1): mp[i1 + k] = j1 + min(j2 - j1 - 1, k * (j2 - j1) // (i2 - i1))
    spans = []
    for n, x in enumerate(X):
        js = [mp[i] for i in range(xo[n], xo[n + 1]) if mp[i] is not None]
        sp = None
        if js and x:
            a0, a1 = min(js), max(js) + 1
            if difflib.SequenceMatcher(None, x, A[a0:a1], autojunk=False).ratio() >= 0.8: sp = [a0, a1]
        if sp is None and x:                           # 整體對不上（那邊搬過順序）：單條到 Atro 文字找唯一相符處
            hits = [m.start() for m in re.finditer('(?=%s)' % re.escape(x), A)]
            if len(hits) == 1: sp = [hits[0], hits[0] + len(x)]
            else:
                sm = difflib.SequenceMatcher(None, A, x, autojunk=False); m = sm.find_longest_match(0, len(A), 0, len(x))
                if m.size >= max(2, len(x) // 2):
                    a0 = max(0, m.a - m.b); a1 = min(len(A), a0 + len(x))
                    if difflib.SequenceMatcher(None, x, A[a0:a1], autojunk=False).ratio() >= 0.8 and A.count(A[a0:a1]) == 1: sp = [a0, a1]
        spans.append(sp)
    for n in range(len(spans)):                        # 兩條搶到同一段 Atro 字（重複短句）：位置不連續的那條放棄
        if spans[n] and n and spans[n - 1] and spans[n][0] < spans[n - 1][1]: spans[n][0] = spans[n - 1][1]
        if spans[n] and spans[n][0] >= spans[n][1]: spans[n] = None
    changed, miss, same = 0, [], 0
    for n, (bk, sp) in enumerate(zip(blocks, spans)):
        if not X[n]: same += 1; continue
        if sp is None: miss.append({'i': bk['head'][0].strip() if len(bk['head']) > 1 else str(n + 1), 'text': ''.join(bk['lines'])}); continue
        new = ''.join(disp[dn[sp[0]]:dn[sp[1] - 1] + 1]).replace('\x00', '').strip()
        if norm(new) == X[n]: same += 1; continue
        L = bk['lines']
        if len(L) <= 1: bk['lines'] = [new]
        else:                                          # 行數照原檔：依原本各行字數比例切
            lens = [len(norm(l)) for l in L]; tot = sum(lens) or 1; nn = norm(new); cuts = []; acc = 0
            for l in lens[:-1]: acc += l; cuts.append(round(acc * len(nn) / tot))
            di = [i for i, ch in enumerate(new) if norm(ch)]; parts = []; prev = 0
            for c_ in cuts:
                k = di[c_] if c_ < len(di) else len(new); parts.append(new[prev:k].strip()); prev = k
            parts.append(new[prev:].strip()); bk['lines'] = parts
        changed += 1
    body = (nl + nl).join(nl.join(bk['head'] + bk['lines']) for bk in blocks) + nl
    if out is None:
        stem, ext = os.path.splitext(path); out = '%s_%s%s' % (stem, tr(lang, 'file.after'), ext or '.srt')
    with open(out, 'wb') as f: f.write((codecs.BOM_UTF8 if bom else b'') + body.encode('utf-8'))
    return {'ok': True, 'out': out, 'n': len(blocks), 'changed': changed, 'same': same, 'miss': miss}


def _main():
    proj, args = common.parse_project(); opt = lambda n, d=None: args[args.index(n) + 1] if n in args else d
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        if '--export' in args: r = export(proj, opt('--mode', 'cut'), '--names' in args, opt('--lang', 'zh-TW'), fmt=opt('--fmt', 'srt'))
        elif '--analyze' in args: r = analyze(proj, opt('--analyze'), opt('--batch'))
        elif '--apply' in args: r = apply(proj, common.load_json(opt('--apply')))
        elif '--save' in args: r = save_state(proj, common.load_json(opt('--save')))
        elif '--undo' in args: r = undo(proj)
        elif '--ext' in args: r = ext_update(proj, opt('--ext'), opt('--out'))
        elif '--batches' in args: r = {'ok': True, 'batches': batches(proj)}
        else: r = err('usage')
    except ProofError as e: r = err(e.code, **e.kw)
    print(json.dumps(r, ensure_ascii=False))


if __name__ == '__main__':
    _main()
