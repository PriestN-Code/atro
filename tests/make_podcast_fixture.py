"""合成 Podcast 測試素材（有標準答案），用來驗證 core\\speaker_switch.py。
內容：3 位講話者（用作者本人與複製聲音的錄音當語音來源，只讀取、不改動）、每人一軌獨立聲音（含串音與雜訊）、
4 台攝影機（A／B／C＋全景；各自純色底＋時間碼，B 比聲音早開 0.5 秒、C 晚開 0.3 秒）。
輸出到 tests/fixtures/demo_podcast/media/，並寫入 truth.json（每位講話者的說話區間、插話、重疊）。
python tests\\make_podcast_fixture.py [總秒數]
注意：用到 audioop（Python 3.12 以前）；只有這支測試產生器用，產品本身不依賴。"""
import array, audioop, json, math, os, random, subprocess, sys, wave
ZONE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.expanduser('~/voice-clone-studio-src')
OUT = os.path.join(ZONE, 'tests', 'fixtures', 'demo_podcast', 'media')     # W8：夾具搬出 projects/（產生的 wav／mp4 不進 git）
SR = 16000
T = float(sys.argv[1]) if len(sys.argv) > 1 else 240.0
POOLS = {'A': ['my_voice.wav'], 'B': ['clone_1_mixed.wav', 'test_mixed.wav'], 'C': ['clone_2_work.wav', 'my_voice.wav']}
GAIN_DB = {'A': 0.0, 'B': -4.0, 'C': 3.0}
BLEED_DB, NOISE_DBFS, TARGET_DBFS = -22.0, -55.0, -22.0
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 7
random.seed(SEED)


def decode(path, start=0.0):
    return subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(start), '-i', path, '-ac', '1', '-ar', str(SR), '-f', 's16le', '-'],
                          capture_output=True, check=True).stdout


def norm(b, dbfs):
    r = audioop.rms(b, 2) or 1
    return audioop.mul(b, 2, 10 ** (dbfs / 20) * 32768 / r)


TTS_TEXT = ('今天我們來聊聊最近的新聞，其實這件事情大家都很關心。我覺得重點不在於誰對誰錯，而是我們怎麼看待這個問題。'
            '你剛剛說的那個例子很有意思，不過我想補充一下背景。之前也有類似的狀況，那時候大家的反應完全不一樣。'
            '所以說到底，還是要看資料怎麼講，我們不能只憑感覺。對，我同意，但是現場的氣氛也很重要，觀眾的感受是真的。')
TTS_VOICES = {'A': 'Meijia', 'B': 'Tingting', 'C': 'Sinji'}


def tts_pool(spk):
    """Mac 沒有 ~/voice-clone-studio-src 時：用系統 say 合成語音當來源（每位講話者一種聲音）。"""
    d = os.path.join(ZONE, 'tests', '_tts'); os.makedirs(d, exist_ok=True)
    f = os.path.join(d, spk + '.aiff')
    if not os.path.exists(f):
        subprocess.run(['say', '-v', TTS_VOICES[spk], '-o', f, TTS_TEXT * 3], check=True)
    return norm(decode(f), TARGET_DBFS)


def pool(names, spk):
    if not os.path.isdir(SRC) and sys.platform == 'darwin':
        return tts_pool(spk)
    parts = [norm(decode(os.path.join(SRC, n), 20.0 if (n == 'my_voice.wav' and len(names) > 1) else 0.0), TARGET_DBFS) for n in names]
    return b''.join(parts)


pools = {k: pool(v, k) for k, v in POOLS.items()}
cursor = {k: 0 for k in pools}


