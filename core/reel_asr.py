"""Reels 語音自動字幕：對故事每段的來源範圍（in_s～out_s，前後各多 0.3 秒）做詞級語音辨識 → 繁體 → 斷句 → captions_auto。
用 tools.json 的 whisper.python 執行（Mac：mlx-whisper；Windows：faster-whisper，由 core/asr.py 依 whisper.engine 挑）：
  <whisper.python> -I -X utf8 core/reel_asr.py --project <專案資料夾> [--ids s1,s2] [--story <暫存json>] [--force] [--write] [--lang zh]
輸入：故事＝--story（{story:[…]} 或直接陣列；前端傳目前畫面上的版本），沒給就讀 <專案>/reel/story.json。--ids 只做這幾段（預設全部）。
      靜音（mute）的片段與照片略過（沒聲音可辨）。
輸出（最後一行 JSON）：{ ok, captions:{<story id>:[{t0,t1,text}]}, n（有結果的段數）, skipped:{id:原因}, cached, ms, engine, warnings }
  t0／t1＝這段「素材來源時間」秒（落在 in_s～out_s 內），跟合約 captions_auto 一致；text＝繁體、每句 ≤14 字、≤3 秒、不含句尾標點。
  預設「不寫」story.json（前端記憶體裡有最新故事，直接覆寫會互相蓋掉）：呼叫端把 captions[id] 放到 story[i].captions_auto 再走 reel_edit save。
  --write：腳本自己把結果寫進 reel/story.json 與 cutlist.json 不動的那份（只改對應段的 captions_auto，其他欄位原樣）；給命令列／測試用。
進度：stdout 每段一行 JSON {"kind":"asr","progress":0～1,"done":i,"total":n,"line":"…"}（main.js reelTool 會轉成 reel:progress）。
快取：<專案>/reel/asr_cache.json，鍵＝素材路徑＋大小＋修改時間＋辨識範圍（取到毫秒）＋模型＋語言；存的是「原始詞級結果」，所以改斷句規則不用重辨識。--force 忽略快取。
0.5.87：專案快取沒有時再查素材旁邊的 .xmp（asr 項，版本＝模型＋語言；同一個辨識範圍就沿用）；新辨識的結果也寫回 .xmp（搬檔／新專案不重辨識）。"""
import hashlib, json, os, re, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common
import zh_tw
import caption_style
import xmp_sidecar as xs

PAD = 0.3                    # 前後多辨識的秒數（字被入出點切到一半時仍能完整辨識，之後依來源時間裁回）
MAX_CHARS = 14               # 每句最多幾字
MAX_DUR = 3.0                # 每句最長秒數
GAP_BREAK = 0.6              # 詞與詞之間靜音超過這麼久就斷句
EN_MAX_CHARS, EN_MAX_DUR = 32, 3.5   # asrlang：英文一句（字元）與秒數；斷在單字之間
MIN_DUR = 0.35               # 每句至少顯示多久（不足就往後延，但不蓋到下一句）
NSP_MAX = 0.6                # no_speech_prob 高於此且信心低的段丟掉
HALLU = ['台灣用語', '繁體中文的逐字稿', '字幕', '謝謝觀看', '訂閱', '感謝觀看', '請不吝', 'Amara', '字幕由', '點贊', '訂閱按讚']
PUNCT_BREAK = '，。？！；：、,.?!;:…\n'
PUNCT_ALL = PUNCT_BREAK + '「」『』（）()《》〈〉"\'“”‘’—-~～·'
CACHE_FILE = 'asr_cache.json'
XMP_MAX = 300                # .xmp 每支素材最多記幾個辨識範圍（舊的先丟）


def emit(**k):
    print(json.dumps(k, ensure_ascii=False), flush=True)


def _load(path, d):
    try: return common.load_json(path)
    except Exception: return d


def _write(path, obj):
    tmp = path + '.part'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def media_index(proj, story_doc):
    """id／rel → 絕對路徑。先用 story.json 的 media[]（存檔時已記），缺的才掃素材（reel_data.load_media，不做縮圖）。"""
    by = {}
    for m in (story_doc.get('media') or []):
        if m.get('abs'): by[m['id']] = by[m.get('rel')] = m
    return by


def extract_wav(ff, src, a, b, out):
    cmd = [ff, '-nostdin', '-v', 'error', '-y', '-ss', '%.3f' % a, '-t', '%.3f' % (b - a), '-i', src, '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', out]
    r = subprocess.run(cmd, capture_output=True)
    return r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 1000


