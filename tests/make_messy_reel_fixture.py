"""產一組「雜亂」的 Reels 測試素材（直式手機片＋rotation 中繼、橫式 4K、方形、60fps、VFR、ProRes、無聲、照片、子資料夾、
大小寫混雜檔名、._ 雜檔、1 秒超短片），給 REEL 版面／new_project 掃描／reel_data／reel_render 測強韌性。
python -I tests/make_messy_reel_fixture.py --src <來源影片資料夾（只讀）> --out <輸出資料夾> [--force]
來源只讀：只用 ffmpeg -ss 讀片段，不寫入來源資料夾。預設來源 ~/Developer/test_media/小安預錄_10min（3 台 4K HEVC，8 分鐘片段；原檔 ~/Downloads/小安預錄 12/02 已刪）。
輸出最後一行印 JSON：{out, files:[{rel, w, h, rot, fps, codec, audio, dur}]}"""
import json, os, subprocess, sys
sys.stdout.reconfigure(encoding='utf-8')
A = sys.argv[1:]
def arg(n, d=None): return A[A.index(n) + 1] if n in A else d
SRC = os.path.expanduser(arg('--src', r'S:\桌面B5\小安預錄' if os.name == 'nt' else '~/Developer/test_media/小安預錄_10min'))
OUT = os.path.abspath(os.path.expanduser(arg('--out') or sys.exit('需要 --out <輸出資料夾>')))
FORCE = '--force' in A
FF, FP = 'ffmpeg', 'ffprobe'
srcs = sorted(os.path.join(SRC, f) for f in os.listdir(SRC) if f.lower().endswith(('.mp4', '.mov')) and not f.startswith('.'))
if not srcs: sys.exit('來源資料夾沒有影片：' + SRC)
src = lambda i: srcs[i % len(srcs)]
_dur = {}


def clamp_ss(i, ss, need):                          # 起點超過來源長度（來源比 Mac 那份短）就往前挪，不然 ffmpeg 吐出沒有串流的空檔
    p = src(i)
    if p not in _dur:
        r = subprocess.run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p], capture_output=True, text=True)
        try: _dur[p] = float(r.stdout.strip())
        except ValueError: _dur[p] = 0.0
    return ss if not _dur[p] or ss + need + 1 <= _dur[p] else max(0, int(_dur[p]) - need - 1)

PORT = 'crop=ih*9/16:ih,scale=1080:1920'           # 4K 橫式 → 直式 1080×1920（中間裁）
SQ = 'crop=ih:ih,scale=1080:1080'
if sys.platform == 'darwin':                        # Mac：Apple 晶片硬體編碼＋硬解
    HEVC = ['-c:v', 'hevc_videotoolbox', '-q:v', '60', '-tag:v', 'hvc1']
    H264 = ['-c:v', 'h264_videotoolbox', '-q:v', '60']
    HWDEC = ['-hwaccel', 'videotoolbox']
else:                                               # Windows／Linux：有 NVIDIA 就 NVENC，否則 libx265／libx264（2026-11-03 Windows 相容）
    def _nvenc():
        try: return 'h264_nvenc' in subprocess.run([FF, '-hide_banner', '-encoders'], capture_output=True, text=True, timeout=20).stdout and subprocess.run(['nvidia-smi', '-L'], capture_output=True, timeout=10).returncode == 0
        except Exception: return False
    if _nvenc():
        HEVC = ['-c:v', 'hevc_nvenc', '-preset', 'p4', '-cq', '28', '-pix_fmt', 'yuv420p', '-tag:v', 'hvc1']   # 來源 4:2:2 10-bit：NVENC H.264 不吃（No capable devices found），先轉 4:2:0
        H264 = ['-c:v', 'h264_nvenc', '-preset', 'p4', '-cq', '28', '-pix_fmt', 'yuv420p']
    else:
        HEVC = ['-c:v', 'libx265', '-preset', 'veryfast', '-crf', '28', '-pix_fmt', 'yuv420p', '-tag:v', 'hvc1']
        H264 = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p']
    HWDEC = []
AAC = ['-c:a', 'aac', '-b:a', '128k', '-ac', '2']
# rel, 來源序號, 起點秒, 長度, 濾鏡, 視訊參數, 有聲, 旋轉中繼（display_rotation，逆時針度數；0＝不加）, 額外參數
JOBS = [
    ('iPhone/IMG_0012.MOV', 0, 120, 12, PORT + ',transpose=clock', HEVC, True, 90, []),        # iPhone 寫法：橫的像素＋rotation 90
    ('iPhone/IMG_0013.MOV', 1, 300, 8, PORT + ',fps=60,transpose=clock', HEVC, True, 90, ['-r', '60']),   # 同上＋60fps
    ('iPhone/img_0015.mov', 2, 420, 10, PORT + ",select='not(mod(n\\,3))+gt(random(0)\\,0.55)'", HEVC, True, 0, ['-fps_mode', 'vfr']),  # 真直式像素、VFR、小寫檔名
    ('iPhone/IMG_0016.MOV', 0, 600, 6, PORT + ',transpose=cclock', HEVC, True, 270, []),        # 手機倒著拿：rotation 270
    ('Camera/C0001.MP4', 1, 200, 15, 'scale=3840:2160', HEVC, True, 0, []),                      # 橫式 4K HEVC 23.976
    ('Camera/c0002.mp4', 2, 700, 20, 'scale=3840:2160', H264, True, 0, []),                      # 橫式 4K H.264、小寫
    ('Camera/Day2/Clip_ProRes.mov', 0, 800, 6, 'scale=1920:1080', ['-c:v', 'prores_ks', '-profile:v', '0'], True, 0, []),   # ProRes 422 Proxy
    ('Camera/Day2/IMG_0030.MOV', 1, 900, 9, PORT + ',fps=60,transpose=clock', HEVC, True, 90, ['-r', '60']),   # 第三層子資料夾
    ('Square_1080.mp4', 2, 500, 7, SQ, H264, False, 0, []),                                       # 方形、無聲
    ('mute_broll.MOV', 0, 930, 9, 'scale=1920:1080', H264, False, 0, []),                        # 橫式 1080p 無聲
    ('short_1s.MP4', 1, 50, 1, PORT, H264, True, 0, []),                                         # 1 秒超短片
]
PHOTOS = [('iPhone/IMG_0021.JPG', 0, 130, PORT), ('封面照片.png', 1, 330, SQ), ('Camera/DSC0042.jpg', 2, 760, 'scale=3840:2160')]


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode: sys.exit('失敗：%s\n%s' % (' '.join(cmd), r.stderr[-1500:]))


