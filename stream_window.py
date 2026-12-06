"""Independent 16:9 broadcast preview and global visibility hotkey."""
from __future__ import annotations

import ctypes
from ctypes import wintypes as W
import os
from pathlib import Path
import shutil
import subprocess
import threading
import uuid


def edge_path():
    for base in (os.environ.get('ProgramFiles(x86)'), os.environ.get('ProgramFiles'), os.environ.get('LOCALAPPDATA')):
        if base:
            candidate = Path(base) / 'Microsoft/Edge/Application/msedge.exe'
            if candidate.is_file():
                return str(candidate)
    return shutil.which('msedge')


class _GameCrop:
    """Clip the eight NES pixels at the left of Mednafen's client area."""

    def __init__(self, user):
        self.user = user
        self.gdi = ctypes.WinDLL('gdi32', use_last_error=True)
        self.gdi.CreateRectRgn.argtypes = [ctypes.c_int] * 4
        self.gdi.CreateRectRgn.restype = W.HANDLE
        self.gdi.CombineRgn.argtypes = [W.HANDLE, W.HANDLE, W.HANDLE, ctypes.c_int]
        self.gdi.DeleteObject.argtypes = [W.HANDLE]
        user.GetWindowRgn.argtypes = [W.HWND, W.HANDLE]
        user.SetWindowRgn.argtypes = [W.HWND, W.HANDLE, W.BOOL]
        self.signature = None
        self.window = None

    def update(self, window, client, rect, origin):
        signature = (window, client.right, client.bottom, rect.right - rect.left, rect.bottom - rect.top,
                     origin.x - rect.left, origin.y - rect.top)
        if signature == self.signature:
            return
        self.clear()
        self.signature = signature
        _, width, height, outer_width, outer_height, x, y = signature
        scale = width // 256
        if (not scale or width != scale * 256 or height not in (scale * 224, scale * 240)
                or x < 0 or y < 0 or x + width > outer_width or y + height > outer_height):
            return
        region = self.gdi.CreateRectRgn(0, 0, outer_width, outer_height)
        if not region:
            return
        strip = self.gdi.CreateRectRgn(x, y, x + 8 * scale, y + height)
        try:
            # Leave windows that already have a custom shape alone.
            if strip and not self.user.GetWindowRgn(window, region):
                if (self.gdi.CombineRgn(region, region, strip, 4)  # RGN_DIFF
                        and self.user.SetWindowRgn(window, region, True)):
                    self.window = window
                    region = None  # Windows owns the region from now on.
        finally:
            if strip:
                self.gdi.DeleteObject(strip)
            if region:
                self.gdi.DeleteObject(region)

    def clear(self):
        if self.window and self.user.IsWindow(self.window):
            self.user.SetWindowRgn(self.window, None, True)
        self.window = self.signature = None


