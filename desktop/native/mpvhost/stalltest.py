"""mpvhost 卡住自動紀錄（--stall-dump，winfix69）手動驗證。不開 Electron、靜音（--ao=null）、只寫暫存資料夾。
用法：python -X utf8 desktop/native/mpvhost/stalltest.py <mpvhost.exe> [暫存資料夾]
  A 段：本機檔正常播 → 暫停 4 秒 → 續播 → 播完（keep-open）→ 再等：不該有 {"stall"}
  B 段：本機 HTTP 只給前 10%（約 6 秒）後不送也不斷線（播放中、未暫停、time-pos 卡住）：應該剛好一次 {"stall"}＋一次 {"stall_vo"}
需要 PATH 上有 ffmpeg（產測試片）。結束碼 0＝通過。"""
import json, os, shutil, subprocess, sys, tempfile, threading, time, http.server, socketserver

exe = sys.argv[1]; wd = sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp(prefix='stalltest_'); os.makedirs(wd, exist_ok=True)
vid, big = os.path.join(wd, 'v.mp4'), os.path.join(wd, 'big.ts')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=1280x720:r=30:d=6', '-c:v', 'libx264', '-b:v', '20M', '-movflags', '+faststart', vid], check=True)
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=1280x720:r=30:d=60', '-c:v', 'libx264', '-b:v', '20M', '-f', 'mpegts', big], check=True)
DATA = open(big, 'rb').read(); CUT = len(DATA) // 10; hold = threading.Event()


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        self.send_response(200); self.send_header('Content-Type', 'video/mp2t'); self.send_header('Content-Length', str(len(DATA))); self.end_headers()
        try: self.wfile.write(DATA[:CUT]); self.wfile.flush(); hold.wait(90)
        except Exception: pass


srv = socketserver.ThreadingTCPServer(('127.0.0.1', 0), H); srv.daemon_threads = True; threading.Thread(target=srv.serve_forever, daemon=True).start()
pipe = r'\\.\pipe\mpvhost_stalltest_%d' % os.getpid()
p = subprocess.Popen([exe, str(os.getpid()), '--ao=null', '--mute=yes', '--keep-open=yes', '--stall-dump=2', '--input-ipc-server=' + pipe],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')
lines, t0 = [], time.time()


def rd():
    for l in p.stdout:
        l = l.strip()
        try: j = json.loads(l)
        except Exception: continue
        if 'f' in j and 'g' in j:   # 沒有網頁：畫好的格立刻還回去
            try: p.stdin.write('rel %d %d\n' % (j['g'], j['s'])); p.stdin.flush()
            except Exception: pass
        elif 'tex' not in j: lines.append((time.time() - t0, l))


threading.Thread(target=rd, daemon=True).start()
ipc = None
for _ in range(100):
    try: ipc = open(pipe, 'r+b', buffering=0); break
    except OSError: time.sleep(0.1)
if ipc is None: print('IPC 開不起來', p.poll(), lines); sys.exit(2)
def cmd(*c): ipc.write((json.dumps({'command': list(c)}) + '\n').encode())
cmd('loadfile', vid); time.sleep(2); cmd('set_property', 'pause', True); time.sleep(4); cmd('set_property', 'pause', False); time.sleep(8)
a_end = time.time() - t0
cmd('loadfile', 'http://127.0.0.1:%d/big.ts' % srv.server_address[1]); cmd('set_property', 'pause', False); time.sleep(22)
hold.set(); p.stdin.write('quit\n'); p.stdin.flush(); p.wait(15); srv.shutdown()
A = [l for t, l in lines if t <= a_end and '"stall' in l]
B = [l for t, l in lines if t > a_end and l.startswith('{"stall":')]; BV = [l for t, l in lines if t > a_end and l.startswith('{"stall_vo":')]
for l in A + B + BV: print(l[:1200])
ok = not A and len(B) == 1 and len(BV) == 1 and '"pause":"no"' in BV[0]
print('A 段（正常／暫停／播完）stall：%d 行（要 0）；B 段（斷供卡住）stall：%d、stall_vo：%d（各要 1）→ %s' % (len(A), len(B), len(BV), '通過' if ok else '失敗'))
if len(sys.argv) <= 2: shutil.rmtree(wd, ignore_errors=True)
sys.exit(0 if ok else 1)
