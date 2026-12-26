"""Select a single local file in Windows Explorer. Runs in a short-lived STA."""
import ctypes as c
import os
import sys
import time
from contextlib import ExitStack
from actions import P, check, guid, invoke, ole, shell

user = c.windll.user32
user.GetForegroundWindow.restype = user.GetWindow.restype = user.GetAncestor.restype = P
IID_NULL = c.create_string_buffer(16)


# Win64 VARIANT and DISPPARAMS for the read-only ShellWindows automation calls.
class Variant(c.Structure):
    _fields_ = [('vt', c.c_ushort), ('reserved', c.c_ushort * 3),
                ('value', P), ('extra', P)]


class Params(c.Structure):
    _fields_ = [('args', c.POINTER(Variant)), ('named', P),
                ('count', c.c_uint), ('named_count', c.c_uint)]


def read(stack, obj, name, index=None):
    member = c.c_long()
    key = c.c_wchar_p(name)
    # IDispatch::GetIDsOfNames, then Invoke with DISPATCH_METHOD | PROPERTYGET.
    invoke(obj, 5, (P, P, c.c_uint, c.c_uint, P),
           IID_NULL, c.byref(key), 1, 0, c.byref(member))
    params = Params()
    if index is not None:
        params.args = c.pointer(Variant(vt=3, value=index))
        params.count = 1
    result = Variant()
    stack.callback(c.windll.oleaut32.VariantClear, c.byref(result))
    invoke(obj, 6, (c.c_long, P, c.c_uint, c.c_ushort, P, P, P, P),
           member, IID_NULL, 0, 3, c.byref(params), c.byref(result), None, None)
    if result.vt == 8:
        return c.wstring_at(result.value) if result.value else ''
    if result.vt == 9 and result.value:
        return P(result.value)
    if result.vt in (3, 19, 20, 21):
        return result.value or 0
    raise ValueError('Unsupported shell property')


def selected_window(windows, path):
    with ExitStack() as stack:
        count = read(stack, windows, 'Count')
    for i in range(count):
        try:
            with ExitStack() as stack:
                win = read(stack, windows, 'Item', i)
                view = read(stack, win, 'Document')
                selected = read(stack, view, 'SelectedItems')
                if read(stack, selected, 'Count') != 1:
                    continue
                item = read(stack, selected, 'Item', 0)
                if os.path.normcase(read(stack, item, 'Path')) == os.path.normcase(path):
                    handle = read(stack, win, 'HWND')
                    return user.GetAncestor(P(handle), 2) or handle  # GA_ROOT
        except (OSError, ValueError):
            continue  # A tab may have closed, or may not be a filesystem view.


def above(hwnd, app):
    if user.IsIconic(P(hwnd)) or not user.IsWindowVisible(P(hwnd)):
        return False
    if user.GetForegroundWindow() == hwnd:
        return True
    for _ in range(512):
        if not app:
            break
        app = user.GetWindow(P(app), 3)  # GW_HWNDPREV
        if app == hwnd:
            return True
    return False


def last_input():
    # Only compare timestamps. Never read the actual input.
    info = (c.c_uint * 2)(8, 0)
    return info[1] if user.GetLastInputInfo(c.byref(info)) else None


def present(hwnd, app):
    foreground = user.GetForegroundWindow()
    if foreground == app and foreground != hwnd:
        title = c.create_unicode_buffer(256)
        user.GetWindowTextW(P(app), title, len(title))
        if 'DiskTrail' not in title.value:
            return False
        if user.IsIconic(P(hwnd)):
            user.ShowWindowAsync(P(hwnd), 9)  # SW_RESTORE
        user.SetForegroundWindow(P(hwnd))
        if user.GetForegroundWindow() == app and not above(hwnd, app):
            # HWND_TOP, no move/resize/activation. Never set always-on-top.
            user.SetWindowPos(P(hwnd), None, 0, 0, 0, 0, 0x13)
    elif foreground != hwnd:
        return False  # Respect an intervening switch to another app.
    time.sleep(.12)
    return above(hwnd, app)


def reveal(path):
    app = user.GetForegroundWindow()
    initial_input = last_input()
    pidl = P()
    check(shell.SHParseDisplayName(path, None, c.byref(pidl), 0, None))
    try:
        check(shell.SHOpenFolderAndSelectItems(pidl, 0, None, 0))
    finally:
        ole.CoTaskMemFree(pidl)
    windows = P()
    try:
        check(ole.CoCreateInstance(guid('9ba05972-f6a8-11cf-a442-00a0c90a8f39'), None, 4,
                                   guid('00020400-0000-0000-c000-000000000046'), c.byref(windows)))
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            hwnd = selected_window(windows, path)
            if hwnd:
                if user.GetForegroundWindow() not in (app, hwnd):
                    return 2
                if last_input() != initial_input:
                    return 0 if above(hwnd, app) else 2
                if present(hwnd, app):
                    # Explorer may briefly surface an existing window, then
                    # drop it behind the browser when navigation completes.
                    time.sleep(.65)
                    if above(hwnd, app):
                        return 0
                    if initial_input is None or last_input() != initial_input:
                        return 2
            time.sleep(.08)
    except (ValueError, OSError):
        pass
    finally:
        if windows:
            invoke(windows, 2)
    return 2  # Shell accepted the request, foreground not confirmed.


if __name__ == '__main__':
    check(ole.CoInitializeEx(None, 2))
    try:
        sys.exit(reveal(sys.argv[1]))
    finally:
        ole.CoUninitialize()
