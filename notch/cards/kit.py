"""Shared pieces every card draws the same way (Dec 18 cleanup).

    self.pill_buttons(p, x, y, [(label, key, colour), ...], m)   round buttons in a row
    self.link(p, rect, key, label, m)                             a word that acts as a button
    wrapped_h(f, w, text, max_lines)                              height of wrapped text, capped
    self.wrapped(p, rect, text, scroll=0)                         wrapped text clipped to rect

Buttons register their rect in self.buttons under key, the click table in
ui.py maps the key to what it does.
"""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QCursor, QFont, QFontMetricsF

from ..look import BLUE, SECONDARY, font, tint

BUTTON_H = 26          # Start, Copy, Done, Tomorrow
BUTTON_PAD = 22        # side padding inside a button, both sides together
BUTTON_GAP = 8
TALL = 4000            # measuring box height, taller than any capped text


def wrapped_h(f, w, text, max_lines=None):
    """Height of text wrapped to width w in font f, at most max_lines lines."""
    fm = QFontMetricsF(f)
    h = fm.boundingRect(QRectF(0, 0, w, TALL), Qt.TextWordWrap, text or "").height()
    return min(max_lines * fm.lineSpacing(), h) if max_lines else h


class Kit:
    def pill_buttons(self, p, x, y, acts, m):
        """Draw (label, key, colour) buttons left to right from x, return the x after the last."""
        p.setFont(font(12, QFont.Bold))
        fm = QFontMetricsF(p.font())
        for label, key, c in acts:
            br = QRectF(x, y, fm.horizontalAdvance(label) + BUTTON_PAD, BUTTON_H)
            self.buttons[key] = br
            p.setPen(Qt.NoPen)
            p.setBrush(tint(46 if br.contains(m) else 22))
            p.drawRoundedRect(br, BUTTON_H / 2, BUTTON_H / 2)
            p.setPen(c)
            p.drawText(br, Qt.AlignCenter, label)
            x += br.width() + BUTTON_GAP
        return x

    def link(self, p, rect, key, label, m=None):
        """A word that is a button, blue on hover (Paste back, Open all)."""
        m = QPointF(self.mapFromGlobal(QCursor.pos())) if m is None else m
        self.buttons[key] = rect
        p.setPen(BLUE if rect.contains(m) else SECONDARY)
        p.drawText(rect, Qt.AlignCenter, label)

    def wrapped(self, p, rect, text, scroll=0.0):
        """Wrapped text in the current font, clipped to rect, shifted up by scroll."""
        p.save()
        p.setClipRect(rect)
        p.drawText(QRectF(rect.x(), rect.y() - scroll, rect.width(), TALL), Qt.TextWordWrap | Qt.AlignLeft, text)
        p.restore()
