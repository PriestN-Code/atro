"""D4 測試用假 llama-server（只用標準庫）：GET /health、POST /v1/chat/completions。
--alias 含 'bad' 時回散文（不是 JSON），用來測『這個模型可能不相容』警告；其餘回預期格式的 JSON。
用法：python fake_llama_server.py --port 18089 --alias qwen3-vl（其他 llama-server 參數一律忽略）"""
import argparse, json, time
from http.server import BaseHTTPRequestHandler, HTTPServer

ap = argparse.ArgumentParser(); ap.add_argument('--port', type=int, default=18089); ap.add_argument('--alias', default='qwen3-vl')
A, _ = ap.parse_known_args()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self._send(200, {'status': 'ok'}) if self.path.startswith('/health') else self._send(404, {})

    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0); body = json.loads(self.rfile.read(n) or b'{}')
        has_img = any(p.get('type') == 'image_url' for m in body.get('messages', []) for p in (m.get('content') or []) if isinstance(p, dict))
        time.sleep(0.2)
        txt = '這是一張藍色背景、中間有黃色圓形的圖片。' if 'bad' in A.alias else json.dumps({'color': '藍色', 'shape': '圓形', 'note': '藍底黃圓' + ('' if has_img else '（沒收到圖）')}, ensure_ascii=False)
        self._send(200, {'choices': [{'message': {'role': 'assistant', 'content': txt}}], 'model': A.alias})


HTTPServer(('127.0.0.1', A.port), H).serve_forever()
