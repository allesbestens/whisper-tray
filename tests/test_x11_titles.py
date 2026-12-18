#!/usr/bin/python3
"""Read top-level window titles on the isolated Xvfb display."""
from ctypes import CDLL, POINTER, byref, c_char_p, c_int, c_uint, c_ulong, c_void_p
import subprocess

x11 = CDLL('libX11.so.6')
window = c_ulong
for method, (args, result) in {
    'XOpenDisplay': ([c_char_p], c_void_p),
    'XDefaultRootWindow': ([c_void_p], window),
    'XQueryTree': ([c_void_p, window, POINTER(window), POINTER(window), POINTER(POINTER(window)), POINTER(c_uint)], c_int),
    'XFetchName': ([c_void_p, window, POINTER(c_char_p)], c_int),
    'XFree': ([c_void_p], c_int),
    'XCloseDisplay': ([c_void_p], c_int),
}.items():
    f = getattr(x11, method)
    f.argtypes, f.restype = args, result

display = x11.XOpenDisplay(None)
if not display:
    raise SystemExit('No X11 display')
root = x11.XDefaultRootWindow(display)
children, count = POINTER(window)(), c_uint()
if x11.XQueryTree(display, root, byref(window()), byref(window()), byref(children), byref(count)):
    for child in children[:count.value]:
        result = subprocess.run(['xprop', '-id', hex(child), '_NET_WM_NAME'], text=True, capture_output=True, check=False)
        if '=' in result.stdout:
            print(result.stdout.strip())
    if children:
        x11.XFree(children)
x11.XCloseDisplay(display)
