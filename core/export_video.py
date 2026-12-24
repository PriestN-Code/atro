"""成品壓縮格式：把專案檔的 export 設定（影片格式、畫質、聲音）轉成 ffmpeg 參數。
用法（給其他腳本）：from export_video import encode_args; v, a, ext = encode_args(spec)
也可直接執行查看：python -I core/export_video.py --project <專案資料夾>"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CRF = {'高品質': 17, '標準': 21, '小檔案': 25}
CODECS = {
    'H.264（MP4）': ('mp4', lambda q: ['-c:v', 'libx264', '-preset', 'fast', '-crf', str(CRF[q]), '-pix_fmt', 'yuv420p']),
    'H.265／HEVC（MP4）': ('mp4', lambda q: ['-c:v', 'libx265', '-preset', 'fast', '-crf', str(CRF[q] + 4), '-pix_fmt', 'yuv420p', '-tag:v', 'hvc1']),
    'ProRes 422（MOV）': ('mov', lambda q: ['-c:v', 'prores_ks', '-profile:v', '2', '-pix_fmt', 'yuv422p10le']),
    'ProRes 422 HQ（MOV）': ('mov', lambda q: ['-c:v', 'prores_ks', '-profile:v', '3', '-pix_fmt', 'yuv422p10le']),
}
AUDIO = {'AAC 320k': ['-c:a', 'aac', '-b:a', '320k'], 'AAC 192k': ['-c:a', 'aac', '-b:a', '192k'], 'PCM（無壓縮）': ['-c:a', 'pcm_s16le']}


def encode_args(spec):
    ex = {'codec': 'H.264（MP4）', 'quality': '高品質', 'audio': 'AAC 320k'}
    ex.update(spec.get('export', {}))
    ext, vf = CODECS.get(ex['codec'], CODECS['H.264（MP4）'])
    q = ex['quality'] if ex['quality'] in CRF else '高品質'
    a = AUDIO.get(ex['audio'], AUDIO['AAC 320k'])
    if ext == 'mp4' and a[1] == 'pcm_s16le':          # MP4 不放 PCM，改 AAC 320k
        a = AUDIO['AAC 320k']
    if ext == 'mov' and a[1] == 'aac':                # ProRes 的 MOV 搭 PCM 最保險
        a = AUDIO['PCM（無壓縮）']
    return vf(q), a, ext


if __name__ == '__main__':
    import common
    proj, _ = common.parse_project()
    v, a, ext = encode_args(common.load_spec(proj))
    print('影片：', ' '.join(v), '\n聲音：', ' '.join(a), '\n容器：.' + ext)
