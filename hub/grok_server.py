"""Read Grok Bot's weekly meter in the idle server desktop using AT-SPI."""
import ctypes as C
import os
import re
import time

from ingest import exchange


class Skip(Exception):
    """A known reason to leave the existing reading unchanged."""


class ScreenInfo(C.Structure):
    _fields_ = [('window', C.c_ulong), ('state', C.c_int), ('kind', C.c_int),
                ('since', C.c_ulong), ('idle', C.c_ulong), ('event_mask', C.c_ulong)]


def idle_s():
    if os.environ.get('XDG_SESSION_TYPE') != 'x11' or not os.environ.get('DISPLAY'):
        return 0
    x = C.CDLL('libX11.so.6')
    x.XOpenDisplay.argtypes = [C.c_char_p]
    x.XOpenDisplay.restype = C.c_void_p
    x.XDefaultRootWindow.argtypes = [C.c_void_p]
    x.XDefaultRootWindow.restype = C.c_ulong
    x.XCloseDisplay.argtypes = [C.c_void_p]
    ss = C.CDLL('libXss.so.1')
    ss.XScreenSaverQueryInfo.argtypes = [C.c_void_p, C.c_ulong, C.POINTER(ScreenInfo)]
    display = x.XOpenDisplay(None)
    if not display:
        return 0
    try:
        info = ScreenInfo()
        if ss.XScreenSaverQueryInfo(display, x.XDefaultRootWindow(display), C.byref(info)):
            return info.idle // 1000
        return 0
    finally:
        x.XCloseDisplay(display)


def check_idle():
    if idle_s() <= 120:
        raise Skip('desktop active or unavailable')


def children(node):
    for index in range(min(node.get_child_count(), 100)):
        child = node.get_child_at_index(index)
        if child:
            yield child


def find_app():
    import gi
    gi.require_version('Atspi', '2.0')
    from gi.repository import Atspi
    apps = [a for a in children(Atspi.get_desktop(0))
            if (a.get_name() or '').lower() in ('grok bot', 'grok-bot', 'grokbot')]
    if len(apps) != 1:
        raise Skip('no unique Grok Bot window')
    return apps[0]


PRUNE = {'list', 'article', 'log', 'heading', 'entry', 'form', 'list item',
         'paragraph', 'text', 'link', 'image', 'label', 'static', 'toggle button'}
LEAVES = {'button', 'menu item', 'level bar'}
MODALS = {'dialog', 'alert dialog', 'menu', 'popup menu', 'menu item',
          'check menu item', 'radio menu item'}


def walk(node, depth=0):
    role = node.get_role_name()
    if depth > 23 or role in PRUNE:
        return
    yield role, node
    if role not in LEAVES:
        for child in children(node):
            yield from walk(child, depth + 1)


def unique(nodes):
    items = list(nodes)
    if len(items) > 1:
        raise Skip('ambiguous controls')
    return items[0] if items else None


def controls(tree, role, parent):
    for kind, el in tree:
        if kind == role and el.get_parent().get_role_name() == parent:
            yield el


def account_button(tree):
    if any(role in MODALS for role, _ in tree):
        raise Skip('existing menu or dialog')
    return unique(el for el in controls(tree, 'button', 'landmark')
                  if el.get_description() == 'Open account menu')


def settings_item(tree):
    return unique(el for el in controls(tree, 'menu item', 'panel')
                  if el.get_name() == 'Settings')


def usage_button(tree):
    buttons = list(controls(tree, 'button', 'landmark'))
    if unique(el for el in buttons if el.get_name() == 'General'):
        return unique(el for el in buttons if el.get_name() == 'Usage')


def close_button(tree):
    return unique(el for el in controls(tree, 'button', 'landmark')
                  if el.get_name() == 'Close dialog'
                  and el.get_parent().get_name() in ('Usage', 'General'))


def weekly(tree):
    values = []
    for bar in controls(tree, 'level bar', 'section'):
        match = re.fullmatch(r'Weekly usage:\s*(\d{1,3}(?:\.\d+)?)%\s*used', bar.get_name() or '')
        if not match or float(match[1]) > 100:
            continue
        labels = [el.get_name() or '' for el in children(bar.get_parent())
                  if el.get_role_name() == 'static']
        if 'Weekly usage' in labels and any(s.startswith('Resets ') for s in labels):
            values.append(int(float(match[1]) + 0.5))
    return unique(values)


def wait_for(app, lookup, attempts=12):
    for _ in range(attempts):
        check_idle()
        try:
            result = lookup(list(walk(app)))
            if result is not None:
                return result
        except Skip:
            raise
        except Exception:
            pass  # Electron invalidates accessibility nodes as it changes panes.
        time.sleep(.35)
    raise Skip('control unavailable')


def invoke(el, expected):
    action = unique(i for i in range(el.get_n_actions()) if el.get_action_name(i) == expected)
    if action is None:
        raise Skip('unexpected action')
    check_idle()
    if not el.do_action(action):
        raise Skip('action unavailable')
    time.sleep(.55)


def read_grok():
    check_idle()
    app = find_app()
    invoke(wait_for(app, account_button, 3), 'open')
    invoke(wait_for(app, settings_item), 'select')
    try:
        invoke(wait_for(app, usage_button), 'press')
        used = wait_for(app, weekly)
        # Let the newly selected view settle before accepting its meter.
        time.sleep(.85)
        if wait_for(app, weekly) != used:
            time.sleep(.5)
            used = wait_for(app, weekly)
        check_idle()
        # The countdown rounds up to whole days. It cannot provide an exact reset.
        return {'weekly': {'used': used, 'reset_at': None}, 'session': None,
                'observed_at': int(time.time()), 'source': 'server-grok'}
    finally:
        invoke(wait_for(app, close_button, 4), 'press')


def main():
    try:
        record = read_grok()
        exchange({'x': record})
        print('Grok weekly meter updated')
        return 0
    except Skip as reason:
        print('Grok skipped:', reason)
        return 0
    except Exception:
        print('Grok desktop or hub unavailable')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