def transcribe_raw(model, wav, offset, lang):
    """回 [{s,e,words:[[a,b,w]]}]（時間已加 offset＝素材來源時間），丟掉幻覺／靜音段。"""
    segs, _ = model.transcribe(wav, language=lang, beam_size=5, vad_filter=True, condition_on_previous_text=False, word_timestamps=True,
                               initial_prompt=common.ASR_PROMPT_ZH if lang == 'zh' else None,
                               hallucination_silence_threshold=2.0)
    out = []; bad = HALLU if lang == 'zh' else common.hallucinations(lang)
    for s in segs:
        t = (s.text or '').strip()
        if not t or common.is_hallucination(t, lang, bad): continue
        if getattr(s, 'no_speech_prob', 0) > NSP_MAX and getattr(s, 'avg_logprob', 0) < -0.8: continue
        ws = [[round(w.start + offset, 3), round(w.end + offset, 3), w.word] for w in (s.words or []) if (w.word or '').strip()]
        out.append({'s': round(s.start + offset, 3), 'e': round(s.end + offset, 3), 't': t, 'w': ws})
    return out


def _tokens(raw, a, b):
    """原始段 → [(t0,t1,字串)]，只留中心點落在 [a,b] 的詞；沒有詞級時間就把整段平均分給每個字。"""
    toks = []
    for sg in raw:
        ws = sg.get('w') or []
        if not ws:
            txt = sg['t']; n = max(1, len(txt)); d = (sg['e'] - sg['s']) / n
            ws = [[sg['s'] + i * d, sg['s'] + (i + 1) * d, ch] for i, ch in enumerate(txt)]
        for w0, w1, w in ws:
            if a <= (w0 + w1) / 2 <= b:
                if toks and not w[:1].isspace() and common.word_space(toks[-1][2], w): w = ' ' + w
                toks.append((float(w0), float(w1), w))
    return toks


def _clen(s):
    return len(re.sub(r'\s+', '', s))


