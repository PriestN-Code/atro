"""逐字稿中文統一成繁體（台灣用語）：Whisper 常混出簡體，用 OpenCC s2twp 轉，英文與數字不動。
用法（其他腳本）：from zh_tw import conv, convert_transcript
  conv('软件')                      → '軟體'
  convert_transcript(list_of_segments) 就地轉 t 與 w[*][2]
命令列：python -I core\\zh_tw.py --project <專案資料夾>   把 talk/transcript_*.json、opening_mix.json 轉成繁體（先備份 .before_tw.json）
套件：runtime/pylib 的 opencc-python-reimplemented（純 Python，隨工作區走）。設定 talk.transcript.zh_variant＝「不轉換」時 conv 原樣回傳。"""
import glob, json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ZONE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ZONE, 'runtime', 'pylib'))
_cc = None


def conv(s):
    global _cc
    if not s: return s
    if _cc is None:
        try:
            from opencc import OpenCC
            _cc = OpenCC('s2twp')
        except Exception as e:
            print('OpenCC 不可用（%s），逐字稿不轉繁體' % e, flush=True); _cc = False
    return _cc.convert(s) if _cc else s


def convert_transcript(segs):
    for sg in segs or []:
        keep = {}
        if sg.get('kept'):                                 # 使用者手動改過的詞不動（common.kept_words）
            import common
            keep = common.kept_words(sg)
        for k, w in enumerate(sg.get('w') or []):
            if len(w) >= 3 and k not in keep: w[2] = conv(w[2])
        if 't' in sg: sg['t'] = ''.join(w[2] for w in sg['w']) if keep else conv(sg['t'])
    return segs


TW_FIX = {'哦': '喔'}       # OpenCC 之後再換的台灣用字（2026-11-06：Qwen3-ASR 常出「哦」，台灣寫「喔」）；「臺」照 OpenCC s2twp 原樣（舊逐字稿一直是「臺」，不改）


def convert_keep_time(segs):
    """整句轉繁體（詞組一起看，例如「头发」→「頭髮」），但每個字的時間不變：
    轉換前後字數一樣就一個對一個放回；字數變了（例如「U盘」→「隨身碟」），用逐字轉換的結果跟整句結果比對，
    變動的那一小段整段放進它開頭那個字，被吃掉的字時間併進去（不會有沒有時間的字）。最後套 TW_FIX。就地修改並回傳。"""
    import difflib
    for sg in segs or []:
        ws = [w for w in sg.get('w') or [] if len(w) >= 3]
        if not ws:
            if 't' in sg: sg['t'] = fix(conv(sg['t']))
            continue
        text = ''.join(w[2] for w in ws); owner = [k for k, w in enumerate(ws) for _ in w[2]]
        new = conv(text); ns = [''] * len(ws)
        if len(new) == len(text):
            for c, k in zip(new, owner): ns[k] += c
        else:
            per = ''.join(conv(c) if len(conv(c)) == 1 else c for c in text)          # 逐字轉（一定一對一）當比對基準
            for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, per, new, autojunk=False).get_opcodes():
                if op == 'equal':
                    for i, j in zip(range(i1, i2), range(j1, j2)): ns[owner[i]] += new[j]
                else:
                    ns[owner[i1] if i1 < len(owner) else owner[-1]] += new[j1:j2]
        keep = []
        for k, w in enumerate(ws):
            if ns[k] or not w[2].strip(): w[2] = fix(ns[k]); keep.append(w)
            elif keep: keep[-1][1] = max(keep[-1][1], w[1])                   # 這個字被併進前一個字：時間也併過去
            elif k + 1 < len(ws): ws[k + 1][0] = min(ws[k + 1][0], w[0])
        sg['w'] = keep
        if 't' in sg: sg['t'] = ''.join(w[2] for w in keep).strip()
    return segs


def fix(s):
    for a, b in TW_FIX.items(): s = s.replace(a, b)
    return s


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    import common
    proj, _ = common.parse_project()
    n = 0
    for f in glob.glob(os.path.join(proj, 'talk', 'transcript_*.json')) + glob.glob(os.path.join(proj, 'talk', 'opening_mix.json')):
        if f.endswith('.before_tw.json'): continue
        bk = f[:-5] + '.before_tw.json'
        if not os.path.exists(bk): shutil.copyfile(f, bk)
        data = json.load(open(f, encoding='utf-8'))
        convert_transcript(data if isinstance(data, list) else data.get('segments') or [])
        json.dump(data, open(f, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); n += 1
        print('已轉繁體：', os.path.relpath(f, proj))
    print('共 %d 個檔；原檔備份為 *.before_tw.json' % n)
