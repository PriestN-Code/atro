# -*- coding: utf-8 -*-
"""列出某個 HWND 的子視窗（由上到下的 Z 順序），可選 --top 把 class 'mpv' 的子視窗拉到最上面。用法：python zorder.py <hwnd> [--top]"""
import ctypes, sys, json
from ctypes import wintypes
u = ctypes.windll.user32
parent = int(sys.argv[1]); top = '--top' in sys.argv
def cls(h):
    b = ctypes.create_unicode_buffer(256); u.GetClassNameW(h, b, 256); return b.value
kids = []
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
def cb(h, _):
    r = wintypes.RECT(); u.GetWindowRect(h, ctypes.byref(r))
    kids.append({'hwnd': h, 'class': cls(h), 'visible': bool(u.IsWindowVisible(h)), 'rect': [r.left, r.top, r.right, r.bottom]}); return True
u.EnumChildWindows(parent, WNDENUMPROC(cb), 0)      # EnumChildWindows 依 Z 順序由上到下
res = {'children_top_to_bottom': kids}
if top:
    mp = [k for k in kids if k['class'] == 'mpv']
    if mp:
        HWND_TOP = 0; SWP_NOMOVE, SWP_NOSIZE, SWP_SHOWWINDOW = 0x2, 0x1, 0x40
        res['raised'] = bool(u.SetWindowPos(mp[0]['hwnd'], HWND_TOP, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW))
        kids2 = [];
        def cb2(h, _): kids2.append(cls(h)); return True
        u.EnumChildWindows(parent, WNDENUMPROC(cb2), 0); res['after'] = kids2
print(json.dumps(res, ensure_ascii=False))
