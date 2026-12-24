"""pick_server 孤兒行程：core/pick_server.py 的 watch_parent（EDITDESK_PARENT_PID）。
python -I -X utf8 tests/test_parent_watch.py
- 假父行程活著：pick_server 不會自己結束。
- kill -9 假父行程：數秒內 pick_server 與它開的流程腳本（runner 的子行程）都消失。
- 沒給 EDITDESK_PARENT_PID：不監看（舊 Kiri.exe／手動跑照舊）。"""
import os, subprocess, sys, time, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import pick_server as P
# 在 pick_server 行程裡：假 runner（sleep 300，當流程腳本）＋ 起服務；PID 寫進檔
SVC = r'''
import sys, os, time, threading
sys.path.insert(0, %r); import pick_server as P
P.CFG['runner'] = [sys.executable, '-c', 'import time; time.sleep(300)']
P.start_job({'project': 'x'}); time.sleep(0.5)
pp = os.environ.pop('EDITDESK_PARENT_PID', '')
if pp: P.watch_parent(int(pp), 0.3)
open(sys.argv[1], 'w').write(str(os.getpid()))
time.sleep(300)
'''
# 假父行程：自己睡著；以新行程群組（同 main.js detached）開 SVC，把 PID 檔位置交給它
PARENT = r'''
import subprocess, sys, os, time
env = dict(os.environ); 
if sys.argv[2] == '1': env['EDITDESK_PARENT_PID'] = str(os.getpid())
subprocess.Popen([sys.executable, '-c', sys.argv[3], sys.argv[1]], env=env, **({'creationflags': 0x200} if os.name == 'nt' else {'start_new_session': True}), stdout=subprocess.PIPE)   # stdout 接管線：父行程死後管線斷（同 Electron）；watch_parent 的 print 寫不出去不能擋住收尾
time.sleep(300)
'''

def alive(pid):
    if os.name == 'nt': return str(pid) in subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid, '/NH', '/FO', 'CSV'], capture_output=True).stdout.decode('ascii', 'ignore').replace('"', '').split(',')[1:2]   # Windows：os.kill(pid, 0) 會當 Ctrl+C 送，不能用
    try: os.kill(pid, 0); return True
    except ProcessLookupError: return False
    except PermissionError: return True

def kids(pid):
    if os.name == 'nt': return [int(x) for x in subprocess.run(['powershell', '-NoProfile', '-c', '(Get-CimInstance Win32_Process -Filter "ParentProcessId=%d").ProcessId' % pid], capture_output=True, text=True).stdout.split()]
    return [int(x) for x in subprocess.run(['pgrep', '-P', str(pid)], capture_output=True, text=True).stdout.split()]

class ParentWatch(unittest.TestCase):
    def start(self, watch, tmp):
        f = os.path.join(tmp, 'pid'); par = subprocess.Popen([sys.executable, '-c', PARENT, f, '1' if watch else '0', SVC % os.path.join(ROOT, 'core')])
        for _ in range(100):
            if os.path.exists(f) and open(f).read().strip(): break
            time.sleep(0.1)
        svc = int(open(f).read()); return par, svc, kids(svc)
    def test_orphan_cleanup(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            par, svc, ch = self.start(True, tmp)
            try:
                self.assertTrue(ch, '假 runner 子行程要存在'); time.sleep(1.5)
                self.assertTrue(alive(svc), '父行程活著時服務不能自己結束'); self.assertTrue(all(alive(c) for c in ch))
                os.kill(par.pid, 9); par.wait()
                for _ in range(50):
                    if not alive(svc) and not any(alive(c) for c in ch): break
                    time.sleep(0.2)
                self.assertFalse(alive(svc), 'pick_server 要結束'); self.assertFalse(any(alive(c) for c in ch), '它的流程腳本要一起結束')
            finally:
                for p in [svc] + ch:
                    try: os.kill(p, 9)
                    except Exception: pass
                try: par.kill()
                except Exception: pass
    def test_no_env_no_watch(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            par, svc, ch = self.start(False, tmp)
            try:
                os.kill(par.pid, 9); par.wait(); time.sleep(2); self.assertTrue(alive(svc), '沒給 PARENT_PID 不監看')
            finally:
                for p in [svc] + ch:
                    try: os.kill(p, 9)
                    except Exception: pass

class ParentGoneFn(unittest.TestCase):
    def test_fn(self):
        p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
        g = P._parent_gone_fn(p.pid); self.assertFalse(g()); p.kill(); p.wait(); self.assertTrue(g())

if __name__ == '__main__': unittest.main()