def remove(p):                                      # Windows：ffmpeg 剛寫完的檔會被防毒／索引短暫鎖住，刪不掉就等一下再試
    import time
    for k in range(20):
        try: os.remove(p); return
        except PermissionError:
            if k == 19: raise
            time.sleep(0.25)


def probe(p):
    r = subprocess.run([FP, '-v', 'error', '-show_entries', 'stream=codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate:stream_side_data=rotation:format=duration',
                        '-of', 'json', p], capture_output=True, text=True)
    j = json.loads(r.stdout or '{}'); v = next((s for s in j.get('streams', []) if s.get('codec_type') == 'video'), {})
    rot = next((int(sd.get('rotation', 0)) for sd in v.get('side_data_list', []) if 'rotation' in sd), 0)
    fr = v.get('avg_frame_rate', '0/1'); n, d = (fr.split('/') + ['1'])[:2]
    return {'w': v.get('width'), 'h': v.get('height'), 'rot': rot, 'fps': round(float(n) / float(d), 3) if float(d or 0) else 0,
            'vfr': v.get('avg_frame_rate') != v.get('r_frame_rate'), 'codec': v.get('codec_name'),
            'audio': any(s.get('codec_type') == 'audio' for s in j.get('streams', [])), 'dur': round(float((j.get('format') or {}).get('duration') or 0), 2)}


os.makedirs(OUT, exist_ok=True)
files = []
for rel, si, ss, dur, vf, venc, aud, rot, extra in JOBS:
    dst = os.path.join(OUT, rel); os.makedirs(os.path.dirname(dst), exist_ok=True)
    if FORCE or not os.path.exists(dst):
        tmp = dst + '.tmp' + os.path.splitext(dst)[1]
        cmd = [FF, '-y', '-v', 'error'] + HWDEC + ['-ss', str(clamp_ss(si, ss, dur)), '-t', str(dur), '-i', src(si), '-vf', vf] + venc + extra
        cmd += (AAC if aud else ['-an']) + ['-map_metadata', '-1', tmp]      # 一律先寫 .tmp：中途失敗不會留下半截檔被當成「已有」
        run(cmd)
        if rot:                                   # rotation 中繼只能在輸入端加：再 remux 一次（不重編碼）
            run([FF, '-y', '-v', 'error', '-display_rotation:v:0', str(rot), '-i', tmp, '-c', 'copy', dst]); remove(tmp)
        else: os.replace(tmp, dst)
    files.append(dict(rel=rel, **probe(dst)))
for rel, si, ss, vf in PHOTOS:
    dst = os.path.join(OUT, rel); os.makedirs(os.path.dirname(dst), exist_ok=True)
    if FORCE or not os.path.exists(dst):
        run([FF, '-y', '-v', 'error', '-ss', str(clamp_ss(si, ss, 1)), '-i', src(si), '-frames:v', '1', '-vf', vf] + (['-q:v', '3'] if rel.lower().endswith('.jpg') else []) + [dst])
    files.append(dict(rel=rel, **probe(dst)))
heic = os.path.join(OUT, 'iPhone/IMG_0022.HEIC')                # HEIC：ffmpeg 不一定能寫，用 macOS 內建 sips 由 JPG 轉
if (FORCE or not os.path.exists(heic)) and sys.platform == 'darwin':
    subprocess.run(['sips', '-s', 'format', 'heic', os.path.join(OUT, 'iPhone/IMG_0021.JPG'), '--out', heic], capture_output=True)
if os.path.exists(heic): files.append(dict(rel='iPhone/IMG_0022.HEIC', **probe(heic)))
junk = os.path.join(OUT, 'iPhone/._IMG_0012.MOV')              # macOS 在 exFAT／NAS 上留的 AppleDouble 雜檔（不是影片）
if not os.path.exists(junk): open(junk, 'wb').write(b'\x00\x05\x16\x07\x00\x02\x00\x00Mac OS X        ' + b'\x00' * 64)
open(os.path.join(OUT, 'iPhone/notes.txt'), 'w', encoding='utf-8').write('這不是素材（掃描應略過）\n')
for f in files: print('%-32s %5sx%-5s rot=%-4s fps=%-7s vfr=%-5s %-9s 聲音=%-5s %6.2fs' % (f['rel'], f['w'], f['h'], f['rot'], f['fps'], f['vfr'], f['codec'], f['audio'], f['dur']))
print(json.dumps({'out': OUT, 'files': files}, ensure_ascii=False))
