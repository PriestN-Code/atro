"""B5（fix1124）：core/pick_server.py 的 _pid_alive／_pid_in_tasklist。
python -I -X utf8 tests/test_pid_alive.py
- _pid_in_tasklist 吃 bytes：中文系統（cp950）的 tasklist 輸出含非 UTF-8 位元組也不能丟例外、PID 欄要比對準確（"123" 不可誤中 "1234"）。
- _pid_alive 在這台機器上：自己的行程＝True、不存在的 PID＝False（Windows 走 tasklist、其他走 os.kill）。"""
import os, subprocess, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import pick_server as P


class PidAlive(unittest.TestCase):
    def test_tasklist_bytes_cp950(self):
        out = '"python.exe","1234","Console","1","12,345 K"\r\n映像名稱: 沒有符合的工作'.encode('cp950')
        with self.assertRaises(UnicodeDecodeError): out.decode('utf-8')   # 前提：這種輸出真的不能用 UTF-8 解
        self.assertTrue(P._pid_in_tasklist(out, 1234))
        self.assertFalse(P._pid_in_tasklist(out, 123))        # 不能因為 "1234" 含 "123" 就誤判
        self.assertFalse(P._pid_in_tasklist(out, 12345))       # 記憶體欄 "12,345 K" 也不算 PID
    def test_tasklist_empty(self):
        self.assertFalse(P._pid_in_tasklist(b'', 1234)); self.assertFalse(P._pid_in_tasklist(None, 1234))
        self.assertFalse(P._pid_in_tasklist('資訊: 沒有執行中的工作符合指定的準則。'.encode('cp950'), 1234))
    def test_alive_self_and_dead(self):
        self.assertTrue(P._pid_alive(os.getpid()))
        p = subprocess.Popen([sys.executable, '-c', 'pass']); p.wait()
        self.assertFalse(P._pid_alive(p.pid))


if __name__ == '__main__': unittest.main()
