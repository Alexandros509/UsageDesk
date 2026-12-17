import ctypes
from ctypes import wintypes


class WindowsKeys:
    def __init__(self):
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.user.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        self.user.RegisterHotKey.restype = wintypes.BOOL
        self.user.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user.UnregisterHotKey.restype = wintypes.BOOL

    def register(self, identifier, combo):
        return bool(self.user.RegisterHotKey(None, identifier, combo[0] | 0x4000, combo[1]))

    def unregister(self, identifier):
        self.user.UnregisterHotKey(None, identifier)
