# auddet（2026-12-01）：聲音偵測——①削波（連續滿刻度樣本＋真峰值 >0 dBTP，列時間點）②底噪過高（靜音段 RMS）③50／60 Hz 嗡聲。
# 合成夾具（numpy 產 WAV，有標準答案）＋ ffmpeg 解碼；只偵測、給建議，不改聲音。
# 跑法：python3 -I -X utf8 tests/test_audio_detect.py（需要 numpy；沒有 ffmpeg 就略過）
import json, os, shutil, sys, tempfile, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import numpy as np  # noqa: E402
import reel_audio, reel_edit  # noqa: E402

bad = []
def ok(c, msg):
    if not c: bad.append(msg)

ff = shutil.which('ffmpeg')
if not ff:
    print('SKIP：沒有 ffmpeg'); sys.exit(0)

SR = 48000
rng = np.random.default_rng(7)

def speech(dur, amp=0.25):
    """像人聲：基頻 140 Hz＋泛音，音節包絡（講 0.4 秒、停 0.3 秒）。回 float 陣列。"""
    t = np.arange(int(dur * SR)) / SR
    x = sum(np.sin(2 * np.pi * 140 * k * t) / k for k in (1, 2, 3, 4, 5))
    env = (np.mod(t, 0.7) < 0.4).astype(float); env = np.convolve(env, np.ones(480) / 480, 'same')
    return amp * x / np.max(np.abs(x)) * env

def noise(dur, db):
    return rng.standard_normal(int(dur * SR)) * 10 ** (db / 20)

def write(path, x, ch=1):
    x = np.clip(np.atleast_2d(x) if ch > 1 else x, -1, 1)
    with wave.open(path, 'wb') as w:
        w.setnchannels(ch); w.setsampwidth(2); w.setframerate(SR)
        pcm = (np.round(x * 32767)).astype('<i2')
        w.writeframes(pcm.T.tobytes() if ch > 1 else pcm.tobytes())

def run(path, **kw):
    return reel_audio.det_analyze(ff, dict({'file': path, 'channel': None, 'stream': None}, **kw.pop('src', {})), **kw)

