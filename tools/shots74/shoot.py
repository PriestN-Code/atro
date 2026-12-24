#!/usr/bin/env python3
"""重截公開 README 的三張主畫面截圖（zh／en 各一組）。用法：
  python3 tools/shots74/shoot.py --repo <含 desktop/node_modules 的 repo> --out <輸出資料夾> [--work /private/tmp/atro_demo] [--only edit,export,modes] [--lang zh,en]
全部用合成素材（tests/fixtures/demo_podcast：合成聲音＋這裡畫的剪影人像）、暫存 EDITDESK_HOME，不碰使用者的 Atro 資料夾。
需要：node、ffmpeg、swiftc、mlx-whisper（逐字稿）。一次只開一個 Electron，靜音（EDITDESK_HOME 會啟用測試靜音）。"""
import argparse, json, os, shutil, subprocess, sys, time
ap = argparse.ArgumentParser(); ap.add_argument('--repo', required=True); ap.add_argument('--out', required=True)
ap.add_argument('--work', default='/private/tmp/atro_demo'); ap.add_argument('--only', default='edit,export,modes'); ap.add_argument('--lang', default='zh,en')
A = ap.parse_args(); REPO = os.path.abspath(A.repo); OUT = os.path.abspath(A.out); WORK = A.work; HERE = os.path.dirname(os.path.abspath(__file__))
os.makedirs(OUT, exist_ok=True); os.makedirs(WORK, exist_ok=True)
FF = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
NAMES = {'zh': ('示範訪談', ['主持人', '來賓 A', '來賓 B']), 'en': ('Demo Interview', ['Host', 'Guest A', 'Guest B'])}
EN_TEXT = ["Today we are talking about the recent news", "Honestly, everyone cares about this", "I think the point is not who is right", "It is how we look at the problem",
           "This is what you just mentioned", "Let me add a little background", "We had a similar situation before", "People reacted very differently back then",
           "The mood in the room matters too", "The audience matters most of all", "We cannot rely on feelings alone", "So it comes down to the data"]
def sh(cmd, **k): return subprocess.run(cmd, check=True, **k)
def silhouettes():
    """四支機位影片：漸層背景＋剪影人像（ffmpeg geq，約 5 分鐘；已有就略過）。"""
    d = os.path.join(WORK, '_cams'); os.makedirs(d, exist_ok=True)
    def one(name, dur, body, bg):
        f = os.path.join(d, name + '.mp4')
        if os.path.exists(f): return None
        e = lambda c, sk, bd, b: "if(lt(hypot(X-320,Y-135),52),%d,if(lt(pow((X-320)/120,2)+pow((Y-345)/135,2),1),%d,%d+Y/18))" % (sk, bd, b)
        g = "color=c=black:s=640x360:r=30:d=%s,format=rgb24,geq=r='%s':g='%s':b='%s'" % (dur, e(0, 228, body[0], bg[0]), e(0, 186, body[1], bg[1]), e(0, 160, body[2], bg[2]))
        return subprocess.Popen([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', g, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-g', '30', '-preset', 'veryfast', f])
    ps = [one('cam_a', 240.0, (190, 90, 80), (40, 55, 75)), one('cam_b', 240.5, (60, 110, 170), (70, 50, 45)), one('cam_c', 239.7, (70, 130, 100), (40, 60, 55))]
    wf = os.path.join(d, 'cam_wide.mp4')
    if not os.path.exists(wf):
        def w(pa, pb, pc, pd, base):
            return "if(lt(hypot(X-210,Y-150),45),228,if(lt(hypot(X-430,Y-150),45),228,if(lt(pow((X-210)/95,2)+pow((Y-330)/120,2),1),%d,if(lt(pow((X-430)/95,2)+pow((Y-330)/120,2),1),%d,%d+Y/20))))" % (pa, pb, base)
        g = "color=c=black:s=640x360:r=30:d=240,format=rgb24,geq=r='%s':g='%s':b='%s'" % (w(190, 60, 0, 0, 45), w(90, 110, 0, 0, 55), w(80, 170, 0, 0, 65))
        ps.append(subprocess.Popen([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', g, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-g', '30', '-preset', 'veryfast', wf]))
    for p in ps:
        if p: p.wait()
    return d
