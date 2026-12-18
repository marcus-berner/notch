"""Shelf card, files dragged on and off the notch. Split out of ui.py Dec 18, the window class inherits it."""
import ctypes
from ctypes import wintypes
import json
import logging
import math
import os
import random
import time
from pathlib import Path

from PySide6.QtCore import QFileInfo, QMimeData, QPoint, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QCursor, QDrag, QFont, QFontMetricsF, QLinearGradient,
                           QBrush, QImage, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import QApplication, QFileIconProvider, QWidget

from .. import areas as area_cfg
from .. import glass
from .. import look
from ..look import *  # noqa: F401,F403

log = logging.getLogger("notch")


class ShelfCard:
    # ---- Shelf card, files held by reference (Dec 8) ------------------------------
    def shelf_h(self):
        n = len(self.state.d.shelf or [])
        return OPEN_PAD + 30 + (n * SHELF_ROW if n else 44) + 6 + FOOT + 12

    def file_icon(self, path, size=16):
        """The Windows icon for a file or folder, kept after the first look."""
        key = (path, size)
        if key not in self.icons:
            try:
                if not hasattr(self, "_icon_maker"):
                    self._icon_maker = QFileIconProvider()
                self.icons[key] = self._icon_maker.icon(QFileInfo(path)).pixmap(size, size)
            except Exception:
                self.icons[key] = None
        return self.icons[key]

    def draw_shelf(self, p, r):
        """Shelf card. Rows of held files, drag one out to drop it anywhere,
        click to open, x takes it off the shelf. Missing files are grey."""
        self.buttons, self.slider = {}, None
        items = self.state.d.shelf or []
        x, y, W, P = r.x(), r.y(), SHELF_W, OPEN_PAD
        m = QPointF(self.mapFromGlobal(QCursor.pos()))
        p.setPen(WHITE)
        p.setFont(font(14, QFont.Bold))
        p.drawText(QRectF(x + P, y + P - 4, 120, 22), Qt.AlignVCenter, "Shelf")
        note = self.toast[0] if self.toast_on() and self.toast[1] in ("ok", "warn") else ""
        if items:
            nw = QFontMetricsF(p.font()).horizontalAdvance("Shelf")
            self.badge(p, x + P + nw + 8, y + P + 7, str(len(items)), left=True)
        if items or note:                     # the last add or a full shelf shows here (Dec 8)
            p.setPen((GREEN if self.toast[1] == "ok" else YELLOW) if note else SECONDARY)
            p.setFont(font(11))
            self.text_right(p, QRectF(x + W - P - 170, y + P - 4, 170, 22), note or "Drag out to use")
        top = y + P + 30
        area = QRectF(x + P - 6, top - 2, W - P * 2 + 12, (len(items) * SHELF_ROW if items else 44) + 4)
        if self.drop_in:
            pen = QPen(BLUE, 1.6, Qt.DashLine)
            p.setPen(pen)
            p.setBrush(dim(BLUE, 30))
            p.drawRoundedRect(area, 9, 9)
        if not items:
            p.setPen(WHITE if self.drop_in else MUTED)
            p.setFont(font(12))
            p.drawText(area, Qt.AlignCenter, "Drop to hold it here" if self.drop_in
                       else "Drag files onto the notch to hold them")
            return
        for i, it in enumerate(items):
            ry = top + i * SHELF_ROW
            if ry + SHELF_ROW > r.bottom() - FOOT:          # still growing
                break
            rect = QRectF(x + P - 6, ry, W - P * 2 + 12, SHELF_ROW)
            xr = QRectF(rect.right() - 24, ry + 2, 18, 18)
            self.buttons[f"shelfx:{i}"] = xr.adjusted(-2, -2, 2, 2)    # before the row, it sits inside it
            self.buttons[f"shelf:{i}"] = rect
            hov = rect.contains(m) and not self.drop_in
            missing = it.get("missing")
            if hov:
                p.setPen(Qt.NoPen)
                p.setBrush(tint(22))
                p.drawRoundedRect(rect, 7, 7)
            pm = self.file_icon(it["path"])
            ir = QRectF(x + P, ry + 3, 16, 16)
            p.save()
            if missing:
                p.setOpacity(p.opacity() * 0.35)
            if pm is not None and not pm.isNull():
                p.drawPixmap(ir, pm, QRectF(pm.rect()))
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(GREY)
                p.drawRoundedRect(ir.adjusted(3, 1, -3, -1), 2, 2)
            p.restore()
            tail = 0
            if missing:
                p.setFont(font(11))
                p.setPen(GREY)
                tail = QFontMetricsF(p.font()).horizontalAdvance("missing") + 8
                p.drawText(QRectF(xr.x() - tail, ry, tail, SHELF_ROW), Qt.AlignVCenter, "missing")
            p.setPen(GREY if missing else (WHITE if hov else MUTED))
            p.setFont(font(12))
            self.text(p, QRectF(x + P + 24, ry, xr.x() - (x + P + 24) - tail - 4, SHELF_ROW), it.get("name", ""))
            if hov:
                xh = xr.adjusted(-2, -2, 2, 2).contains(m)
                p.setPen(Qt.NoPen)
                p.setBrush(RED if xh else FILL)
                p.drawEllipse(xr.adjusted(2, 2, -2, -2))
                c0 = xr.center()
                p.setPen(QPen(PURE_W if xh else MUTED, 1.5, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(c0.x() - 3, c0.y() - 3), QPointF(c0.x() + 3, c0.y() + 3))
                p.drawLine(QPointF(c0.x() + 3, c0.y() - 3), QPointF(c0.x() - 3, c0.y() + 3))

    def drag_out(self, i):
        """A real file drag (the path as a file link), so Explorer, mail and
        Teams take it like a file from Explorer. Copy or link only, never move,
        so the file always stays where it is."""
        items = self.state.d.shelf or []
        if i >= len(items):
            return
        it = items[i]
        if it.get("missing") or not os.path.exists(it["path"]):
            self.show_toast("File not found", "warn")
            return
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(it["path"])])
        drag = QDrag(self)
        drag.setMimeData(md)
        pm = self.file_icon(it["path"], 32)
        if pm is not None and not pm.isNull():
            drag.setPixmap(pm)
        log.info("shelf drag out")
        drag.exec(Qt.CopyAction | Qt.LinkAction, Qt.CopyAction)

    @staticmethod
    def drop_paths(md):
        if not md or not md.hasUrls():
            return []
        return [u.toLocalFile() for u in md.urls() if u.isLocalFile() and u.toLocalFile()]

    @staticmethod
    def drop_action(e):
        """Link, else copy. Never move, so Explorer never takes the file away."""
        acts = e.possibleActions()
        if acts & Qt.LinkAction:
            return Qt.LinkAction
        if acts & Qt.CopyAction:
            return Qt.CopyAction
        return None

    def dragEnterEvent(self, e):
        act = self.drop_action(e)
        if e.source() is self or act is None or not self.drop_paths(e.mimeData()) or (self.cap and self.cap.active):
            e.ignore()
            return
        e.setDropAction(act)
        e.accept()
        self.drop_in = True
        self.last_near = time.monotonic()
        self.hover = "pill"
        if self.face != "shelf":
            self.flip("shelf")
        else:
            self.relayout()

    def dragMoveEvent(self, e):
        act = self.drop_action(e)
        if not self.drop_in or act is None:
            e.ignore()
            return
        e.setDropAction(act)
        e.accept()

    def dragLeaveEvent(self, e):
        self.drop_in = False
        self.relayout()

    def dropEvent(self, e):
        act = self.drop_action(e)
        paths = self.drop_paths(e.mimeData())
        self.drop_in = False
        if act is None or not paths:
            e.ignore()
            self.relayout()
            return
        e.setDropAction(act)
        e.accept()
        self.shelf.emit("add", paths)
        self.relayout()
    # ---- clicks, see CLICKS in ui.py ------------------------------------
    def click_shelfx(self, i):
        """x takes it off the shelf, the file stays (Dec 8)."""
        items = self.state.d.shelf or []
        if i < len(items):
            self.shelf.emit("remove", items[i]["path"])