class StreamWindow:
    def __init__(self):
        self.stop = threading.Event()
        self.thread = None

    def start(self, address, export, emulator_pid=None, toggle_break=None):
        edge = edge_path() if os.name == 'nt' else None
        if not edge:
            return False
        tag = 'G4-' + uuid.uuid4().hex[:10]
        url = address + '?view=stream&dock=' + tag
        # Separate profile ensures this app has its own window, not a tab in
        # an existing browser. It also keeps stream view settings independent.
        profile = Path(export).resolve() / 'stream-browser'
        subprocess.Popen([edge, '--app=' + url, '--user-data-dir=' + str(profile),
                          '--no-first-run', '--no-default-browser-check',
                          '--window-size=1280,780'], creationflags=subprocess.CREATE_NO_WINDOW)
        self.thread = threading.Thread(target=self._follow, args=(tag, emulator_pid, toggle_break), daemon=True)
        self.thread.start()
        return True

    def _follow(self, tag, emulator_pid, toggle_break):
        user = ctypes.WinDLL('user32', use_last_error=True)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        callback_type = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
        user.EnumWindows.argtypes = [callback_type, W.LPARAM]
        user.IsWindowVisible.argtypes = [W.HWND]
        user.IsIconic.argtypes = [W.HWND]
        user.IsWindow.argtypes = [W.HWND]
        user.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
        user.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
        user.GetWindowRect.argtypes = [W.HWND, ctypes.POINTER(W.RECT)]
        user.GetClientRect.argtypes = [W.HWND, ctypes.POINTER(W.RECT)]
        user.ClientToScreen.argtypes = [W.HWND, ctypes.POINTER(W.POINT)]
        user.SetWindowPos.argtypes = [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT]
        user.ShowWindow.argtypes = [W.HWND, ctypes.c_int]
        user.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
        kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
        kernel.OpenProcess.restype = W.HANDLE
        kernel.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD)]
        kernel.CloseHandle.argtypes = [W.HANDLE]
        hwnd = None
        hidden = False
        aligned_game = None
        game_crop = _GameCrop(user)
        registered = user.RegisterHotKey(None, 1, 0x4000 | 0x0002 | 0x0004, 0x79)  # Ctrl Shift F10, no repeat
        if not registered:
            print(f'[стрим] Глобальная Ctrl+Shift+F10 недоступна (код Windows {ctypes.get_last_error()}). '
                  'Используйте H в окне панели или сворачивание.', flush=True)
        break_registered = toggle_break is not None and user.RegisterHotKey(None, 2, 0x4000 | 0x0002 | 0x0004, 0x78)
        if toggle_break is not None and not break_registered:
            print(f'[стрим] Глобальная Ctrl+Shift+F9 недоступна (код Windows {ctypes.get_last_error()}). '
                  'Используйте сочетание в окне стрима или кнопку «Перерыв».', flush=True)
        try:
            while not self.stop.wait(.25):
                if hwnd and not user.IsWindow(hwnd):
                    break
                found = []
                @callback_type
                def collect(window, _):
                    if not user.IsWindowVisible(window):
                        return True
                    title = ctypes.create_unicode_buffer(1024)
                    user.GetWindowTextW(window, title, len(title))
                    if tag in title.value:
                        found.append(('panel', window))
                        return True
                    pid = W.DWORD()
                    user.GetWindowThreadProcessId(window, ctypes.byref(pid))
                    if ((emulator_pid and pid.value != emulator_pid)
                            or 'goal 3 nst' not in title.value.casefold()):
                        return True
                    process = kernel.OpenProcess(0x1000, False, pid.value)
                    if process:
                        name, size = ctypes.create_unicode_buffer(32768), W.DWORD(32768)
                        try:
                            if kernel.QueryFullProcessImageNameW(process, 0, name, ctypes.byref(size)) and Path(name.value).name.lower() == 'mednafen.exe':
                                found.append(('game', window))
                        finally:
                            kernel.CloseHandle(process)
                    return True
                user.EnumWindows(collect, 0)
                hwnd = next((w for kind, w in found if kind == 'panel'), hwnd)
                message = W.MSG()
                while user.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                    if message.message != 0x0312 or not hwnd:
                        continue
                    if message.wParam == 1:
                        hidden = not hidden
                        user.ShowWindow(hwnd, 0 if hidden else 4)
                    elif message.wParam == 2 and toggle_break is not None:
                        try:
                            toggle_break()
                        except OSError as error:
                            print(f'[стрим] Не удалось сохранить режим перерыва: {error}', flush=True)
                games = [w for kind, w in found if kind == 'game']
                # Multiple games without --pid: avoid following an arbitrary one.
                if not hwnd or len(games) != 1:
                    game_crop.clear()
                    continue
                game = games[0]
                if not user.IsIconic(game):
                    game_rect, game_client, game_origin = W.RECT(), W.RECT(), W.POINT()
                    if (user.GetWindowRect(game, ctypes.byref(game_rect))
                            and user.GetClientRect(game, ctypes.byref(game_client))
                            and user.ClientToScreen(game, ctypes.byref(game_origin))):
                        game_crop.update(game, game_client, game_rect, game_origin)
                if aligned_game != game and not hidden and not user.IsIconic(game):
                    game_rect,game_client,panel_client = W.RECT(),W.RECT(),W.RECT()
                    game_origin,panel_origin = W.POINT(),W.POINT()
                    if (user.GetWindowRect(game,ctypes.byref(game_rect))
                            and user.GetClientRect(game,ctypes.byref(game_client))
                            and user.GetClientRect(hwnd,ctypes.byref(panel_client))
                            and user.ClientToScreen(game,ctypes.byref(game_origin))
                            and user.ClientToScreen(hwnd,ctypes.byref(panel_origin))
                            and (game_client.right,game_client.bottom) == (1024,896)
                            and (panel_client.right,panel_client.bottom) == (1920,1080)):
                        # Match the actual client area, accounting for the
                        # game's title bar and borders. Align once, never fight
                        # later user moves and never resize the game.
                        x = panel_origin.x + 48 - (game_origin.x-game_rect.left)
                        y = panel_origin.y + 148 - (game_origin.y-game_rect.top)
                        user.SetWindowPos(game,None,x,y,0,0,0x0001|0x0010)
                        aligned_game = game
                # A broadcast scene has fixed 1920x1080 proportions. The page
                # scales the whole canvas to this window; never resize it to
                # match the emulator or crop its chat/map when the game moves.
        finally:
            game_crop.clear()
            if registered:
                user.UnregisterHotKey(None, 1)
            if break_registered:
                user.UnregisterHotKey(None, 2)
            if hwnd and self.stop.is_set():
                user.PostMessageW(hwnd, 0x0010, 0, 0)

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=3)
