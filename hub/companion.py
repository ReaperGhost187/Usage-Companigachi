"""Usage Companigachi desktop companion. Run with --smoke-test for a clean, offline UI check."""
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import sys
from threading import Event, Thread
import time

if __name__ == "__main__" and "--smoke-test" in sys.argv:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QLockFile, Qt, QTimer, QRectF
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QFontDatabase, QFont
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QMenu,
    QMessageBox, QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget,
)
import companion_feeds as feeds
import companion_setup as setup
import companion_usb as usb
from companion_state import Choices, Session, app_dir

PETS = {
    "claude1": ("Claude 1", "Default Claude Code profile", 148, 115),
    "claude2": ("Claude 2", "Use a second Claude Code login", 332, 115),
    "gpt": ("GPT", "Codex with ChatGPT", 96, 278),
    "x": ("X / Grok", "Leave Grok Bot’s Usage pane open", 384, 278),
    "gemini": ("Gemini", "Antigravity CLI", 240, 346),
}
STYLE = """
QWidget {background:#10141d;color:#ecf1fc;font-size:14px;}
QFrame#row {background:#1a2130;border:1px solid #273143;border-radius:12px;}
#row QLabel, #row QCheckBox {background:transparent;}
QLabel#muted {color:#a9b7cc;font-size:13px;}
QLabel#title {font-size:27px;font-weight:700;}
QLabel#heading {font-size:13px;font-weight:700;letter-spacing:1px;color:#77def9;}
QLabel#name {font-size:15px;font-weight:600;}
QLabel#hint {color:#8adfcb;font-size:13px;}
QLabel#alert {color:#ffc073;font-size:13px;}
QPushButton,QComboBox {background:#242f42;border:1px solid #33425b;border-radius:8px;
 padding:7px 12px;font-weight:500;}
QPushButton:hover,QComboBox:hover {background:#30425e;border-color:#61ccec;}
QPushButton:pressed {background:#415675;}
QPushButton:disabled {color:#788699;background:#1c2231;}
QPushButton#primary {background:#68dbfa;color:#081922;font-weight:700;border-color:#68dbfa;}
QPushButton#primary:hover {background:#a0eaff;}
QComboBox QAbstractItemView {background:#1a2130;selection-background-color:#354a67;}
QMenu {background:#1a2130;padding:6px;border:1px solid #354a67;}
QMenu::item{padding:6px 14px;}
QMenu::item:selected{background:#32445c;}
QCheckBox {spacing:8px;font-size:13px;}
QCheckBox::indicator{width:14px;height:14px;border:2px solid #8395af;border-radius:5px;background:#111926;}
QCheckBox::indicator:checked{background:#68dbfa;border-color:#68dbfa;}
QCheckBox::indicator:hover{border-color:#68dbfa;}
QCheckBox::indicator:disabled{border-color:#43526b;}
QCheckBox:focus{color:#68dbfa;}
QToolTip {color:#ffffff;background-color:#1d2938;}
"""