def build_demo(lang):
    name, spk = NAMES[lang]; P = os.path.join(WORK, name)
    if os.path.exists(os.path.join(P, 'talk', 'transcript_mix.json')): return P
    shutil.rmtree(P, True); os.makedirs(P)
    src = os.path.join(REPO, 'tests', 'fixtures', 'demo_podcast')
    if not os.path.exists(os.path.join(src, 'media', 'truth.json')): sh([sys.executable, '-I', os.path.join(REPO, 'tests', 'make_podcast_fixture.py'), '240'])
    shutil.copytree(os.path.join(src, 'media'), os.path.join(P, 'media'))
    cams = silhouettes()
    for n in ('cam_a', 'cam_b', 'cam_c', 'cam_wide'): shutil.copy(os.path.join(cams, n + '.mp4'), os.path.join(P, 'media', n + '.mp4'))
    p = json.load(open(os.path.join(src, 'project.json'), encoding='utf-8')); M = os.path.join(P, 'media')
    p['name'] = name; p['mode'] = '訪談長片'; p['language'] = lang; p['media']['dir'] = M
    for s, n in zip(p['podcast']['speakers'], spk): s['name'] = n; s['audio']['file'] = os.path.join(M, s['audio']['file'])
    p['podcast']['main_audio'] = {'file': os.path.join(M, 'master_mix.wav'), 'channel': 0}
    offs = [s['camera_offset_s'] for s in p['podcast']['speakers']]   # 合成純色／剪影畫面無法靠聲音對時 → 直接用夾具已知的偏移
    p['podcast']['sync_fix'] = dict({n: {'mode': 'offset', 'offset_s': o} for n, o in zip(spk, offs)}, wide={'mode': 'offset', 'offset_s': 0.0}, main_audio={'mode': 'ignore'})
    json.dump(p, open(os.path.join(P, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    run = lambda *a: subprocess.run([sys.executable, '-I', os.path.join(REPO, 'core', 'run_pipeline.py'), '--project', P] + list(a), capture_output=True, text=True)
    run('--group', 'full')
    if lang == 'en':   # 逐字稿換成示範英文句（講者與時間照原來），再重產字幕
        for fn in os.listdir(os.path.join(P, 'talk')):
            if fn.startswith('transcript_') and fn.endswith('.json'):
                T = json.load(open(os.path.join(P, 'talk', fn), encoding='utf-8'))
                for i, s in enumerate(T):
                    ws = EN_TEXT[i % len(EN_TEXT)].split(' '); n = len(ws); st = s['s']; du = max(s['e'] - s['s'], 0.1)
                    s['t'] = ' '.join(ws); s['w'] = [[round(st + du * k / n, 3), round(st + du * (k + 1) / n, 3), w] for k, w in enumerate(ws)]
                json.dump(T, open(os.path.join(P, 'talk', fn), 'w', encoding='utf-8'), ensure_ascii=False)
        run('--only', 'captions')
    return P
def wins(): return [l.split('\t') for l in subprocess.run([os.path.join(WORK, '_winlist')], capture_output=True, text=True).stdout.splitlines()]
def launch(lang, proj, extra):
    home = os.path.join(WORK, '_home_' + lang + ('_p' if proj else '_b')); shutil.rmtree(home, True); os.makedirs(os.path.join(home, 'logs'))
    json.dump({'lang': lang}, open(os.path.join(home, 'settings.json'), 'w'))
    env = dict(os.environ, EDITDESK_HOME=home, EDITDESK_ZONE=REPO, EDITDESK_THEME='dark', EDITDESK_AIFULL='allow', EDITDESK_VIDEOS=WORK, **extra)
    if proj: env.update(EDITDESK_PROJECT=proj, EDITDESK_LAYOUT='talk')
    p = subprocess.Popen([os.path.join(REPO, 'desktop', 'node_modules', '.bin', 'electron'), REPO + '/desktop'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return p, home, env
def cli(env, *a): return subprocess.run(['node', os.path.join(REPO, 'desktop', 'cli.js')] + list(a), env=env, capture_output=True, text=True)
def crop(src, dst, x, y, w, h): sh(['sips', '-c', str(h), str(w), '--cropOffset', str(y), str(x), src, '--out', dst], stdout=subprocess.DEVNULL)
def main():
    sh(['swiftc', '-o', os.path.join(WORK, '_winlist'), os.path.join(HERE, 'winlist.swift')])
    only = A.only.split(','); tmp = os.path.join(WORK, '_tmp'); os.makedirs(tmp, exist_ok=True)
    for lang in A.lang.split(','):
        if 'edit' in only or 'export' in only:
            proj = build_demo(lang); p, home, env = launch(lang, proj, {})
            try:
                time.sleep(50); cli(env, 'run', 'view.mode', '{"mode":"grid"}'); cli(env, 'run', 'tl.seek', '{"t":110}'); time.sleep(6)
                if 'edit' in only:
                    f = os.path.join(tmp, 'edit_%s.png' % lang); cli(env, 'shot', f); sh(['sips', '-Z', '1800', f, '--out', os.path.join(OUT, 'shot_edit.%s.png' % lang)], stdout=subprocess.DEVNULL)
                if 'export' in only:
                    cli(env, 'run', 'flow.export', '{}'); time.sleep(4); W = wins(); ex = [w for w in W if w[4] == '760.0' or w[4] == '760'][0]; mn = [w for w in W if w[4] == '1466.0' or int(float(w[4])) > 1000][0]
                    f = os.path.join(tmp, 'export_%s.png' % lang); sh(['screencapture', '-x', '-o', '-l', ex[0], f])
                    dx = int((float(ex[2]) - float(mn[2])) * 2); dy = int((float(ex[3]) - float(mn[3])) * 2) + 60   # 視窗標題列 28pt（×2）再多切 4px 免得留邊
                    crop(f, os.path.join(OUT, 'shot_export.%s.png' % lang), dx, dy, 1520, 800)
            finally: p.terminate(); time.sleep(3)
        if 'modes' in only:
            p, home, env = launch(lang, None, {'EDITDESK_BOOT': 'show'})
            try:
                time.sleep(14); W = wins(); mn = sorted(W, key=lambda w: -float(w[4]))[0]; f = os.path.join(tmp, 'modes_%s.png' % lang); sh(['screencapture', '-x', '-o', '-l', mn[0], f])
                crop(f, os.path.join(OUT, 'shot_modes.%s.png' % lang), 600, 700, 1700, 730)
            finally: p.terminate(); time.sleep(3)
main()