def _clean_en(text):
    """英文只拿掉不顯示的標點：撇號、連字號、3.5／1,000 保留，?! 保留。"""
    text = re.sub(r'[,.;:\u2026](?![0-9])|["\u201c\u201d()]', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


def _split_other(toks, a, b, lang):
    """英文／日文：先照停頓與句尾分段，段內用 caption_style.split_idx 斷在單字之間（日文照助詞／小假名規則）。"""
    groups, cur = [], []
    for x in (caption_style.ja_regroup(toks) if lang == 'ja' else toks):
        if cur and (x[0] - cur[-1][1] > GAP_BREAK): groups.append(cur); cur = []
        cur.append(x)
        if x[2].strip()[-1:] in '.?!\u3002\uff1f\uff01': groups.append(cur); cur = []
    if cur: groups.append(cur)
    max_u = EN_MAX_CHARS * 0.55 if lang == 'en' else MAX_CHARS
    caps = []
    for g in groups:
        for i, j in caption_style.split_idx([x[2] for x in g], max_u, [None] + [g[k][0] - g[k - 1][1] for k in range(1, len(g))]):
            part = g[i:j]
            n = max(1, int((part[-1][1] - part[0][0]) // (EN_MAX_DUR if lang == 'en' else MAX_DUR + 1)) + 1)   # 講很慢的一段：時間太長再對半
            step = max(1, -(-len(part) // n))
            for k in range(0, len(part), step):
                q = part[k:k + step]; text = ''.join(w for _, _, w in q)
                text = _clean_en(text) if lang == 'en' else re.sub(r'\s+', ' ', re.sub(r'[%s]+' % re.escape(PUNCT_ALL.replace('-', '')), ' ', text)).strip()
                if text and any(c.isalnum() for c in text): caps.append({'t0': q[0][0], 't1': q[-1][1], 'text': text})
    return caps


def split_captions(toks, a, b, lang='zh'):
    """詞 → 句：遇標點、字數將超過 14、時長超過 3 秒、詞間空白 > 0.6 秒就斷。回 [{t0,t1,text}]（來源時間，夾在 a～b）。"""
    caps, cur = [], []

    def flush():
        nonlocal cur
        if not cur: return
        text = ''.join(w for _, _, w in cur)
        text = re.sub(r'[%s]+' % re.escape(PUNCT_ALL), ' ', text)                 # 標點一律換空白（字幕不顯示標點）
        text = re.sub(r'\s+', ' ', text).strip()
        if text and any(c.isalnum() for c in text):
            caps.append({'t0': cur[0][0], 't1': cur[-1][1], 'text': text})
        cur = []

    for t0, t1, w in (toks if lang not in ('en', 'ja') else []):
        if cur:
            cs = ''.join(x[2] for x in cur)
            if (t0 - cur[-1][1] > GAP_BREAK or _clen(cs) + _clen(w) > MAX_CHARS or t1 - cur[0][0] > MAX_DUR) and _clen(cs) > 0:
                flush()
        cur.append((t0, t1, w))
        if w.strip() and w.strip()[-1] in PUNCT_BREAK: flush()
    flush()
    if lang in ('en', 'ja'): caps = _split_other(toks, a, b, lang)
    # 時間整理：夾進範圍、至少 MIN_DUR（不蓋到下一句）、不重疊
    for i, c in enumerate(caps):
        nxt = caps[i + 1]['t0'] if i + 1 < len(caps) else b
        c['t0'] = max(a, c['t0'])
        c['t1'] = min(b, max(c['t1'], c['t0'] + MIN_DUR))
        if c['t1'] > nxt: c['t1'] = max(c['t0'] + 0.1, nxt)
        c['t0'], c['t1'] = round(c['t0'], 3), round(c['t1'], 3)
    return [c for c in caps if c['t1'] > c['t0']]


def carry_hide(old, new, a, b):
    """重新產生時保留「隱藏」：新句子有一半以上落在舊的隱藏範圍＝跟著隱藏。→ (新句子, 對不到任何新句子的舊隱藏句數)。
    只看落在這段 a～b 裡的舊句子。= desktop/tlshared.js capCarryHide（tests/test_cap_hide.py 對拍）。改過的字、調過的時間不保留。"""
    hid = [(float(c['t0']), float(c['t1'])) for c in old or [] if isinstance(c, dict) and c.get('hide') is True]
    hid = [(x, y) for x, y in hid if min(y, b) - max(x, a) > 1e-6]
    ov = lambda c, h: max(0.0, min(c['t1'], h[1]) - max(c['t0'], h[0]))
    out = []
    for c in new or []:
        d = {k: v for k, v in c.items() if k != 'hide'}
        if sum(ov(d, h) for h in hid) >= 0.5 * (d['t1'] - d['t0']) - 1e-6 and hid: d['hide'] = True
        out.append(d)
    lost = sum(1 for h in hid if not any(d.get('hide') and ov(d, h) > 1e-6 for d in out))
    return out, lost


def carry_card(old, new, a, b):
    """reelcard：重新產生時保留「轉成字卡」：新句子跟某句舊的已轉字卡句重疊最多、且超過自己長度一半＝接上同一張字卡（card、card_dt 照舊）。
    → (新句子, 對不到任何新句子的舊字卡 id 清單；那些字卡留著，變成一般字卡)。= desktop/tlshared.js capCarryCard（tests/test_cap_card.py 對拍）。"""
    lk = [(float(c['t0']), float(c['t1']), c['card'], c.get('card_dt', 0)) for c in old or [] if isinstance(c, dict) and isinstance(c.get('card'), str) and c['card']]
    lk = [h for h in lk if min(h[1], b) - max(h[0], a) > 1e-6]
    ov = lambda c, h: max(0.0, min(c['t1'], h[1]) - max(c['t0'], h[0]))
    out = []
    for c in new or []:
        d = {k: v for k, v in c.items() if k not in ('card', 'card_dt')}
        best = max(lk, key=lambda h: ov(d, h), default=None)
        if best and ov(d, best) >= 0.5 * (d['t1'] - d['t0']) - 1e-6 and ov(d, best) > 1e-6:
            d['card'] = best[2]
            if best[3]: d['card_dt'] = best[3]
        out.append(d)
    got = {d.get('card') for d in out}
    lost = []
    for h in lk:
        if h[2] not in got and h[2] not in lost: lost.append(h[2])
    return out, lost


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    proj, args = common.parse_project()
    def opt(k, d=None): return args[args.index(k) + 1] if k in args and args.index(k) + 1 < len(args) else d
    spec, tools = common.load_spec(proj), common.load_tools()
    ff = tools.get('ffmpeg', 'ffmpeg')
    t0 = time.time()
    sf = common.rpath(proj, 'story.json')
    doc = _load(sf, {})
    if opt('--story'):
        j = _load(opt('--story'), {})
        story = j if isinstance(j, list) else j.get('story') or []
    else:
        story = doc.get('story') or []
    ids = set(x for x in (opt('--ids', '') or '').split(',') if x)
    setting = common.norm_lang(opt('--lang')) or common.project_lang(spec)
    force = '--force' in args
    lang = setting if setting != 'auto' else (None if force else common.content_lang(spec))   # None＝這次要偵測
    by = media_index(proj, doc)
    if any((s.get('media') not in by and s.get('source') not in by) for s in story):    # 故事比 story.json 新（還沒存檔）：掃素材補齊
        import reel_data
        media, _ = reel_data.load_media(proj, spec, thumbs=False)
        for m in media: by.setdefault(m['id'], m); by.setdefault(m['rel'], m)
    w = tools.get('whisper') or {}
    model = None
    if lang is None:                                                    # 自動偵測：前幾段有聲素材各聽一小段，模型回報的語言多數決
        got = []
        for s in [x for x in story if (not ids or x.get('id') in ids) and not x.get('mute')]:
            m = by.get(s.get('media')) or by.get(s.get('source'))
            if not m or m.get('kind') == 'image' or not os.path.exists(m.get('abs') or ''): continue
            if model is None:
                import asr
                model, dev = asr.load(tools)
                emit(kind='asr', state='progress', progress=0.0, done=0, total=0, line='載入語音模型（%s）' % dev)
            wav = os.path.join(tempfile.mkdtemp(prefix='reel_asr_'), 'a.wav')
            try:
                if extract_wav(ff, m['abs'], float(s['in_s']), min(float(s['out_s']) + 10, float(s['in_s']) + 30), wav):
                    segs, info = model.transcribe(wav, language=None, beam_size=1, vad_filter=True); segs = list(segs)
                    if segs and getattr(info, 'language', None): got.append(common.norm_lang(info.language))
            except Exception as e: print('語言偵測失敗：%s' % e, file=sys.stderr)
            finally:
                try: os.remove(wav); os.rmdir(os.path.dirname(wav))
                except Exception: pass
            if len(got) >= 3: break
        lang = max(dict.fromkeys(got), key=got.count) if got else 'zh'
        if got: common.save_detected_lang(proj, lang)
        emit(kind='asr', state='progress', progress=0.0, done=0, total=0, line='語言：%s%s' % (lang, '' if got else '（偵測不出來，當中文）'))
    model_name = w.get('mlx_model') if str(w.get('engine', '')).lower().startswith('mlx') and w.get('mlx_model') else (w.get('model') or 'large-v3-turbo')
    cpath = common.rpath(proj, CACHE_FILE)
    cache = _load(cpath, {})
    if not isinstance(cache, dict): cache = {}
    todo, skipped = [], {}
    for s in story:
        sid = s.get('id')
        if ids and sid not in ids: continue
        m = by.get(s.get('media')) or by.get(s.get('source'))
        if not m or not os.path.exists(m.get('abs') or ''): skipped[sid] = '找不到素材檔'; continue
        if m.get('kind') == 'image': skipped[sid] = '照片沒有聲音'; continue
        if s.get('mute'): skipped[sid] = '這段已靜音'; continue
        a, b = float(s['in_s']), float(s['out_s'])
        ra, rb = max(0.0, a - PAD), b + PAD
        st = os.stat(m['abs'])
        key = hashlib.sha1(('%s|%d|%d|%.3f|%.3f|%s|%s' % (os.path.abspath(m['abs']).replace('\\', '/'), st.st_size, int(st.st_mtime), ra, rb, model_name, lang)).encode('utf-8')).hexdigest()[:16]
        old = hashlib.sha1(('%s|%d|%d|%.3f|%.3f|%s|%s' % (os.path.abspath(m['abs']).replace('\\', '/'), st.st_size, int(st.st_mtime), ra, rb, 'large-v3', lang)).encode('utf-8')).hexdigest()[:16]
        todo.append((sid, m['abs'], a, b, ra, rb, key, old if model_name == 'large-v3-turbo' else key))
    res, warns, ncache, hlost, clost = {}, [], 0, 0, []
    olds = {s.get('id'): s.get('captions_auto') for s in story}
    XV = 'reel_asr/%s/%s' % (model_name, lang)
    xget, xnew, nxmp = {}, {}, 0
    def xlook(src, ra, rb):
        if src not in xget:
            try: xget[src] = xs.get(src, proj, 'asr', XV) or {}
            except Exception: xget[src] = {}
        k = '%.3f/%.3f' % (round(ra, 3), round(rb, 3))
        for it in xget[src].get('items') or []:
            if '%.3f/%.3f' % tuple(it.get('range') or (0, 0)) == k: return it.get('raw')
        return None
    n = len(todo)
    emit(kind='asr', state='start', progress=0.0, done=0, total=n)
    for i, (sid, src, a, b, ra, rb, key, old) in enumerate(todo, 1):
        raw = None if force else (cache.get(key) or cache.get(old) or {}).get('raw')   # asrst：舊預設 large-v3 辨識過的照樣沿用（預設改 turbo 不重聽）
        if raw is None and not force:
            raw = xlook(src, ra, rb)
            if raw is not None:
                nxmp += 1; cache[key] = {'raw': raw, 'media': os.path.basename(src), 'range': [round(ra, 3), round(rb, 3)], 'model': model_name, 'lang': lang, 'from': 'xmp'}
                try: os.makedirs(os.path.dirname(cpath), exist_ok=True); _write(cpath, cache)
                except Exception: pass
        if raw is not None: ncache += 1
        else:
            if model is None:
                import asr
                model, dev = asr.load(tools)
                emit(kind='asr', state='progress', progress=0.0, done=0, total=n, line='載入語音模型（%s）' % dev)
            wav = os.path.join(tempfile.mkdtemp(prefix='reel_asr_'), 'a.wav')
            try:
                if not extract_wav(ff, src, ra, rb, wav): warns.append('%s：抽音訊失敗（可能沒有音軌）' % sid); skipped[sid] = '抽音訊失敗'; continue
                raw = transcribe_raw(model, wav, ra, lang)
            except Exception as e:
                warns.append('%s：辨識失敗 %s: %s' % (sid, type(e).__name__, str(e)[:120])); skipped[sid] = '辨識失敗'; continue
            finally:
                try: os.remove(wav); os.rmdir(os.path.dirname(wav))
                except Exception: pass
            cache[key] = {'raw': raw, 'media': os.path.basename(src), 'range': [round(ra, 3), round(rb, 3)], 'model': model_name, 'lang': lang}
            try: os.makedirs(os.path.dirname(cpath), exist_ok=True); _write(cpath, cache)
            except Exception as e: warns.append('快取寫入失敗：%s' % e)
            xnew.setdefault(src, []).append({'range': [round(ra, 3), round(rb, 3)], 'raw': raw})
        if lang == 'zh': raw = zh_tw.convert_transcript([dict(x, w=[[p, q, t] for p, q, t in (x.get('w') or [])]) for x in raw])   # 整句看（快取存的原始詞不動）
        res[sid], lost = carry_hide(olds.get(sid), split_captions(_tokens(raw, a, b), a, b, lang), a, b); hlost += lost
        res[sid], klost = carry_card(olds.get(sid), res[sid], a, b); clost += klost
        emit(kind='asr', state='progress', progress=round(i / max(1, n), 3), done=i, total=n, line='%s：%d 句' % (sid, len(res[sid])))
    for src, items in xnew.items():                                # 新辨識的寫回素材旁邊的 .xmp
        try:
            xlook(src, 0, 0); have = {'%.3f/%.3f' % tuple(i['range']): i for i in xget[src].get('items') or [] if i.get('range')}
            for it in items: have['%.3f/%.3f' % tuple(it['range'])] = it
            xs.put(src, proj, {'asr': (XV, {'items': list(have.values())[-XMP_MAX:]})})
        except Exception as e: warns.append('.xmp 寫入失敗：%s' % e)
    if '--write' in args and res and doc.get('story'):
        for s in doc['story']:
            if s.get('id') in res: s['captions_auto'] = res[s['id']]
        _write(sf, doc)
    if hlost: warns.append('%d 句隱藏的字幕對不到新的字幕，請檢查' % hlost)
    if clost: warns.append('%d 張由字幕轉成的字卡對不到新的字幕，字卡留著（變成一般字卡），請檢查' % len(clost))
    emit(ok=True, kind='asr', hide_lost=hlost, card_lost=clost, captions=res, n=len(res), skipped=skipped, cached=ncache, from_xmp=nxmp, ms=int((time.time() - t0) * 1000),
         engine=(w.get('engine') or 'faster-whisper'), model=model_name, language=lang, warnings=warns)


if __name__ == '__main__':
    try: main()
    except SystemExit: raise
    except Exception as e:
        import traceback; traceback.print_exc(file=sys.stderr)
        emit(ok=False, error='%s: %s' % (type(e).__name__, e))
        sys.exit(1)