def mark(size=80):
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.scale(size / 80, size / 80)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#0b121e"))
    p.drawEllipse(1, 1, 78, 78)
    for start, span, color in ((-39, 155, "#66dcf8"), (132, 87, "#ffa750")):
        p.setPen(QPen(QColor(color), 8, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(10, 10, 60, 60), start * 16, span * 16)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#f3f6ff"))
    p.drawEllipse(28, 32, 8, 15)
    p.drawEllipse(44, 32, 8, 15)
    p.end()
    return QIcon(pix)


def label(text, style="muted"):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(style)
    return w


def button(title, action, primary=False):
    widget = QPushButton(title)
    widget.setCursor(Qt.PointingHandCursor)
    if primary:
        widget.setObjectName("primary")
    widget.clicked.connect(action)
    return widget


class Window(QWidget):
    def __init__(self, offline=False):
        super().__init__()
        self.offline = offline
        self.setWindowTitle("Usage Companigachi")
        self.setWindowIcon(mark())
        self.setMinimumWidth(735)
        self.setStyleSheet(STYLE)
        self.file = app_dir() / "choices.json"
        self.model = Session(Choices() if offline else Choices.load(self.file))
        self.events = SimpleQueue()
        self.busy, self.usb_busy, self.exiting = "", False, False
        self.cancel_send = Event()
        self.tray = None
        self.toggles, self.values, self.actions = {}, {}, {}
        container = QVBoxLayout(self)
        container.setContentsMargins(23, 18, 23, 18)
        container.setSpacing(8)
        top = QHBoxLayout()
        glyph = QLabel()
        glyph.setPixmap(self.windowIcon().pixmap(46, 46))
        top.addWidget(glyph)
        top.addWidget(label("Usage Companigachi", "title"))
        top.addStretch()
        self.pause = button("Pause", self.toggle_pause)
        self.refresh = button("Check now", self.check, True)
        top.addWidget(self.pause)
        top.addWidget(self.refresh)
        container.addLayout(top)
        container.addSpacing(4)
        container.addWidget(label("ACCOUNTS", "heading"))
        container.addWidget(label("Select the accounts to check. Use Set up only if you need to sign in."))
        assets = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
        image = QPixmap(str(assets / "docs/overview.png"))
        for key, (title, helptext, x, y) in PETS.items():
            row = QFrame()
            row.setObjectName("row")
            box = QHBoxLayout(row)
            box.setContentsMargins(13, 6, 12, 6)
            box.setSpacing(10)
            tick = self.toggles[key] = QCheckBox()
            tick.setAccessibleName("Check " + title)
            tick.setChecked(key in self.model.choices.slots)
            box.addWidget(tick)
            icon = QLabel()
            if not image.isNull():
                pet = image.copy(x-37, y-33, 74, 68)
                pet.setMask(pet.createMaskFromColor(image.toImage().pixelColor(240, 12), Qt.MaskInColor))
                icon.setPixmap(pet.scaled(52, 48, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            box.addWidget(icon)
            caption = QVBoxLayout()
            caption.setSpacing(2)
            caption.addWidget(label(title, "name"))
            value = self.values[key] = label(helptext)
            value.setMinimumWidth(400)
            value.setWordWrap(True)
            caption.addWidget(value)
            box.addLayout(caption, 1)
            action = self.actions[key] = button("Help" if key == "x" else "Set up",
                                                 lambda checked=False, k=key: self.connect_account(k))
            action.setAccessibleName(("Help for " if key == "x" else "Set up ") + title)
            box.addWidget(action)
            if key == "x" and sys.platform == "darwin":
                tick.setEnabled(False)
                tick.setChecked(False)
            tick.toggled.connect(self.change)
            container.addWidget(row)
        container.addSpacing(6)
        line = QHBoxLayout()
        line.addWidget(label("USB DISPLAY", "heading"))
        line.addStretch()
        self.combo = QComboBox()
        self.combo.setAccessibleName("Select a USB display")
        self.combo.setMinimumWidth(208)
        self.combo.activated.connect(self.change)
        line.addWidget(self.combo)
        line.addWidget(button("Rescan", self.scan))
        self.verify = button("Test USB", self.probe)
        line.addWidget(self.verify)
        container.addLayout(line)
        self.link = label("Choose an unconfigured display or check accounts without USB.")
        self.link.setWordWrap(True)
        container.addWidget(self.link)
        self.note = label("On the display, use Settings → Accounts to hide unused pets.", "hint")
        self.note.setWordWrap(True)
        container.addWidget(self.note)
        container.addSpacing(4)
        bottom = QHBoxLayout()
        self.login = QCheckBox("Start in background at sign-in")
        self.login.setChecked(False if offline else setup.startup_enabled())
        self.login.clicked.connect(self.startup)
        bottom.addWidget(self.login)
        bottom.addStretch()
        bottom.addWidget(button("Quit", self.quit))
        self.hide_btn = button("Run in background", self.background)
        bottom.addWidget(self.hide_btn)
        container.addLayout(bottom)
        if not offline and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.windowIcon(), self)
            self.tray.setToolTip("Usage Companigachi")
            menu = QMenu(self)
            menu.addAction("Open Usage Companigachi", self.reopen)
            menu.addAction("Check now", self.check)
            self.tray_pause = menu.addAction("Pause", self.toggle_pause)
            menu.addSeparator()
            menu.addAction("Quit", self.quit)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(self.tray_click)
            self.tray.show()
        if sys.platform == "darwin" and "x" in self.model.choices.slots:
            c = self.model.choices
            self.model.change(Choices(c.serial, tuple(k for k in c.slots if k != "x"), c.paused))
        self.scan()
        self.render()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.pump)
        if not offline:
            self.timer.start(400)

    def scan(self):
        self.combo.clear()
        self.combo.addItem("Accounts only", "")
        devices = {} if self.offline else usb.ports()
        for serial, name in devices.items():
            self.combo.addItem(name + "  ·  …" + serial[-4:], serial)
        selected = self.model.choices.serial
        if selected and selected not in devices:
            self.combo.addItem("Reconnect  ·  …" + selected[-4:], selected)
        self.combo.setCurrentIndex(self.combo.findData(selected))
        if not self.offline and not devices:
            state = usb.availability()
            self.link.setText(state if state != "ok" else "No compatible display found. Use the USB-to-UART data port.")
        elif not selected:
            self.link.setText("Select a display to share readings over USB. Wi-Fi hubs stay untouched.")
        self.model.next_send = 0
        self.verify.setEnabled(bool(selected))

    def change(self, *_):
        slots = tuple(k for k, tick in self.toggles.items() if tick.isChecked())
        old = self.model.choices
        self._apply(Choices(self.combo.currentData() or "", slots, old.paused))

    def _apply(self, choices):
        old = self.model.choices
        self.cancel_send.set()
        self.model.change(choices)
        if old.serial != choices.serial:
            self.link.setText("Checking the display…" if choices.serial else "USB sharing is off.")
        if not self.offline:
            try:
                choices.save(self.file)
            except OSError:
                self.note.setText("Unable to save preferences. These choices apply until you quit.")
        self.render()

    def render(self):
        m = self.model
        m.expire()
        for key, widget in self.values.items():
            txt = m.label(key)
            if (key == self.busy or (self.busy == 'claude-pair' and key.startswith('claude'))) and key in m.choices.slots and not m.choices.paused:
                txt = "Checking…"
            if txt == "Off":
                txt = "Use the Linux hub for Grok Bot" if key == "x" and sys.platform == "darwin" else PETS[key][1]
            widget.setText(txt)
            color = "#91ead3" if key in m.records else "#f9bb7d" if key in m.notes else "#a9b7cc"
            widget.setStyleSheet("color:" + color)
            self.actions[key].setEnabled(not self.busy and not self.exiting)
        self.pause.setText("Resume" if m.choices.paused else "Pause")
        if self.tray:
            self.tray_pause.setText(self.pause.text())
            self.tray.setToolTip("Usage Companigachi · " + ("Paused" if m.choices.paused else
                                 f"{len(m.records)} of {len(m.choices.slots)} readings"))
        self.verify.setEnabled(bool(m.choices.serial) and not self.usb_busy and not self.exiting)
        self.refresh.setEnabled(bool(m.choices.slots) and not self.busy and not self.exiting and not m.choices.paused)

    def connect_account(self, key):
        if self.offline or self.busy:
            return
        if key != "x":
            message = ("This opens the provider’s own client. Sign in there, then select Check now."
                       if key not in ("claude1", "claude2") else
                       "Review the empty workspace in Claude Code. Sign in if needed, check /usage, "
                       "then type /exit and select Check now." +
                       (" Use a different login from Claude 1." if key == "claude2" else ""))
            if QMessageBox.question(self, "Open " + PETS[key][0] + " setup?", message) != QMessageBox.Yes:
                return
        self.cancel_send.set()
        self.model.generation += 1
        affected = ('claude1', 'claude2') if key.startswith('claude') else (key,)
        for slot in affected:
            self.model.records.pop(slot, None)
        launched, message = setup.launch_setup_result(key, self.file.parent / "rooms")
        self.note.setText(message)
        for slot in affected:
            if slot in self.model.choices.slots:
                self.model.due[slot] = time.monotonic() + 120
                self.model.notes[slot] = "Finish setup and select Check now." if launched else message
        self.model.next_send = 0
        self.render()

    def startup(self, enabled):
        if self.offline:
            return
        try:
            setup.set_startup(enabled)
            self.note.setText("Starts at your next sign-in." if enabled else "Removed from sign-in startup.")
        except OSError:
            self.login.setChecked(setup.startup_enabled())
            self.note.setText("Check the app location and existing login items. Startup could not be changed.")

    def check(self):
        if not self.model.choices.slots:
            self.reopen()
            self.note.setText("Select one or more accounts first.")
            return
        if self.model.choices.paused:
            self.reopen()
            self.note.setText("Resume syncing before checking your accounts.")
            return
        self.cancel_send.set()
        self.model.generation += 1
        self.model.invalidate()
        self.note.setText("Checking selected accounts quietly. Each provider can take a few seconds.")

    def toggle_pause(self):
        c = self.model.choices
        self._apply(Choices(c.serial, c.slots, not c.paused))
        if c.paused:
            self.model.due.clear()
            self.note.setText("Resumed. Checking selected accounts.")
        else:
            self.note.setText("Paused. No new checks or USB updates until you resume.")

    def job(self, key, fn, *args):
        generation = self.model.generation
        queue = self.events
        def run():
            try:
                result = fn(*args)
            except Exception:
                result = ("Display unavailable." if key.startswith(":") else
                          {slot: ("Check the client and retry.", None) for slot in ('claude1', 'claude2')}
                          if key == 'claude-pair' else ("Check the client and retry.", None))
            queue.put((key, generation, result))
        Thread(target=run, daemon=True).start()

    def probe(self):
        if not self.usb_busy and self.model.choices.serial and not self.offline:
            self.usb_busy = True
            self.job(":probe", usb.probe, self.model.choices.serial)
            self.render()

    def pump(self):
        now = time.monotonic()
        m = self.model
        before = set(m.records)
        m.expire()
        if set(m.records) != before:
            self.cancel_send.set()
            self.render()
        while True:
            try:
                key, generation, result = self.events.get_nowait()
            except Empty:
                break
            if key.startswith(":"):
                self.usb_busy = False
                if m.generation == generation:
                    if result == "ok":
                        result = ("Ready to receive usage." if key == ":probe" else
                                  "Display updated at " + time.strftime("%H:%M:%S") + "  ·  USB")
                    self.link.setText(result)
            else:
                self.busy = ""
                if key == 'claude-pair':
                    for slot, outcome in result.items():
                        m.result(slot, generation, *outcome, now)
                else:
                    m.result(key, generation, *result, now)
                if not m.next_feed(now) and not m.choices.paused:
                    self.note.setText("On the display, use Settings → Accounts to hide unused pets.")
            self.render()
        if self.exiting:
            if not self.busy and not self.usb_busy:
                QApplication.quit()
            return
        if m.choices.paused or self.offline:
            return
        key = m.next_feed(now)
        if not self.busy and key:
            self.cancel_send.set()
            if key.startswith('claude') and all(slot in m.choices.slots for slot in ('claude1','claude2')):
                self.busy = 'claude-pair'
                for slot in ('claude1', 'claude2'):
                    m.records.pop(slot, None)
                self.job('claude-pair', feeds.read_claude_pair, self.file.parent / 'rooms')
            else:
                self.busy = key
                m.records.pop(key, None)
                self.job(key, feeds.read_feed, key, self.file.parent / "rooms")
            m.next_send = 0
            self.render()
        if not self.usb_busy and m.choices.serial and m.next_send <= now:
            m.next_send = now + 30
            self.usb_busy = True
            self.cancel_send = Event()
            self.job(":send", usb.send, m.choices.serial, m.snapshot(), self.cancel_send)
            self.render()

    def reopen(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def tray_click(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) and sys.platform != "darwin":
            self.reopen()

    def background(self):
        if self.tray:
            self.hide()
        else:
            self.showMinimized()

    def closeEvent(self, event):
        if self.tray and not self.exiting:
            event.ignore()
            self.hide()
        else:
            event.ignore()
            self.quit()

    def quit(self):
        self.exiting = True
        self.cancel_send.set()
        self.setEnabled(False)
        self.note.setText("Closing after the current client finishes…")
        if not self.busy and not self.usb_busy:
            QApplication.quit()


def main():
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Usage Companigachi")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    if "--smoke-test" in sys.argv:
        if sys.platform == "win32" and not QFontDatabase.families():
            for font in ("segoeui.ttf", "seguisb.ttf", "segoeuib.ttf"):
                QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts" / font))
            app.setFont(QFont("Segoe UI"))
        window = Window(offline=True)
        window.show()
        app.processEvents()
        if "--capture" in sys.argv:
            if not window.grab().save(sys.argv[sys.argv.index("--capture")+1]):
                return 2
        return 0 if len(window.toggles) == 5 else 1
    folder = app_dir()
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    lock = QLockFile(str(folder / "instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if "--background" not in sys.argv:
            QMessageBox.information(None, "Usage Companigachi", "Already running. Open Usage Companigachi from the tray or menu bar.")
        return 0
    window = Window()
    if "--background" not in sys.argv or not window.tray:
        window.show()
    if sys.platform == "darwin":
        app.applicationStateChanged.connect(
            lambda state: window.reopen() if state == Qt.ApplicationActive and not window.isVisible() else None)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
