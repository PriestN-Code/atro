"""壓力測試：合成邊界素材 → new_project --suggest / 建專案，記成功／耗時／峰值記憶體。
用法：python3 -I tests/stress/stress_import.py <工作目錄(scratchpad)> [--many N]
所有素材與專案都建在工作目錄；輸出一行一筆 JSON，並寫 <工作目錄>/stress_results.jsonl。"""
import json, os, re, subprocess, sys, time
W = os.path.abspath(sys.argv[1]); N = int(sys.argv[sys.argv.index('--many') + 1]) if '--many' in sys.argv else 200
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FF = 'ffmpeg -y -loglevel error '
def sh(c): subprocess.run(c, shell=True, check=False)
def vid(p, extra='', dur=2, size='320x180', a=True):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    au = '-f lavfi -i sine=f=440:d=%d -shortest' % dur if a else '-an'
    sh(f'{FF}-f lavfi -i testsrc=s={size}:d={dur}:r=30 {au} {extra} "{p}"')
F = os.path.join(W, 'fx'); os.makedirs(F, exist_ok=True)
def mk():
    c = {}
    d = f'{F}/cn_space/中文 資料夾/子 目錄'; vid(f'{d}/測試 影片 1.mp4'); vid(f'{d}/測試 影片 2.mov'); c['中文空白路徑'] = f'{F}/cn_space'
    d = f'{F}/zero'; os.makedirs(d, exist_ok=True); open(f'{d}/empty.mp4', 'w').close(); vid(f'{d}/ok.mp4'); c['0位元組檔'] = d
    d = f'{F}/broken'; vid(f'{d}/ok.mp4', dur=3); sh(f'head -c 4000 "{d}/ok.mp4" > "{d}/trunc.mp4"'); sh(f'head -c 3000 /dev/urandom > "{d}/garbage.mov"'); c['壞檔截斷'] = d
    d = f'{F}/audio_only'; os.makedirs(d, exist_ok=True); sh(f'{FF}-f lavfi -i sine=d=3 "{d}/a.wav"'); sh(f'{FF}-f lavfi -i sine=f=300:d=3 "{d}/b.wav"'); c['只有音檔'] = d
    d = f'{F}/photos'; os.makedirs(d, exist_ok=True)
    for i in range(3): sh(f'{FF}-f lavfi -i testsrc=s=640x480 -frames:v 1 "{d}/p{i}.jpg"')
    c['只有照片'] = d
    d = f'{F}/vfr'; vid(f'{d}/vfr.mp4', '-vf "setpts=PTS*(1+0.3*sin(N/5))" -vsync vfr -metadata:s:v rotate=90', dur=3, size='360x640'); c['VFR直拍'] = d
    d = f'{F}/hevc10'; vid(f'{d}/h.mov', '-c:v libx265 -pix_fmt yuv420p10le -tag:v hvc1', dur=2); c['HEVC10bit'] = d
    d = f'{F}/hdr'; vid(f'{d}/hdr.mp4', '-c:v libx265 -pix_fmt yuv420p10le -color_primaries bt2020 -color_trc arib-std-b67 -colorspace bt2020nc -tag:v hvc1', dur=2); c['HDR-HLG'] = d
    d = f'{F}/short1s'; vid(f'{d}/s.mp4', dur=1); vid(f'{d}/t.mp4', dur=0.1); c['超短'] = d
    d = f'{F}/many'; os.makedirs(d, exist_ok=True)
    vid(f'{d}/_base.mp4', dur=1, size='160x90')
    for i in range(N): os.link(f'{d}/_base.mp4', f'{d}/c{i:04d}.mp4') if not os.path.exists(f'{d}/c{i:04d}.mp4') else None
    c[f'大量{N}檔'] = d
    d = f'{F}/deep' + '/x' * 25; vid(f'{d}/deep.mp4'); c['深層25層'] = f'{F}/deep'
    d = f'{F}/dupname'; vid(f'{d}/a/clip.mp4'); vid(f'{d}/b/clip.mp4', dur=3); c['同名不同夾'] = d
    d = f'{F}/noaudio'; vid(f'{d}/v1.mp4', a=False); vid(f'{d}/v2.mp4', a=False); c['無收音影片'] = d
    d = f'{F}/talk2'; vid(f'{d}/cam_wide.mp4', dur=4); vid(f'{d}/cam_b.mp4', dur=4); sh(f'{FF}-f lavfi -i sine=d=4 "{d}/A.wav"'); sh(f'{FF}-f lavfi -i sine=f=500:d=4 "{d}/B.wav"'); c['訪談2人2機'] = d
    return c
def run(name, cmd):
    t = time.time(); p = subprocess.run(['/usr/bin/time', '-l'] + cmd, capture_output=True, text=True, timeout=300)
    m = re.search(r'(\d+)\s+maximum resident set size', p.stderr); mem = int(m.group(1)) // 1048576 if m else None
    err = ''
    if p.returncode:
        lines = [l for l in (p.stderr.splitlines() + p.stdout.splitlines()) if l.strip() and 'resident' not in l and 'real' not in l]
        err = (lines[-1] if lines else '')[:160]
    last = p.stdout.strip().splitlines()[-1][:120] if p.stdout.strip() else ''
    return {'情境': name, 'rc': p.returncode, '秒': round(time.time() - t, 1), 'MB': mem, '錯誤': err, '輸出': last}
res = []; out = open(os.path.join(W, 'stress_results.jsonl'), 'w')
for name, d in mk().items():
    for mode in ('talk', 'reel'):
        r = run(f'{name}/{mode}/--suggest', ['python3', '-X', 'utf8', f'{ROOT}/core/new_project.py', '--suggest', '--media', d, '--mode', mode])
        out.write(json.dumps(r, ensure_ascii=False) + '\n'); out.flush(); print(json.dumps(r, ensure_ascii=False))
    r = run(f'{name}/reel/建專案', ['python3', '-X', 'utf8', f'{ROOT}/core/new_project.py', '--media', d, '--mode', 'reel', '--dir', f'{W}/projects'])
    out.write(json.dumps(r, ensure_ascii=False) + '\n'); print(json.dumps(r, ensure_ascii=False))
