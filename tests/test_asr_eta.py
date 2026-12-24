"""77eta：逐字稿預估範圍收窄（高低比 ≤2；固定開銷不乘聲音長度）。
python -I -X utf8 tests/test_asr_eta.py   （不需要語音模型；要 node）"""
import json, os, re, subprocess, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import asr  # noqa: E402

M = 'large-v3-turbo'


def js(info, audio):
    """跑 desktop/main.js 的 asrSecs／asrMinutes（流程頁、新專案視窗、任務列共用）。"""
    src = open(os.path.join(ROOT, 'desktop', 'main.js'), encoding='utf-8').read()
    fn = re.search(r'/\* asr-range：.*?/\* asr-range end \*/', src, re.S).group(0)
    code = fn + 'const a=%s;console.log(JSON.stringify([asrSecs(a,%d),asrMinutes(a)]))' % (json.dumps(info), audio)
    return json.loads(subprocess.run(['node', '-e', code], capture_output=True, text=True, encoding='utf-8', check=True).stdout)


class T(unittest.TestCase):
    def info(self, device, gpu=''):
        lo, hi, src = asr.speed_ratio(device, M, gpu, runs=[])
        return {'lo': lo, 'hi': hi, 'src': src}

    def check(self, device, gpu, per_hour):
        i = self.info(device, gpu); (lo, hi), text = js(i, 3600)
        self.assertEqual(text, per_hour); self.assertLessEqual(hi / lo, 2.0)
        for audio in (60, 596, 7200):
            a, b = js(i, audio)[0]; self.assertLessEqual(b / a, 2.0)

    def test_4060ti(self):
        self.check('cuda', 'NVIDIA GeForce RTX 4060 Ti', '2～4')
        a, b = js(self.info('cuda', 'NVIDIA GeForce RTX 4060 Ti'), 596)[0]
        self.assertTrue(a <= 41 <= b, (a, b))                              # Windows 實機：9:56 音訊實際 41 秒

    def test_5070ti(self): self.check('cuda', 'NVIDIA GeForce RTX 5070 Ti', '1～2')

    def test_unknown_gpu(self):
        self.assertEqual(asr.gpu_class('NVIDIA Something 9999'), 'unknown')
        self.check('cuda', 'NVIDIA Something 9999', '3～6')

    def test_cpu(self): self.check('cpu', '', '21～42')

    def test_overhead_not_scaled(self):
        i = self.info('cuda', 'RTX 4060 Ti')
        self.assertAlmostEqual(js(i, 0)[0][0], 12); self.assertAlmostEqual(js(i, 1000)[0][0], 12 + i['lo'] * 1000)

    def test_every_table_entry(self):
        for dev, t in asr.SPEED_TABLE.items():
            for name in t:
                for gpu in ('RTX 5090', 'RTX 3060', 'GTX 1650', 'x'):
                    lo, hi, _ = asr.speed_ratio(dev, name, gpu, runs=[])
                    self.assertLessEqual(hi / lo, 2.001, (dev, name, gpu))

    def test_history(self):
        runs = [{'device': 'cuda', 'gpu': 'g', 'model': M, 'audio_s': 3600, 'work_s': 180}]
        lo, hi, src = asr.speed_ratio('cuda', M, 'g', runs=runs)
        self.assertEqual(src, 'history'); (a, b), _ = js({'lo': lo, 'hi': hi, 'src': src}, 3600); self.assertLessEqual(b / a, 2.0)


class Guess(unittest.TestCase):
    """探測拿不到時的同步判斷（假的 Windows 檔案系統）。"""
    NV = r'C:\Windows\System32\nvcuda.dll'
    PY = r'C:\app\venv\Scripts\python.exe'

    def guess(self, files, mac=False, win=True):
        src = open(os.path.join(ROOT, 'desktop', 'main.js'), encoding='utf-8').read()
        fn = re.search(r'/\* asr-guess：.*?/\* asr-guess end \*/', src, re.S).group(0)
        code = fn + ("const F=new Set(%s);const d=asrGuess({mac:%s,win:%s,path:require('path').win32,env:{},exists:f=>F.has(f),python:%s,dirs:['']});"
                     "console.log(JSON.stringify([d,asrFallback(d,'large-v3-turbo')]))") % (json.dumps(files), json.dumps(mac), json.dumps(win), json.dumps(self.PY))
        return json.loads(subprocess.run(['node', '-e', code], capture_output=True, text=True, encoding='utf-8', check=True).stdout)

    def test_no_nvidia_is_cpu(self): self.assertEqual(self.guess([self.PY]), ['cpu', [0.35, 0.7]])

    def test_nvidia_with_cublas_is_gpu(self):
        self.assertEqual(self.guess([self.NV, self.PY, r'C:\app\venv\Lib\site-packages\nvidia\cublas\bin\cublas64_12.dll']), ['cuda', [0.05, 0.1]])

    def test_nvidia_without_cublas_is_cpu(self): self.assertEqual(self.guess([self.NV, self.PY])[0], 'cpu')

    def test_not_installed_is_unknown(self): self.assertEqual(self.guess([self.NV]), ['', None])

    def test_mac_and_other(self):
        self.assertEqual(self.guess([], mac=True, win=False)[0], 'mlx'); self.assertEqual(self.guess([], win=False), ['', None])


if __name__ == '__main__': unittest.main()
