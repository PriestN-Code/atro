"""公開樹判斷（測試共用）：公開匯出（匯出清單 manifest 不帶）拿掉了保密／擱置模組、內部知識檔、私有 git 歷史，
引用它們的測試在公開樹自動略過；私有樹（有 manifest）一律照跑、缺檔照樣紅，檢查不降低。"""
import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC = not os.path.exists(os.path.join(ROOT, 'tools', 'public_export', 'manifest.json'))


def missing(rel):
    """公開樹且這個檔（相對 repo 根）不在 → True；私有樹永遠 False。"""
    return PUBLIC and not os.path.exists(os.path.join(ROOT, *rel.split('/')))


def skip_if_missing(rel):
    return unittest.skipIf(missing(rel), '公開樹沒有 %s（匯出時排除）' % rel)


def skip_module_if_missing(rel, name):
    """整支測試都靠那個檔：公開樹直接當「通過（略過）」結束（當腳本跑＝結束碼 0；被 unittest 匯入＝SkipTest）。name 傳 __name__。"""
    if not missing(rel): return
    msg = 'SKIP：公開樹沒有 %s（匯出時排除），整支略過' % rel
    if name == '__main__': print(msg); sys.exit(0)
    raise unittest.SkipTest(msg)
