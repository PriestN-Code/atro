"""用 ffmpeg 依剪輯清單快速做低解析度預覽（不用開剪輯軟體；用來檢查剪點與機位是否正確）。
python -I core\\render_preview.py --project <專案資料夾> --cutlist <清單.json> --out <輸出.mp4> [--height 360] [--audio <音檔>]
每段單獨抽出再串接，影格數精確等於清單。"""
import os, subprocess, sys, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8')
PROJ, args = common.parse_project()


def opt(name, default=None):
    return args[args.index(name) + 1] if name in args else default


spec, tools = common.load_spec(PROJ), common.load_tools()
fps = spec['output']['fps_num'] / spec['output']['fps_den']
cl = common.load_json(opt('--cutlist', os.path.join(PROJ, 'cutlist.json')))
out = os.path.abspath(opt('--out', os.path.join(PROJ, 'preview.mp4')))
H = int(opt('--height', 360))
audio = opt('--audio')
tmp = tempfile.mkdtemp(prefix='preview_', dir=os.path.dirname(out))
try:
    lst = []
    for c in cl['clips']:
        seg = os.path.join(tmp, 'seg%04d.mp4' % c['id'])
        subprocess.run([tools['ffmpeg'], '-v', 'error', '-y', '-ss', '%.4f' % c['in_s'], '-i', common.source_path(spec, c),
                        '-frames:v', str(c['frames']), '-an', '-vf', 'scale=-2:%d,fps=%s/%s' % (H, spec['output']['fps_num'], spec['output']['fps_den']),
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '30', '-pix_fmt', 'yuv420p'] + common.SEG_V_ONLY + [seg], check=True)
        lst.append("file '%s'" % seg.replace('\\', '/'))
    lf = os.path.join(tmp, 'list.txt')
    open(lf, 'w', encoding='utf-8').write('\n'.join(lst))
    cmd = [tools['ffmpeg'], '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lf]
    if audio:
        cmd += ['-ss', str(cl.get('start_s', 0)), '-i', audio, '-map', '0:v', '-map', '1:a:0', '-shortest', '-c:a', 'aac', '-b:a', '160k']   # wintest77：一定要指定位元率——ffmpeg 9.1（Windows 內附）把 16 kHz 單聲道用預設位元率（或 ≤69k）編 AAC 會空轉、永遠不結束
    cmd += ['-c:v', 'copy', out]
    subprocess.run(cmd, check=True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print('預覽已輸出', out, '| %d 段，%.2f 秒' % (len(cl['clips']), sum(c['frames'] for c in cl['clips']) / fps))
