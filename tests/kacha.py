"""小安測試夾具的路徑（唯一來源）：環境變數 KACHA_FIXTURE 優先，否則讀 tests/fixtures/kacha_fixture.txt（JS／shell 也讀這個檔）。
夾具自帶素材（media/，8 分鐘片段），不依賴 ~/Downloads；見 內部開發筆記「刪素材前先查引用」。"""
import os

_TXT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'kacha_fixture.txt')


def fixture():
    p = os.environ.get('KACHA_FIXTURE')
    if not p:
        with open(_TXT, encoding='utf-8') as f: p = f.read().strip()
    return os.path.expanduser(p)


FIX = fixture()


def proxy(source):
    """夾具裡某台機位的代理檔（照 proxy/proxies.json 的 cams[].source 找；檔名帶雜湊＋規格版本，不能寫死）。找不到回 ''。"""
    import json
    try:
        with open(os.path.join(FIX, 'proxy', 'proxies.json'), encoding='utf-8') as f: cams = json.load(f).get('cams') or []
    except Exception: return ''
    for c in cams:
        if os.path.splitext(c.get('source') or '')[0] == os.path.splitext(source)[0]: return os.path.join(FIX, c['proxy'])
    return ''