def active_ratio(b, dbfs=-48.0):
    step = int(0.1 * SR) * 2
    n = max(1, len(b) // step)
    th = 10 ** (dbfs / 20) * 32768
    return sum(1 for i in range(n) if audioop.rms(b[i * step:(i + 1) * step], 2) > th) / n


def strip_lead(b, pool_bytes, spk, n):
    """去掉開頭低於 -48 dBFS 的空白，後面接著從語音來源補滿到 n 位元組。"""
    step = int(0.1 * SR) * 2
    th = 10 ** (-48.0 / 20) * 32768
    k = 0
    while k * step < len(b) and audioop.rms(b[k * step:(k + 1) * step], 2) <= th:
        k += 1
    b = b[k * step:]
    c = cursor[spk]
    while len(b) < n:
        chunk = pool_bytes[c:c + n - len(b)]
        b += chunk
        c = (c + len(chunk)) % len(pool_bytes)
    cursor[spk] = c
    return b[:n]


def take(spk, seconds):
    """從該講話者的語音來源取一段；太安靜（空白多）的片段跳過，讓『說話區間』真的有聲音。"""
    n = int(seconds * SR) * 2
    p = pools[spk]
    for _ in range(60):
        c = cursor[spk]
        out = bytearray()
        while len(out) < n:
            chunk = p[c:c + n - len(out)]
            out += chunk
            c = (c + len(chunk)) % len(p)
        cursor[spk] = c
        out = bytearray(strip_lead(bytes(out), p, spk, n))
        if active_ratio(bytes(out)) >= 0.7:
            return bytes(out)
        cursor[spk] = (cursor[spk] + SR * 2) % len(p) // 2 * 2     # 往後跳 1 秒再試
    return bytes(out)


# --- 排劇本 ---
names = ['A', 'B', 'C']
iv = {k: [] for k in names}          # (start, end, kind)
overlaps = []                        # 兩人同時開口的區間
t, last, forced = 1.0, None, None
while t < T - 10:
    spk = forced or random.choice([x for x in names if x != last])
    forced = None
    L = random.uniform(4, 13)
    start = t
    iv[spk].append((round(start, 3), round(start + L, 3), 'turn'))
    others = [x for x in names if x != spk]
    if random.random() < 0.55:                        # 對方短促附和（嗯、對）
        o = random.choice(others)
        bt = random.uniform(start + 1.5, start + L - 1.2)
        iv[o].append((round(bt, 3), round(bt + random.uniform(0.35, 0.7), 3), 'backchannel'))
    last = spk
    if random.random() < 0.2:                         # 真重疊：下一位搶在這位結束前 1.6 秒開口
        forced = random.choice(others)
        ov = 5.0 if random.random() < 0.35 else 1.6          # 偶爾來一段長重疊（5 秒）
        overlaps.append((round(start + L - ov, 3), round(start + L, 3)))
        t = start + L - ov
    else:
        t = start + L + random.uniform(0.3, 1.2)

# --- 做聲軌 ---
total = int(T * SR) * 2
raw = {k: bytearray(total) for k in names}
for k in names:
    for s, e, kind in iv[k]:
        seg = take(k, e - s)
        if kind == 'backchannel':
            seg = audioop.mul(seg, 2, 0.8)
        off = int(s * SR) * 2
        raw[k][off:off + len(seg)] = audioop.add(bytes(raw[k][off:off + len(seg)]), seg[:total - off], 2)
tracks = {}
for k in names:
    sig = audioop.mul(bytes(raw[k]), 2, 10 ** (GAIN_DB[k] / 20))
    tracks[k] = sig
mix = bytes(total)
for k in names:
    mix = audioop.add(mix, tracks[k], 2)
final = {}
for k in names:
    x = tracks[k]
    for j in names:
        if j != k:
            delayed = bytes(320) + tracks[j][:-320]      # 10ms 延遲的串音
            x = audioop.add(x, audioop.mul(delayed, 2, 10 ** (BLEED_DB / 20)), 2)
    noise = array.array('h', [int(random.gauss(0, 10 ** (NOISE_DBFS / 20) * 32768)) for _ in range(SR)]).tobytes()
    x = audioop.add(x, (noise * (int(T) + 1))[:total], 2)
    final[k] = x


def write(path, chans):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, 'wb') as w:
        w.setnchannels(len(chans)); w.setsampwidth(2); w.setframerate(SR)
        if len(chans) == 1:
            w.writeframes(chans[0])
        else:
            a = [array.array('h', c) for c in chans]
            out = array.array('h', [0] * (len(a[0]) * len(a)))
            for i, x in enumerate(a):
                out[i::len(a)] = x
            w.writeframes(out.tobytes())


write(os.path.join(OUT, 'tracks_ab.wav'), [final['A'], final['B']])     # 多聲道檔：ch0＝A、ch1＝B
write(os.path.join(OUT, 'track_c.wav'), [final['C']])                  # 獨立檔：C
write(os.path.join(OUT, 'master_mix.wav'), [mix])

# 標準答案：依乾淨訊號（未加串音與雜訊）實際有聲音的區間，空隙 ≤0.5 秒併起來、短於 0.3 秒丟掉
def activity(sig, dbfs=-42.0, gap=0.5, minlen=0.3):
    step = int(0.02 * SR) * 2
    th = 10 ** (dbfs / 20) * 32768
    flags = [audioop.rms(sig[i * step:(i + 1) * step], 2) > th for i in range(len(sig) // step)]
    runs, st = [], None
    for i, f in enumerate(flags + [False]):
        if f and st is None:
            st = i
        elif not f and st is not None:
            runs.append([st * 0.02, i * 0.02]); st = None
    out = []
    for r in runs:
        if out and r[0] - out[-1][1] <= gap:
            out[-1][1] = r[1]
        else:
            out.append(r)
    return [[round(a, 2), round(b, 2)] for a, b in out if b - a >= minlen]


act = {k: activity(tracks[k]) for k in names}

# --- 攝影機（純色＋時間碼）---
FONT = '/System/Library/Fonts/Supplemental/Arial.ttf' if sys.platform == 'darwin' else 'C\\:/Windows/Fonts/arial.ttf'
cams = [('cam_a.mp4', 'CAM A', '0xC83232', T, 0.0), ('cam_b.mp4', 'CAM B', '0x32A050', T + 0.5, 0.5),
        ('cam_c.mp4', 'CAM C', '0x3250C8', T - 0.3, -0.3), ('cam_wide.mp4', 'WIDE', '0x808080', T, 0.0)]
HAS_DRAWTEXT = ' drawtext ' in subprocess.run(['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True).stdout   # Homebrew ffmpeg 9 沒編 freetype：不疊時間碼（驗證只看顏色）
for fn, label, color, d, off in cams:
    vf = "drawtext=fontfile='%s':text='%s %%{pts\\:hms}':fontsize=40:fontcolor=white:x=20:y=20" % (FONT, label) if HAS_DRAWTEXT else 'null'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=%s:s=640x360:r=30:d=%.3f' % (color, d), '-vf', vf,
                    '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '30', '-pix_fmt', 'yuv420p', os.path.join(OUT, fn)], check=True)
json.dump({'T': T, 'seed': SEED, 'intervals': iv, 'overlaps': overlaps, 'activity': act, 'camera_offsets': {c[0]: c[4] for c in cams}, 'gain_db': GAIN_DB, 'bleed_db': BLEED_DB,
           'noise_dbfs': NOISE_DBFS}, open(os.path.join(OUT, 'truth.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('fixture OK', T, '秒；區間數', {k: len(v) for k, v in iv.items()})