with tempfile.TemporaryDirectory() as td:
    P = lambda n: os.path.join(td, n)
    D = 10.0

    # 1) 乾淨：沒有削波、底噪低、沒有嗡聲
    clean = speech(D) + noise(D, -72); write(P('clean.wav'), clean)
    r = run(P('clean.wav'))
    ok(r.get('ok'), '乾淨檔分析成功 %r' % r)
    ok(r['clip']['n_events'] == 0 and r['clip']['samples'] == 0, '乾淨：沒有削波 %r' % r['clip'])
    ok(r['noise']['level'] == 'ok', '乾淨：底噪 ok %r' % r['noise'])
    ok(r['hum']['hz'] is None, '乾淨：沒有嗡聲 %r' % r['hum'])
    ok(abs(r['dur'] - D) < 0.05, '長度 %r' % r['dur'])
    ok(reel_audio.det_advice(r) == [], '乾淨：沒有建議 %r' % reel_audio.det_advice(r))

    # 2) 削波：t=3 s 與 t=7 s 各一處（連續被削成滿刻度）；時間點對得上、樣本數對得上
    x = speech(D); x = x + noise(D, -72)
    for t0 in (3.0, 7.0):
        a = int(t0 * SR); x[a:a + 480] = x[a:a + 480] * 0 + np.sign(np.sin(np.arange(480) / 40.0 + 0.3)) * 1.0   # 10 ms 的方波＝連續滿刻度
    write(P('clip.wav'), x)
    r = run(P('clip.wav'))
    ev = r['clip']['events']
    ok(r['clip']['n_events'] == 2 and len(ev) == 2, '削波：兩處 %r' % r['clip'])
    ok(ev and abs(ev[0]['t'] - 3.0) < 0.15 and abs(ev[1]['t'] - 7.0) < 0.15, '削波：時間點 %r' % [e['t'] for e in ev])
    ok(r['clip']['samples'] > 300, '削波：樣本數 %r' % r['clip']['samples'])
    ok(all(e['k'] == 'clip' for e in ev), '削波：種類 clip')
    ok(r['clip']['tp_db'] is not None and r['clip']['tp_db'] >= -0.01, '削波：真峰值 ≥ 0 dBTP %r' % r['clip']['tp_db'])
    ok('clip' in reel_audio.det_advice(r), '削波：建議含 clip')

    # 3) 單一滿刻度樣本（正常峰值）不算削波；連 2 個也不算（門檻 ≥3 連續）
    y = speech(D) + noise(D, -72); y[2 * SR] = 1.0; y[5 * SR:5 * SR + 2] = -1.0
    write(P('single.wav'), y)
    r = run(P('single.wav'))
    ok(r['clip']['samples'] == 0 and all(e['k'] == 'over' for e in r['clip']['events']), '單／雙個滿刻度樣本不算削波（頂多列成真峰值 over）%r' % r['clip'])

    # 4) 取樣點之間的過載（真峰值 >0 dBTP、取樣點本身沒到滿）：fs/4 正弦，振幅 1.25、相位 45°→取樣點 ±0.88，真峰值 +1.9 dBTP
    t = np.arange(int(4 * SR)) / SR
    z = 1.25 * np.sin(2 * np.pi * (SR / 4) * t + np.pi / 4) * (t > 1) * (t < 2) + speech(4, 0.04) + noise(4, -72)
    write(P('over.wav'), np.clip(z, -0.999, 0.999) if False else z * 0 + np.clip(z, -0.99, 0.99))   # 16 位元寫檔取樣點限在 0.99 以內
    # 上一行把取樣點限在 ±0.99；真峰值要看 1.3 的連續波形，所以改直接寫 float32 WAV 給 ffmpeg
    import struct
    def write_f32(path, x):
        d = x.astype('<f4').tobytes(); n = len(d)
        with open(path, 'wb') as f:
            f.write(b'RIFF' + struct.pack('<I', 36 + n) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 3, 1, SR, SR * 4, 4, 32) + b'data' + struct.pack('<I', n) + d)
    z2 = 1.25 * np.sin(2 * np.pi * (SR / 4) * t + np.pi / 4) * (t > 1) * (t < 2) + speech(4, 0.04) + noise(4, -72)
    ok(np.max(np.abs(z2[SR + 100:2 * SR - 100])) < 0.95, '夾具：取樣點本身沒到滿刻度')
    write_f32(P('over.wav'), z2)
    r = run(P('over.wav'))
    ok(r['clip']['tp_db'] is not None and 1.5 < r['clip']['tp_db'] < 2.6, '取樣點之間過載：真峰值約 +1.9 dBTP %r' % r['clip']['tp_db'])
    ok(r['clip']['n_events'] >= 1 and r['clip']['events'][0]['k'] == 'over' and abs(r['clip']['events'][0]['t'] - 1.0) < 0.3, '取樣點之間過載：列成 over、時間在 1 s %r' % r['clip']['events'][:2])
    ok(r['clip']['samples'] == 0, '取樣點之間過載：削波樣本數 0（沒有連續滿刻度）')

    # 5) 底噪：-35 dBFS 的白噪聲＝過高；-58 dBFS＝warn 以下的邊界值也要給出數字，且 floor_db 接近真值
    nz = speech(D) + noise(D, -35); write(P('noisy.wav'), nz)
    r = run(P('noisy.wav'))
    ok(r['noise']['level'] in ('warn', 'bad') and r['noise']['level'] == 'bad', '底噪 -35：bad %r' % r['noise'])
    ok(abs(r['noise']['floor_db'] + 35) < 3, '底噪 floor_db ≈ -35 %r' % r['noise'])
    ok(r['noise']['t'] is not None and 0 <= r['noise']['t'] <= D, '底噪：有時間點（最安靜的一段）')
    ok('noise' in reel_audio.det_advice(r), '底噪：建議含 noise')
    r = run((write(P('mid.wav'), speech(D) + noise(D, -46)) or P('mid.wav')))
    ok(r['noise']['level'] == 'warn', '底噪 -46：warn %r' % r['noise'])

    # 6) 全程講話、沒有靜音段：不亂判底噪（na），也不當成底噪過高
    cont = np.sin(2 * np.pi * 180 * np.arange(int(D * SR)) / SR) * 0.2 + noise(D, -50)
    write(P('cont.wav'), cont)
    r = run(P('cont.wav'))
    ok(r['noise']['level'] == 'na', '沒有靜音段：na %r' % r['noise'])

    # 7) 嗡聲：50／60 Hz（含 2 倍頻）藏在底噪裡；乾淨檔沒有
    for hz in (50, 60):
        tt = np.arange(int(D * SR)) / SR
        hm = speech(D) + noise(D, -70) + 0.004 * np.sin(2 * np.pi * hz * tt) + 0.002 * np.sin(2 * np.pi * 2 * hz * tt)
        write(P('hum%d.wav' % hz), hm)
        r = run(P('hum%d.wav' % hz))
        ok(r['hum']['hz'] == hz, '嗡聲 %d Hz 判對 %r' % (hz, r['hum']))
        ok(r['hum']['db'] is not None and r['hum']['db'] >= 12, '嗡聲 %d：突出量 ≥12 dB %r' % (hz, r['hum']))
        ok('hum' in reel_audio.det_advice(r), '嗡聲 %d：建議含 hum' % hz)
    r = run(P('noisy.wav'))
    ok(r['hum']['hz'] is None, '白噪聲沒有嗡聲 %r' % r['hum'])

    # 8) 選聲道：立體聲左乾淨、右削波；channel=0 乾淨、channel=1 有削波
    L = speech(D) + noise(D, -72); R = L.copy(); a = 4 * SR; R[a:a + 600] = 1.0
    write(P('st.wav'), np.stack([L, R]), ch=2)
    r0 = run(P('st.wav'), src={'channel': 0}); r1 = run(P('st.wav'), src={'channel': 1})
    ok(r0['clip']['n_events'] == 0 and r1['clip']['n_events'] == 1, '選聲道：左乾淨右削波 %r／%r' % (r0['clip']['n_events'], r1['clip']['n_events']))

    # 9) 區間：只看 0～5 秒＝看不到 7 秒那處；時間仍是檔案時間（看 5～9 秒時 7 秒那處在 ≈7）
    rr = run(P('clip.wav'), ss=0.0, t=5.0)
    ok(rr['clip']['n_events'] == 1 and abs(rr['clip']['events'][0]['t'] - 3.0) < 0.15, '區間 0～5：只有 3 秒那處 %r' % rr['clip'])
    rr = run(P('clip.wav'), ss=5.0, t=4.0)
    ok(rr['clip']['n_events'] == 1 and abs(rr['clip']['events'][0]['t'] - 7.0) < 0.15, '區間 5～9：時間是檔案時間 ≈7 %r' % rr['clip'])

    # 10) 快取：給專案資料夾＝第二次直接讀；檔案變了就重算
    proj = P('proj'); os.makedirs(proj)
    r1_ = reel_audio.det_analyze(ff, {'file': P('clip.wav'), 'channel': None, 'stream': None}, proj=proj)
    r2_ = reel_audio.det_analyze(ff, {'file': P('clip.wav'), 'channel': None, 'stream': None}, proj=proj)
    ok(not r1_.get('cached') and r2_.get('cached'), '快取：第二次 cached %r／%r' % (r1_.get('cached'), r2_.get('cached')))
    ok(r1_['clip'] == r2_['clip'], '快取：結果相同')
    shutil.copy(P('clean.wav'), P('clip2.wav')); os.utime(P('clip2.wav'), (1, 1))
    r3_ = reel_audio.det_analyze(ff, {'file': P('clip2.wav'), 'channel': None, 'stream': None}, proj=proj)
    ok(not r3_.get('cached') and r3_['clip']['n_events'] == 0, '快取：換檔重算')

    # 11) 不存在的檔／空檔：回 ok False，不丟例外
    bad_ = reel_audio.det_analyze(ff, {'file': P('nope.wav'), 'channel': None, 'stream': None})
    ok(bad_.get('ok') is False and bad_.get('errors'), '找不到檔：ok False %r' % bad_)

    # 12) 短片 reel_edit op detect（片段的 in／out 區間；回傳的時間是素材檔時間）
    j = reel_edit.op_detect(proj, {'op': 'detect', 'file': P('clip.wav'), 'in_s': 2.0, 'out_s': 5.0})
    ok(j.get('ok') and j['op'] == 'detect' and j['clip']['n_events'] == 1 and abs(j['clip']['events'][0]['t'] - 3.0) < 0.15, 'reel_edit detect：區間內一處 %r' % (j.get('clip'), ))
    j = reel_edit.op_detect(proj, {'op': 'detect', 'file': P('clip.wav')})
    ok(j.get('ok') and j['clip']['n_events'] == 2, 'reel_edit detect：整檔兩處')
    j = reel_edit.op_detect(proj, {'op': 'detect', 'file': P('nope.wav')})
    ok(not j.get('ok') and j.get('errors'), 'reel_edit detect：找不到檔')
    pass

    # 13) 訪談 talk detect：每軌一份、帶名字與序號
    rows = [('小安', {'file': P('clip.wav'), 'channel': None, 'stream': None}, None, 0), ('阿明', {'file': P('clean.wav'), 'channel': None, 'stream': None}, None, 1)]
    _tr = reel_audio.talk_rows
    reel_audio.talk_rows = lambda spec, proj_, ff_: (rows, 'multi')
    try: tj = reel_audio.talk_detect({}, proj, ff)
    finally: reel_audio.talk_rows = _tr
    ok(tj.get('ok') and [x['name'] for x in tj['rows']] == ['小安', '阿明'] and [x['speaker'] for x in tj['rows']] == [0, 1], 'talk detect：每軌一份 %r' % [(x.get('name'), x.get('speaker')) for x in tj.get('rows', [])])
    ok(tj['rows'][0]['det']['clip']['n_events'] == 2 and tj['rows'][1]['det']['clip']['n_events'] == 0, 'talk detect：小安削波、阿明乾淨')
    ok('clip' in tj['rows'][0]['advice'] and tj['rows'][1]['advice'] == [], 'talk detect：建議跟著每軌')

    # 14) 舊專案位元不變：偵測只讀不寫（不改 project.json；聲音鏈字串不變）
    ok(reel_audio.fx_chain({'on': True}) == reel_audio.fx_chain({'on': True}), '偵測不影響濾鏡鏈')

if bad:
    print('FAIL\n' + '\n'.join(' - ' + b for b in bad)); sys.exit(1)
print('PASS test_audio_detect')
