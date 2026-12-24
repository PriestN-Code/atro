"""第二次確認（聲音）：每個通過的窗口有沒有人說話、說了什麼。
用 tools.json 的 whisper.python 執行（需 faster-whisper）；GPU 缺的 CUDA 函式庫從 whisper.dll_dir 載入，不安裝任何東西。
python <whisper.python> core\\speech_check.py --project <專案資料夾>
輸入 <專案>\\pipeline_out\\keep_meta.json，輸出 <專案>\\pipeline_out\\speech.csv
0.5.87：每個窗口先查素材旁邊的 .xmp（speech 項，版本＝辨識引擎設定＋語言＋前後補秒）：同一段做過就沿用；做完寫回。全部都沿用時不載入模型。"""
import csv, json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common, hashlib, xmp_sidecar as xs

sys.stdout.reconfigure(encoding='utf-8')
PROJ, _ = common.parse_project()
spec, tools = common.load_spec(PROJ), common.load_tools()
import asr                                                         # 引擎由 tools.json whisper.engine 決定（Windows faster-whisper／Mac mlx）

HALLU = ('字幕', '謝謝觀看', '感謝收看', '訂閱', '請不吝', 'Amara', '中文字幕', '由 ', '點贊', '點點頻道')
OUT = os.path.join(PROJ, 'pipeline_out')
meta = common.load_json(os.path.join(OUT, 'keep_meta.json'))
pad = spec['selection'].get('speech', {}).get('pad_s', 1.5)
LANG = common.content_lang(spec)                    # asrlang：auto 還沒偵測過＝None（讓模型自己判斷）
VER = 'speech/' + hashlib.sha1(json.dumps([tools.get('whisper'), LANG or 'auto', pad, sorted(HALLU)], ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()[:12]
xold, pre = {}, {}
for it in meta:                                                    # .xmp 裡做過的窗口：沿用
    src = common.source_path(spec, it)
    if src not in xold:
        try: xold[src] = xs.get(src, PROJ, 'speech', VER) or {}
        except Exception: xold[src] = {}
    x = xs.win_lookup(xold[src]).get(xs._wkey(it['t_s'], it['dur_s']))
    if x and isinstance(x.get('row'), dict): pre[it['name']] = dict(x['row'], name=it['name'])
if pre: print('XMP_REUSE speech %d/%d' % (len(pre), len(meta)), flush=True)
m = dev = None
if len(pre) < len(meta):
    m, dev = asr.load(tools)
    print('device', dev, flush=True)
rows = []
tmp = tempfile.mkdtemp(prefix='speech_', dir=OUT)
for it in meta:
    if it['name'] in pre: rows.append(pre[it['name']]); continue
    wav = os.path.join(tmp, it['name'] + '.wav')
    subprocess.run([tools['ffmpeg'], '-v', 'error', '-y', '-ss', str(max(0, it['t_s'] - pad)), '-t', str(it['dur_s'] + 2 * pad),
                    '-i', common.source_path(spec, it), '-vn', '-ac', '1', '-ar', '16000', wav], check=True)
    segs, _ = m.transcribe(wav, language=LANG, beam_size=5, vad_filter=True, condition_on_previous_text=False)
    segs = list(segs)
    text = ' '.join(s.text.strip() for s in segs)
    speech_s = round(sum(s.end - s.start for s in segs), 1)
    nsp = round(sum(s.no_speech_prob for s in segs) / len(segs), 2) if segs else 1.0
    lp = round(sum(s.avg_logprob for s in segs) / len(segs), 2) if segs else 0.0
    hallu = any(h in text for h in HALLU) or (LANG in ('en', 'ja') and common.is_hallucination(text, LANG, common.hallucinations(LANG)))
    has = bool(segs) and speech_s >= 0.8 and (nsp < 0.6 or lp > -1.0) and not hallu and len(text) >= 3   # 同 Whisper 的靜音規則：no_speech 高「且」logprob 低才算靜音（mlx 對清楚的人聲也常給 0.8）
    rows.append({'name': it['name'], 'has_speech': has, 'speech_s': speech_s, 'no_speech_prob': nsp,
                 'avg_logprob': lp, 'hallu': hallu, 'text': text})
    if has:
        print(it['name'], 'SPEECH', speech_s, nsp, lp, '|', text, flush=True)
    os.remove(wav)
os.rmdir(tmp)
by_src = {}
for it, r in zip(meta, rows): by_src.setdefault(common.source_path(spec, it), []).append({'t': it['t_s'], 'dur': it['dur_s'], 'row': {k: v for k, v in r.items() if k != 'name'}})
for src, items in by_src.items():                                  # 寫回素材旁邊的 .xmp
    try: xs.put(src, PROJ, {'speech': (VER, xs.win_merge(xold.get(src), items))})
    except Exception as e: print('XMP_WRITE_FAIL %s %s' % (os.path.basename(src), e), flush=True)
with open(os.path.join(OUT, 'speech.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, fieldnames=['name', 'has_speech', 'speech_s', 'no_speech_prob', 'avg_logprob', 'hallu', 'text'])
    w.writeheader(); w.writerows(rows)
print('SPEECH_DONE', len(rows), 'windows,', sum(1 for r in rows if r['has_speech']), 'with speech')
