"""Dark glassmorphism window in the DAP Neo's palette (near-black, blue accent)."""
import sys

from PySide6.QtCore import (QEasingCurve, QObject, QPointF, QPropertyAnimation, QRectF, Qt,
                            QThread, QVariantAnimation, Property, Signal)
from PySide6.QtGui import (QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QGraphicsDropShadowEffect,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QAbstractButton, QPlainTextEdit, QProgressBar, QPushButton,
                               QSizePolicy, QStackedWidget, QCheckBox, QGridLayout, QScrollArea,
                               QListWidget, QListWidgetItem, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from pathlib import Path

from . import __version__, core, editor, playlists
from .cli import human

BG = QColor(16, 17, 20)
TEXT = QColor(242, 242, 245)
MUTED = QColor(142, 142, 150)
ACCENT = QColor(34, 96, 208)
ACCENT_TOP = QColor(82, 145, 240)
GOOD = QColor(39, 149, 72)
WARN = QColor(214, 158, 46)
BAD = QColor(194, 37, 33)

STYLE = """
* { font-family: 'Inter','SF Pro Display','Segoe UI','Helvetica Neue','DejaVu Sans',sans-serif;
    color: #f2f2f5; font-size: 13px; }
QWidget#root { background: transparent; }
QFrame#glass { background: rgba(255,255,255,0.055); border: 1px solid rgba(255,255,255,0.10);
    border-radius: 18px; }
QFrame#chip { background: rgba(255,255,255,0.07); border: 1px solid rgba(255,255,255,0.09);
    border-radius: 12px; }
QLabel { background: transparent; }
QLabel#h1 { font-size: 24px; font-weight: 600; }
QLabel#h2 { font-size: 15px; font-weight: 600; }
QLabel#muted { color: #8e8e96; }
QLabel#brand { font-size: 15px; font-weight: 700; letter-spacing: 0.5px; }
QLineEdit, QComboBox { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.12);
    border-radius: 12px; padding: 9px 12px; selection-background-color: #2260d0; }
QLineEdit:focus, QComboBox:focus { border: 1px solid #5291f0; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView { background: #1b1d23; border: 1px solid rgba(255,255,255,0.12);
    selection-background-color: #2260d0; outline: none; }
QPushButton#primary { border: none; border-radius: 14px; padding: 13px 26px; font-size: 14px;
    font-weight: 600; background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #5291f0,stop:1 #2260d0); }
QPushButton#primary:hover { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #68a0f5,stop:1 #2a6ae0); }
QPushButton#primary:disabled { background: rgba(255,255,255,0.10); color: #62626a; }
QPushButton#ghost { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.12);
    border-radius: 12px; padding: 10px 18px; }
QPushButton#ghost:hover { background: rgba(255,255,255,0.12); }
QPlainTextEdit { background: rgba(0,0,0,0.28); border: 1px solid rgba(255,255,255,0.08);
    border-radius: 14px; padding: 10px; font-family: 'JetBrains Mono','Cascadia Mono','Menlo','DejaVu Sans Mono',monospace;
    font-size: 12px; color: #c9c9d1; }
QTableWidget { background: transparent; alternate-background-color: transparent; border: none; gridline-color: transparent; outline: none; }
QTableWidget::item { padding: 8px; border-bottom: 1px solid rgba(255,255,255,0.06); }
QTableWidget::item:selected { background: rgba(34,96,208,0.35); }
QHeaderView { background: transparent; border: none; }
QTableCornerButton::section { background: transparent; border: none; }
QHeaderView::section { background: transparent; color: #8e8e96; border: none; padding: 6px 8px;
    font-weight: 600; }
QProgressBar { background: rgba(255,255,255,0.08); border: none; border-radius: 3px; max-height: 6px; }
QProgressBar::chunk { border-radius: 3px; background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
    stop:0 #2260d0,stop:1 #7cc4ff); }
QScrollBar:horizontal { background: transparent; height: 8px; }
QScrollBar::handle:horizontal { background: rgba(255,255,255,0.18); border-radius: 4px; min-width: 30px; }
QScrollBar:vertical { background: transparent; width: 8px; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 18px; height: 18px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.25); background: rgba(255,255,255,0.06); }
QCheckBox::indicator:checked { background: #2260d0; border: 1px solid #5291f0; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.18); border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


def glass(parent=None, shadow=True):
    frame = QFrame(parent)
    frame.setObjectName("glass")
    if shadow:
        effect = QGraphicsDropShadowEffect(frame)
        effect.setBlurRadius(40)
        effect.setOffset(0, 10)
        effect.setColor(QColor(0, 0, 0, 120))
        frame.setGraphicsEffect(effect)
    return frame


def label(text, name=None):
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    return widget


class Toggle(QAbstractButton):
    """Animated iOS/Material-style switch."""

    def __init__(self, checked=True):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(46, 26)
        self.setCursor(Qt.PointingHandCursor)
        self._pos = 1.0 if checked else 0.0
        self._animation = QPropertyAnimation(self, b"position", self)
        self._animation.setDuration(160)
        self._animation.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def _animate(self, on):
        self._animation.stop()
        self._animation.setEndValue(1.0 if on else 0.0)
        self._animation.start()

    def get_position(self):
        return self._pos

    def set_position(self, value):
        self._pos = value
        self.update()

    position = Property(float, get_position, set_position)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        track = QRectF(0, 1, 46, 24)
        off, on = QColor(255, 255, 255, 40), ACCENT
        mix = QColor(int(off.red() + (on.red() - off.red()) * self._pos),
                     int(off.green() + (on.green() - off.green()) * self._pos),
                     int(off.blue() + (on.blue() - off.blue()) * self._pos),
                     int(off.alpha() + (255 - off.alpha()) * self._pos))
        p.setPen(Qt.NoPen)
        p.setBrush(mix)
        p.drawRoundedRect(track, 12, 12)
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QPointF(13 + 20 * self._pos, 13), 9, 9)


class Switch(QWidget):
    """A toggle with a title and a muted description."""

    def __init__(self, title, detail, checked=True):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 6, 0, 6)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(label(title, "h2"))
        text.addWidget(label(detail, "muted"))
        row.addLayout(text, 1)
        self.toggle = Toggle(checked)
        row.addWidget(self.toggle)

    def isChecked(self):
        return self.toggle.isChecked()

    def setChecked(self, value):
        self.toggle.setChecked(value)


class NavButton(QAbstractButton):
    def __init__(self, text, icon):
        super().__init__()
        self.text_, self.icon_ = text, icon
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(46)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if self.isChecked():
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor(82, 145, 240, 90))
            g.setColorAt(1, QColor(34, 96, 208, 60))
            p.setBrush(g)
            p.setPen(QPen(QColor(120, 175, 255, 90), 1))
            p.drawRoundedRect(r, 14, 14)
        elif self.underMouse():
            p.setBrush(QColor(255, 255, 255, 14))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r, 14, 14)
        colour = TEXT if self.isChecked() else MUTED
        p.setPen(QPen(colour, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        cx, cy = 28, self.height() / 2
        if self.icon_ == "build":
            p.drawRoundedRect(QRectF(cx - 8, cy - 8, 16, 16), 4, 4)
            p.drawLine(QPointF(cx - 3, cy), QPointF(cx - 1, cy + 3))
            p.drawLine(QPointF(cx - 1, cy + 3), QPointF(cx + 4, cy - 3))
        elif self.icon_ == "wheel":
            p.drawArc(QRectF(cx - 9, cy - 3, 18, 18), 30 * 16, 120 * 16)
            p.drawEllipse(QPointF(cx, cy - 3), 2.2, 2.2)
            p.drawEllipse(QPointF(cx - 7, cy + 2), 1.4, 1.4)
            p.drawEllipse(QPointF(cx + 7, cy + 2), 1.4, 1.4)
        elif self.icon_ == "edit":
            p.drawLine(QPointF(cx - 7, cy + 7), QPointF(cx - 4, cy + 1))
            p.drawLine(QPointF(cx - 4, cy + 1), QPointF(cx + 5, cy - 8))
            p.drawLine(QPointF(cx - 7, cy + 7), QPointF(cx - 1, cy + 4))
            p.drawLine(QPointF(cx - 1, cy + 4), QPointF(cx + 8, cy - 5))
            p.drawLine(QPointF(cx + 5, cy - 8), QPointF(cx + 8, cy - 5))
        else:
            for i in range(3):
                p.drawLine(QPointF(cx - 8, cy - 6 + i * 6), QPointF(cx + 8 - (i == 2) * 6,
                                                                    cy - 6 + i * 6))
        font = QFont(self.font())
        font.setPixelSize(14)
        font.setWeight(QFont.DemiBold if self.isChecked() else QFont.Medium)
        p.setFont(font)
        p.drawText(QRectF(52, 0, self.width() - 52, self.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   self.text_)

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)


class Chip(QFrame):
    def __init__(self, title, value, tone=None):
        super().__init__()
        self.setObjectName("chip")
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 10, 14, 10)
        box.setSpacing(2)
        box.addWidget(label(title, "muted"))
        self.value = label(value, "h2")
        box.addWidget(self.value)
        self.set_tone(tone)

    def set(self, value, tone=None):
        self.value.setText(value)
        self.set_tone(tone)

    def set_tone(self, tone):
        colour = {"good": "#5fd488", "warn": "#e6b85c", "bad": "#ff7b72"}.get(tone, "#f2f2f5")
        self.value.setStyleSheet(f"color: {colour};")


class CoverBox(QFrame):
    """A square art tile that accepts dropped image files."""
    dropped = Signal(str)

    def __init__(self, title, accept_drops=False):
        super().__init__()
        self.setObjectName("chip")
        self.setFixedSize(172, 190)
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 8, 12, 8)
        box.setSpacing(6)
        box.addWidget(label(title, "muted"))
        self.art = QLabel("No art")
        self.art.setAlignment(Qt.AlignCenter)
        self.art.setFixedSize(136, 136)
        self.art.setStyleSheet("background: rgba(0,0,0,0.30); border-radius: 12px; color: #62626a;")
        box.addWidget(self.art)
        self.note = label("", "muted")
        box.addWidget(self.note)
        self.setAcceptDrops(accept_drops)

    def show_jpeg(self, data, note=""):
        pix = QPixmap()
        if data and pix.loadFromData(data):
            self.art.setPixmap(pix.scaled(136, 136, Qt.KeepAspectRatioByExpanding,
                                          Qt.SmoothTransformation).copy(0, 0, 136, 136))
        else:
            self.art.setPixmap(QPixmap())
            self.art.setText("No art")
        self.note.setText(note)

    def show_rgb(self, rgb, size, note=""):
        image = QImage(rgb, size, size, size * 3, QImage.Format_RGB888).copy()
        self.art.setPixmap(QPixmap.fromImage(image).scaled(136, 136, Qt.KeepAspectRatio,
                                                           Qt.FastTransformation))
        self.note.setText(note)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            self.dropped.emit(urls[0].toLocalFile())


class Worker(QObject):
    line = Signal(str)
    done = Signal(object, object)
    on_done = None

    def __init__(self, function):
        super().__init__()
        self.function = function

    def run(self):
        try:
            self.done.emit(self.function(self.line.emit), None)
        except Exception as error:
            self.done.emit(None, str(error))


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle(f"NeoPod Companion {__version__}")
        self.resize(1060, 700)
        self.setMinimumSize(900, 620)
        self.setStyleSheet(STYLE)
        self.model = None
        self.threads = []

        root = QHBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(18)
        root.addWidget(self.sidebar())
        body = QVBoxLayout()
        body.setSpacing(16)
        body.addWidget(self.card_bar())
        self.pages = QStackedWidget()
        self.pages.addWidget(self.build_page())
        self.pages.addWidget(self.playlist_page())
        self.pages.addWidget(self.editor_page())
        body.addWidget(self.pages, 1)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1)
        body.addWidget(self.progress)
        root.addLayout(body, 1)
        self.nav[0].setChecked(True)

    # ---- background
    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), BG)
        w, h = self.width(), self.height()
        for (x, y, r, colour) in ((0.12, 0.05, 0.55, QColor(34, 96, 208, 120)),
                                  (0.95, 0.95, 0.60, QColor(115, 54, 201, 95)),
                                  (0.80, 0.10, 0.35, QColor(0, 124, 131, 70))):
            g = QRadialGradient(w * x, h * y, max(w, h) * r)
            g.setColorAt(0, colour)
            transparent = QColor(colour)
            transparent.setAlpha(0)
            g.setColorAt(1, transparent)
            p.fillRect(self.rect(), g)

    # ---- layout pieces
    def sidebar(self):
        bar = glass()
        bar.setFixedWidth(210)
        box = QVBoxLayout(bar)
        box.setContentsMargins(14, 22, 14, 18)
        box.setSpacing(6)
        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 0, 14)
        logo = QLabel()
        logo.setFixedSize(30, 30)
        logo.setStyleSheet("border-radius: 9px; background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
                           "stop:0 #7cc4ff, stop:1 #2260d0);")
        brand.addWidget(logo)
        brand.addWidget(label("NeoPod", "brand"))
        brand.addStretch()
        box.addLayout(brand)
        self.nav = []
        for index, (text, icon) in enumerate((("Build", "build"), ("Playlists", "list"),
                                              ("Tags & covers", "edit"))):
            button = NavButton(text, icon)
            button.clicked.connect(lambda _=False, i=index: self.go(i))
            self.nav.append(button)
            box.addWidget(button)
        box.addStretch()
        box.addWidget(label(f"Companion v{__version__}", "muted"))
        return bar

    def go(self, index):
        for i, button in enumerate(self.nav):
            button.setChecked(i == index)
        self.pages.setCurrentIndex(index)

    def card_bar(self):
        frame = glass()
        row = QHBoxLayout(frame)
        row.setContentsMargins(18, 14, 14, 14)
        self.card = QLineEdit()
        self.card.setPlaceholderText("Card drive or mount point   e.g.  E:\\   or   /media/me/CARD")
        self.card.editingFinished.connect(self.refresh)
        browse = QPushButton("Choose card")
        browse.setObjectName("ghost")
        browse.setCursor(Qt.PointingHandCursor)
        browse.clicked.connect(self.browse)
        row.addWidget(self.card, 1)
        row.addWidget(browse)
        return frame

    def build_page(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(16)

        hero = glass()
        h = QVBoxLayout(hero)
        h.setContentsMargins(24, 22, 24, 22)
        h.setSpacing(14)
        h.addWidget(label("Prepare your card", "h1"))
        self.summary = label("Choose the card to begin.", "muted")
        self.summary.setWordWrap(True)
        h.addWidget(self.summary)
        chips = QHBoxLayout()
        chips.setSpacing(10)
        self.chip_fs = Chip("File system", "—")
        self.chip_free = Chip("Free space", "—")
        self.chip_lib = Chip("library.db", "—")
        self.chip_cov = Chip("covers.bin", "—")
        self.chip_scan = Chip("scan.bin", "—")
        for chip in (self.chip_fs, self.chip_free, self.chip_lib, self.chip_cov, self.chip_scan):
            chips.addWidget(chip)
        h.addLayout(chips)
        box.addWidget(hero)

        lower = QHBoxLayout()
        lower.setSpacing(16)
        options = glass()
        o = QVBoxLayout(options)
        o.setContentsMargins(22, 18, 22, 18)
        self.opt_library = Switch("Library", "Index tracks, albums and artists", True)
        self.opt_covers = Switch("Covers", "Build 128 × 128 and 64 × 64 art", True)
        self.opt_print = Switch("Fingerprint", "Lets the player skip its own scan", True)
        self.opt_cache = Switch("Fast rebuild", "Reuse results for files that haven't changed", True)
        self.opt_folder = Switch("Plain folder", "Testing only, skips the card check", False)
        for s in (self.opt_library, self.opt_covers, self.opt_print, self.opt_cache,
                  self.opt_folder):
            o.addWidget(s)
        self.firmware_version = QLineEdit()
        self.firmware_version.setPlaceholderText("Firmware version (keep card version)")
        o.addWidget(self.firmware_version)
        self.fingerprint_scope = QComboBox()
        self.fingerprint_scope.addItems(("Full card", "Audiobook folders only"))
        o.addWidget(self.fingerprint_scope)
        o.addSpacing(8)
        self.build_button = QPushButton("Build library")
        self.build_button.setObjectName("primary")
        self.build_button.setCursor(Qt.PointingHandCursor)
        self.build_button.clicked.connect(lambda: self.start_build())
        o.addWidget(self.build_button)
        small = QHBoxLayout()
        dry = QPushButton("Dry run")
        dry.setObjectName("ghost")
        dry.clicked.connect(lambda: self.start_build(dry_run=True))
        check = QPushButton("Check fingerprint")
        check.setObjectName("ghost")
        check.clicked.connect(self.start_check)
        small.addWidget(dry)
        small.addWidget(check)
        o.addLayout(small)
        options.setFixedWidth(340)
        lower.addWidget(options)

        logs = glass()
        l = QVBoxLayout(logs)
        l.setContentsMargins(18, 16, 18, 18)
        l.addWidget(label("Activity", "h2"))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        l.addWidget(self.log, 1)
        lower.addWidget(logs, 1)
        box.addLayout(lower, 1)
        return page

    def playlist_page(self):
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        self.existing = []
        self.lib_shown = []

        left = glass()
        l = QVBoxLayout(left)
        l.setContentsMargins(22, 20, 22, 18)
        head = QHBoxLayout()
        head.addWidget(label("Library", "h1"))
        head.addStretch()
        scan = QPushButton("Scan music")
        scan.setObjectName("ghost")
        scan.setCursor(Qt.PointingHandCursor)
        scan.clicked.connect(self.load_playlists)
        head.addWidget(scan)
        l.addLayout(head)
        self.lib_search = QLineEdit()
        self.lib_search.setPlaceholderText("Search title, artist, album or genre")
        self.lib_search.textChanged.connect(self.fill_library)
        l.addWidget(self.lib_search)
        self.library = QTableWidget(0, 3)
        self.library.setHorizontalHeaderLabels(["Title", "Artist", "Album"])
        self.library.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.library.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.library.horizontalHeader().setSectionResizeMode(1, QHeaderView.Interactive)
        self.library.horizontalHeader().setSectionResizeMode(2, QHeaderView.Interactive)
        self.library.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.library.verticalHeader().hide()
        self.library.setShowGrid(False)
        self.library.setEditTriggers(QTableWidget.NoEditTriggers)
        self.library.setSelectionBehavior(QTableWidget.SelectRows)
        self.library.setSelectionMode(QTableWidget.ExtendedSelection)
        self.library.cellDoubleClicked.connect(lambda *_: self.add_selected())
        l.addWidget(self.library, 1)
        buttons = QHBoxLayout()
        add = QPushButton("Add selected  →")
        add.setObjectName("primary")
        add.setCursor(Qt.PointingHandCursor)
        add.clicked.connect(self.add_selected)
        add_all = QPushButton("Add all shown")
        add_all.setObjectName("ghost")
        add_all.setCursor(Qt.PointingHandCursor)
        add_all.clicked.connect(self.add_all_shown)
        buttons.addWidget(add, 1)
        buttons.addWidget(add_all)
        l.addLayout(buttons)
        self.library_note = label("Search, then double-click or use Add. Filter by an artist, album "
                                  "or genre and press Add all shown to add a whole set.", "muted")
        self.library_note.setWordWrap(True)
        l.addWidget(self.library_note)
        row.addWidget(left, 1)

        right = glass()
        right.setFixedWidth(420)
        r = QVBoxLayout(right)
        r.setContentsMargins(20, 20, 20, 18)
        r.setSpacing(8)
        r.addWidget(label("Playlist", "h1"))
        self.open_box = QComboBox()
        self.open_box.addItem("New playlist")
        self.open_box.activated.connect(self.open_existing)
        r.addWidget(self.open_box)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Playlist name, e.g. Road trip mixtape")
        r.addWidget(self.name)
        self.mix = QListWidget()
        self.mix.setDragDropMode(QListWidget.InternalMove)
        self.mix.setSelectionMode(QListWidget.ExtendedSelection)
        self.mix.setStyleSheet("QListWidget { background: rgba(0,0,0,0.25); border: 1px solid "
                               "rgba(255,255,255,0.08); border-radius: 14px; padding: 4px; }"
                               "QListWidget::item { padding: 7px 8px; border-radius: 8px; }"
                               "QListWidget::item:selected { background: rgba(34,96,208,0.45); }")
        self.mix.model().rowsMoved.connect(self.mix_changed)
        r.addWidget(self.mix, 1)
        tools = QHBoxLayout()
        tools.setSpacing(6)
        for text, handler in (("Up", lambda: self.move_mix(-1)), ("Down", lambda: self.move_mix(1)),
                              ("Remove", self.remove_mix), ("Shuffle", self.shuffle_mix),
                              ("Clear", self.clear_mix)):
            button = QPushButton(text)
            button.setObjectName("ghost")
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet("padding: 8px 6px;")
            button.clicked.connect(handler)
            tools.addWidget(button)
        r.addLayout(tools)
        self.mix_note = label("0 tracks. Drag to reorder.", "muted")
        r.addWidget(self.mix_note)
        save = QPushButton("Save .m3u8")
        save.setObjectName("primary")
        save.setCursor(Qt.PointingHandCursor)
        save.clicked.connect(self.save_mix)
        r.addWidget(save)
        row.addWidget(right)
        self.mix_folder = "Playlists"
        return page

    def editor_page(self):
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        self.rows = []
        left = glass()
        l = QVBoxLayout(left)
        l.setContentsMargins(22, 20, 22, 18)
        head = QHBoxLayout()
        head.addWidget(label("Tags & covers", "h1"))
        head.addStretch()
        load = QPushButton("Load tracks")
        load.setObjectName("ghost")
        load.setCursor(Qt.PointingHandCursor)
        load.clicked.connect(self.load_tracks)
        head.addWidget(load)
        l.addLayout(head)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search title, artist, album, path")
        self.search.textChanged.connect(self.fill_tracks)
        l.addWidget(self.search)
        self.tracks = QTableWidget(0, 3)
        self.tracks.setHorizontalHeaderLabels(["Title", "Artist", "Album"])
        self.tracks.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.tracks.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tracks.horizontalHeader().setSectionResizeMode(1, QHeaderView.Interactive)
        self.tracks.horizontalHeader().setSectionResizeMode(2, QHeaderView.Interactive)
        self.tracks.setMinimumWidth(300)
        self.tracks.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tracks.verticalHeader().hide()
        self.tracks.setShowGrid(False)
        self.tracks.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tracks.setSelectionBehavior(QTableWidget.SelectRows)
        self.tracks.setSelectionMode(QTableWidget.ExtendedSelection)
        self.tracks.itemSelectionChanged.connect(self.selection_changed)
        l.addWidget(self.tracks, 1)
        self.edit_note = label("Select one or more tracks. Only fields you change are written.",
                               "muted")
        l.addWidget(self.edit_note)
        row.addWidget(left, 1)

        right = glass()
        right.setFixedWidth(410)
        outer = QVBoxLayout(right)
        outer.setContentsMargins(6, 14, 6, 14)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }"
                             "QScrollArea > QWidget > QWidget { background: transparent; }")
        outer.addWidget(scroll)
        inner = QWidget()
        scroll.setWidget(inner)
        r = QVBoxLayout(inner)
        r.setContentsMargins(16, 4, 16, 4)
        r.setSpacing(8)
        r.addWidget(label("Edit selection", "h2"))
        self.fields = {}
        self.dirty = set()
        for key in editor.FIELDS:
            line = QLineEdit()
            line.setPlaceholderText(editor.FIELD_LABELS[key])
            line.setToolTip(editor.FIELD_LABELS[key])
            line.textEdited.connect(lambda _t, k=key: self.dirty.add(k))
            self.fields[key] = line
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        grid.addWidget(self.fields["title"], 0, 0, 1, 3)
        grid.addWidget(self.fields["artist"], 1, 0, 1, 3)
        grid.addWidget(self.fields["albumartist"], 2, 0, 1, 3)
        grid.addWidget(self.fields["album"], 3, 0, 1, 2)
        grid.addWidget(self.fields["genre"], 3, 2)
        grid.addWidget(self.fields["date"], 4, 0)
        grid.addWidget(self.fields["discnumber"], 4, 1)
        grid.addWidget(self.fields["tracknumber"], 4, 2)
        grid.addWidget(self.fields["narrator"], 5, 0, 1, 3)
        grid.addWidget(self.fields["series"], 6, 0, 1, 3)
        grid.addWidget(self.fields["series_part"], 7, 0)
        grid.addWidget(self.fields["volume"], 7, 1)
        r.addLayout(grid)
        r.addSpacing(4)
        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        self.cover_now = CoverBox("Current")
        self.cover_new = CoverBox("New (device view)", accept_drops=True)
        self.cover_new.dropped.connect(self.cover_chosen)
        tiles.addWidget(self.cover_now)
        tiles.addWidget(self.cover_new)
        r.addLayout(tiles)
        pick = QPushButton("Choose image…   or drop one on the right tile")
        pick.setObjectName("ghost")
        pick.setCursor(Qt.PointingHandCursor)
        pick.clicked.connect(self.pick_cover)
        r.addWidget(pick)
        options = QHBoxLayout()
        self.opt_embed = QCheckBox("Embed in files")
        self.opt_folder = QCheckBox("Write cover.jpg")
        self.opt_embed.setChecked(True)
        options.addWidget(self.opt_embed)
        options.addWidget(self.opt_folder)
        r.addLayout(options)
        buttons = QHBoxLayout()
        self.apply_button = QPushButton("Apply to selection")
        self.apply_button.setObjectName("primary")
        self.apply_button.setCursor(Qt.PointingHandCursor)
        self.apply_button.clicked.connect(self.apply_edits)
        undo = QPushButton("Undo last")
        undo.setObjectName("ghost")
        undo.setCursor(Qt.PointingHandCursor)
        undo.clicked.connect(self.undo_last)
        buttons.setContentsMargins(16, 0, 16, 0)
        buttons.addWidget(self.apply_button, 1)
        buttons.addWidget(undo)
        r.addStretch()
        outer.addLayout(buttons)
        row.addWidget(right)
        self.new_cover = None
        return page

    def load_tracks(self):
        path = self.guard()
        if not path:
            return

        def done(rows):
            self.rows = rows
            self.fill_tracks()
            self.edit_note.setText(f"{len(rows)} tracks. Select one or more; only fields you "
                                   "change are written.")
        self.run_task(lambda say: editor.scan_tracks(path), done)

    def fill_tracks(self):
        needle = self.search.text().lower().strip()
        shown = [(p, t) for p, t in self.rows
                 if not needle or needle in (p + " " + " ".join(t.values())).lower()]
        self.shown = shown
        self.tracks.setRowCount(len(shown))
        for i, (relative, tags) in enumerate(shown):
            for c, value in enumerate((tags["title"], tags["artist"], tags["album"])):
                item = QTableWidgetItem(value)
                item.setToolTip(relative)
                self.tracks.setItem(i, c, item)
        self.tracks.setColumnWidth(1, 100)
        self.tracks.setColumnWidth(2, 100)

    def selected_paths(self):
        return [self.shown[i.row()][0] for i in self.tracks.selectionModel().selectedRows()]

    def selection_changed(self):
        paths = self.selected_paths()
        self.dirty.clear()
        by_path = dict(self.rows)
        for key, line in self.fields.items():
            values = {by_path[p][key] for p in paths}
            line.setText(next(iter(values)) if len(values) == 1 else "")
            line.setPlaceholderText("Multiple values · leave to keep" if len(values) > 1
                                    else editor.FIELD_LABELS[key])
        if paths:
            try:
                data = editor.current_cover(self.path(), paths[0])
            except Exception:
                data = None
            self.cover_now.show_jpeg(data, "from the first track" if data else "")

    def pick_cover(self):
        name, _ = QFileDialog.getOpenFileName(self, "Choose cover art", "",
                                              "Images (*.jpg *.jpeg *.png *.webp *.bmp)")
        if name:
            self.cover_chosen(name)

    def cover_chosen(self, name):
        try:
            data = editor.prepare_cover(open(name, "rb").read())
            rgb, size = editor.device_preview(data)
        except Exception as error:
            QMessageBox.warning(self, "NeoPod Companion", str(error))
            return
        self.new_cover = data
        self.cover_new.show_rgb(rgb, size, f"{size}×{size} · cropped")

    def apply_edits(self):
        paths = self.selected_paths()
        path = self.guard()
        if not path:
            return
        if not paths:
            QMessageBox.information(self, "NeoPod Companion", "Select at least one track.")
            return
        edits = {k: self.fields[k].text().strip() for k in self.dirty}
        if not edits and self.new_cover is None:
            QMessageBox.information(self, "NeoPod Companion",
                                    "Change a field or choose a cover first.")
            return
        ask = QMessageBox.question(
            self, "NeoPod Companion",
            f"Write changes to {len(paths)} file(s)?\nOriginals are backed up and can be undone.")
        if ask != QMessageBox.Yes:
            return
        cover, embed, folder = self.new_cover, self.opt_embed.isChecked(), self.opt_folder.isChecked()

        def done(result):
            self.log.appendPlainText(f"Edited {len(result.changed)} file(s).")
            for relative, reason in result.skipped.items():
                self.log.appendPlainText(f"  skipped {relative}: {reason}")
            msg = f"Changed {len(result.changed)} file(s)."
            if result.skipped:
                msg += f" {len(result.skipped)} skipped (see Build > Activity)."
            self.edit_note.setText(msg + " Run Build so the player sees it.")
            self.load_tracks()
        self.run_task(lambda say: editor.apply(path, {p: edits for p in paths}, cover=cover,
                                               embed=embed, folder=folder), done)

    def undo_last(self):
        try:
            restored = editor.undo()
        except editor.EditError as error:
            QMessageBox.information(self, "NeoPod Companion", str(error))
            return
        self.edit_note.setText(f"Restored {restored} file(s). Run Build to refresh the library.")
        self.load_tracks()

    # ---- helpers
    def browse(self):
        folder = QFileDialog.getExistingDirectory(self, "Select the card")
        if folder:
            self.card.setText(folder)
            self.refresh()

    def path(self):
        text = self.card.text().strip()
        if not text:
            raise core.CompanionError("choose the card first")
        return text

    def refresh(self):
        try:
            info = core.inspect_card(self.path())
        except Exception as error:
            self.summary.setText(str(error))
            return
        self.summary.setText(str(info.root) + (f"\n{info.caveat}" if info.caveat else ""))
        self.chip_fs.set(info.file_system + ("" if info.supported else "  ·  not FAT32/exFAT"),
                         "good" if info.supported else "warn")
        self.chip_free.set(human(info.free_bytes))
        for chip, name in ((self.chip_lib, "library.db"), (self.chip_cov, "covers.bin"),
                           (self.chip_scan, "scan.bin")):
            size = info.files.get(name)
            chip.set(human(size) if size else "missing", "good" if size else "warn")

    def busy(self, on):
        self.progress.setRange(0, 0 if on else 1)
        self.build_button.setEnabled(not on)

    def run_task(self, function, on_done):
        thread = QThread(self)
        worker = Worker(function)
        worker.on_done = on_done
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.line.connect(self.log.appendPlainText)
        worker.done.connect(self.task_finished)
        thread.finished.connect(lambda: self.forget(thread))
        self.threads.append((thread, worker))
        self.busy(True)
        thread.start()

    def forget(self, thread):
        self.threads = [(t, w) for t, w in self.threads if t is not thread]

    def task_finished(self, result, error):
        worker = next((w for t, w in self.threads if w is self.sender()), None)
        for thread, w in self.threads:
            if w is worker:
                thread.quit()
        self.busy(False)
        if error:
            self.log.appendPlainText(f"Error: {error}")
            QMessageBox.warning(self, "NeoPod Companion", error)
        elif worker is not None:
            worker.on_done(result)

    def closeEvent(self, event):
        for thread, _ in list(self.threads):
            thread.quit()
            thread.wait(5000)
        super().closeEvent(event)

    def guard(self):
        try:
            return self.path()
        except core.CompanionError as error:
            QMessageBox.information(self, "NeoPod Companion", str(error))
            return None

    # ---- actions
    def start_build(self, dry_run=False):
        path = self.guard()
        if not path:
            return
        self.log.clear()
        options = dict(library=self.opt_library.isChecked(), covers=self.opt_covers.isChecked(),
                       fingerprint=self.opt_print.isChecked(), dry_run=dry_run is True,
                       allow_unmounted=self.opt_folder.isChecked(),
                       use_cache=self.opt_cache.isChecked(),
                       firmware_version=self.firmware_version.text().strip() or None,
                       scope=self.fingerprint_scope.currentIndex())

        def done(report):
            if report.cache_stats:
                c = report.cache_stats
                self.log.appendPlainText(
                    f"Cache: {c['tracks_reused']} tracks reused, {c['tracks_read']} read · "
                    f"{c['covers_reused']} covers reused, {c['covers_rendered']} rendered")
            chapters = f" · {report.chapters} chapters" if report.chapters else ""
            self.log.appendPlainText(
                f"\n{report.tracks} tracks · {report.albums} albums · {report.artists} artists · "
                f"{report.covers} covers{chapters} · {report.seconds:.1f} s")
            for name, count in report.playlist_problems.items():
                self.log.appendPlainText(f"Playlist '{name}': {count} entries not found")
            if not options["dry_run"]:
                self.log.appendPlainText("Done. Eject the card safely before using it.")
            self.refresh()
        self.run_task(lambda say: core.build(path, progress=say, **options), done)

    def start_check(self):
        path = self.guard()
        if not path:
            return

        def done(result):
            self.log.appendPlainText("Match: the player will not rescan." if result[0] else
                                     "No match: the player will rescan (or no fingerprint yet).")
        self.run_task(lambda say: core.check_fingerprint(
            path, scope=self.fingerprint_scope.currentIndex(),
            firmware_version=self.firmware_version.text().strip() or None), done)

    def load_model(self, then):
        path = self.guard()
        if not path:
            return

        def done(result):
            self.model = result[0]
            then()
        self.run_task(lambda say: core.load_model(path), done)

    def load_playlists(self):
        path = self.guard()
        if not path:
            return

        def work(say):
            model, _ = core.load_model(path)
            paths = [t.path for t in model.tracks]
            return model, playlists.list_playlists(path, paths)

        def done(result):
            self.model, self.existing = result
            self.open_box.clear()
            self.open_box.addItem("New playlist")
            for item in self.existing:
                flag = f"  ·  {len(item.missing)} missing" if item.missing else ""
                self.open_box.addItem(f"{item.name}  ({len(item.tracks)}){flag}")
            self.fill_library()
        self.run_task(work, done)

    def fill_library(self):
        if self.model is None:
            return
        needle = self.lib_search.text().lower().strip()
        shown = [t for t in self.model.tracks
                 if not needle or needle in " ".join((t.title, t.artist, t.album, t.genre,
                                                      t.path)).lower()]
        self.lib_shown = shown
        self.library.setRowCount(len(shown))
        for i, t in enumerate(shown):
            for c, value in enumerate((t.title, t.artist, t.album)):
                item = QTableWidgetItem(value)
                item.setToolTip(t.path)
                self.library.setItem(i, c, item)
        self.library.setColumnWidth(1, 90)
        self.library.setColumnWidth(2, 90)
        self.library_note.setText(f"{len(shown)} of {len(self.model.tracks)} tracks shown.")

    def mix_item(self, path, track=None, missing=False):
        if missing:
            item = QListWidgetItem(f"Missing: {path}")
            item.setForeground(QBrush(WARN))
            item.setData(Qt.UserRole, None)
        else:
            track = track or next((t for t in self.model.tracks if t.path == path), None)
            text = f"{track.title}  —  {track.artist}" if track else path
            item = QListWidgetItem(text)
            item.setToolTip(path)
            item.setData(Qt.UserRole, path)
        return item

    def add_tracks(self, tracks):
        for t in tracks:
            self.mix.addItem(self.mix_item(t.path, t))
        self.mix_changed()

    def add_selected(self):
        rows = sorted({i.row() for i in self.library.selectionModel().selectedRows()})
        self.add_tracks([self.lib_shown[r] for r in rows])

    def add_all_shown(self):
        if len(self.lib_shown) > 500:
            ask = QMessageBox.question(self, "NeoPod Companion",
                                       f"Add all {len(self.lib_shown)} tracks?")
            if ask != QMessageBox.Yes:
                return
        self.add_tracks(self.lib_shown)

    def mix_changed(self, *_):
        count = self.mix.count()
        missing = sum(1 for i in range(count) if self.mix.item(i).data(Qt.UserRole) is None)
        text = f"{count} tracks. Drag to reorder."
        if missing:
            text += f" {missing} missing entries will be dropped on save."
        self.mix_note.setText(text)

    def move_mix(self, step):
        rows = sorted((i.row() for i in self.mix.selectedIndexes()), reverse=step > 0)
        for row in rows:
            target = row + step
            if 0 <= target < self.mix.count():
                self.mix.insertItem(target, self.mix.takeItem(row))
                self.mix.item(target).setSelected(True)

    def remove_mix(self):
        for row in sorted((i.row() for i in self.mix.selectedIndexes()), reverse=True):
            self.mix.takeItem(row)
        self.mix_changed()

    def shuffle_mix(self):
        import random
        items = [self.mix.takeItem(0) for _ in range(self.mix.count())]
        random.shuffle(items)
        for item in items:
            self.mix.addItem(item)
        self.mix_changed()

    def clear_mix(self):
        self.mix.clear()
        self.mix_changed()

    def open_existing(self, index):
        self.mix.clear()
        self.mix_folder = "Playlists"
        if index <= 0 or index > len(self.existing):
            self.name.clear()
            self.mix_changed()
            return
        item = self.existing[index - 1]
        self.name.setText(item.name)
        self.mix_folder = str(Path(item.relative).parent) if str(Path(item.relative).parent) != "." else ""
        for path in item.tracks:
            self.mix.addItem(self.mix_item(path))
        for raw in item.missing:
            self.mix.addItem(self.mix_item(raw, missing=True))
        self.mix_changed()

    def save_mix(self):
        path = self.guard()
        if not path:
            return
        name = self.name.text().strip()
        tracks = [self.mix.item(i).data(Qt.UserRole) for i in range(self.mix.count())]
        tracks = [t for t in tracks if t]
        if not name or not tracks:
            QMessageBox.information(self, "NeoPod Companion",
                                    "Give the playlist a name and add at least one track.")
            return
        overwrite = False
        target = Path(path) / self.mix_folder / f"{name}.m3u8"
        if target.exists():
            ask = QMessageBox.question(self, "NeoPod Companion",
                                       f"{target.name} already exists. Replace it?\n"
                                       "The old version is backed up first.")
            if ask != QMessageBox.Yes:
                return
            overwrite = True
        try:
            written = core.write_playlist(path, name, tracks, self.mix_folder, overwrite=overwrite)
        except core.CompanionError as error:
            QMessageBox.warning(self, "NeoPod Companion", str(error))
            return
        self.mix_note.setText(f"Saved {written.name} ({len(tracks)} tracks). Run Build to include it.")
        self.load_playlists()


def install_crash_log():
    """Write unhandled errors and hard crashes to ~/.neopod-companion/crash.log."""
    import faulthandler
    import os
    import traceback
    directory = Path(os.environ.get("NEOPOD_COMPANION_HOME", Path.home() / ".neopod-companion"))
    directory.mkdir(parents=True, exist_ok=True)
    log = directory / "crash.log"
    stream = open(log, "a", buffering=1)
    faulthandler.enable(file=stream, all_threads=True)

    def hook(kind, value, trace):
        text = "".join(traceback.format_exception(kind, value, trace))
        stream.write(f"\n--- {__version__} ---\n{text}")
        try:
            QMessageBox.critical(None, "NeoPod Companion",
                                 f"Something went wrong:\n{value}\n\nDetails were saved to {log}")
        except Exception:
            pass
    sys.excepthook = hook
    return log


def main():
    app = QApplication(sys.argv)
    install_crash_log()
    window = Window()
    window.show()
    return app.exec()
