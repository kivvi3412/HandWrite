# -*- coding: utf-8 -*-
"""文档页面画布：显示导入文档的页面预览，支持在页面上拖拽框选创建多个文字框、选中、移动、缩放与删除。"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView, QGraphicsDropShadowEffect

HANDLE_SIZE = 10.0  # 屏幕像素（场景像素 = 逻辑像素 * scale）


class DocumentCanvas(QGraphicsView):
    """交互画布：页面上显示多个文字框，支持框选、移动、右下角缩放、Delete 删除。"""

    boxCreated = Signal(int, float, float, float, float)  # page, x, y, w, h（页面逻辑像素）
    boxSelected = Signal(str)
    boxModified = Signal(str, float, float, float, float)  # id, x, y, w, h
    boxDeleteRequested = Signal(str)
    boxDoubleClicked = Signal(str)
    selectionCleared = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setBackgroundBrush(QColor("#e9edf7"))

        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)

        self._page_pixmap: QPixmap | None = None
        self._hint = ""
        self._pixmap_pos = QPointF(0, 0)
        self._page = 0
        self._logical_w = 794.0
        self._logical_h = 1123.0
        self._scale = 1.0
        self._boxes: list[dict] = []
        self._selected_id: str | None = None

        self._interaction: str | None = None  # "new" / "move" / "resize"
        self._drag_start = QPointF()
        self._drag_rect: QRectF | None = None
        self._active_box: dict | None = None
        self._drag_offset = QPointF()
        self._moved = False

    # ------------------------------------------------------------------ 数据接口
    def set_page_data(self, page: int, pixmap: QPixmap, logical_w: float, logical_h: float,
                      boxes: list[dict], selected_id: str | None = None, origin: QPointF | None = None):
        """设置当前页图像与文字框。

        pixmap 为已按显示比例缩放后的页面图像；boxes 为 dict 列表：{id,name,x,y,w,h,selected,warning}，
        坐标均为页面逻辑像素（96 DPI）。
        """
        self._page = int(page)
        self._page_pixmap = pixmap
        self._logical_w = max(1.0, float(logical_w))
        self._logical_h = max(1.0, float(logical_h))
        self._boxes = [dict(b) for b in boxes]
        self._selected_id = selected_id
        self._pixmap_pos = origin or QPointF(0, 0)
        self._scale = pixmap.width() / self._logical_w if self._logical_w else 1.0
        self._update_scene_rect()
        self.viewport().update()

    def _update_scene_rect(self):
        if self._page_pixmap is None:
            self._scene.setSceneRect(0, 0, 1, 1)
            return
        margin = 26.0
        x, y = self._pixmap_pos.x(), self._pixmap_pos.y()
        self._scene.setSceneRect(
            0, 0, x + self._page_pixmap.width() + margin, y + self._page_pixmap.height() + margin
        )

    def set_selected(self, box_id: str | None):
        self._selected_id = box_id
        self.viewport().update()

    def clear_canvas(self, hint: str = ""):
        self._page_pixmap = None
        self._boxes = []
        self._selected_id = None
        self._interaction = None
        self._drag_rect = None
        self._hint = hint
        self._scene.setSceneRect(0, 0, 800, 600)
        self.viewport().update()

    def _box_rect(self, box: dict) -> QRectF:
        s = self._scale
        return QRectF(
            self._pixmap_pos.x() + float(box["x"]) * s,
            self._pixmap_pos.y() + float(box["y"]) * s,
            max(4.0, float(box["w"]) * s),
            max(4.0, float(box["h"]) * s),
        )

    def _scene_to_logical(self, pt: QPointF) -> tuple[float, float]:
        s = self._scale or 1.0
        return (pt.x() - self._pixmap_pos.x()) / s, (pt.y() - self._pixmap_pos.y()) / s

    def _logical_to_scene(self, x: float, y: float) -> tuple[float, float]:
        s = self._scale or 1.0
        return self._pixmap_pos.x() + x * s, self._pixmap_pos.y() + y * s

    def _hit_test(self, pt: QPointF) -> tuple[dict | None, bool]:
        """返回 (命中的文字框, 是否命中右下角缩放手柄)。后创建的框在上层，优先命中。"""
        for box in reversed(self._boxes):
            rect = self._box_rect(box)
            handle = QRectF(
                rect.right() - HANDLE_SIZE / 2,
                rect.bottom() - HANDLE_SIZE / 2,
                HANDLE_SIZE,
                HANDLE_SIZE,
            ).adjusted(-4, -4, 4, 4)
            if box.get("id") == self._selected_id and handle.contains(pt):
                return box, True
            if rect.contains(pt):
                return box, False
        return None, False

    # ------------------------------------------------------------------ 绘制
    def drawBackground(self, painter: QPainter, rect: QRectF):
        super().drawBackground(painter, rect)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._page_pixmap is None:
            painter.setPen(QColor("#94a3b8"))
            font = QFont("Microsoft YaHei UI", 13)
            painter.setFont(font)
            text = getattr(self, "_hint", "") or "点击右上角「导入 PDF / Word」，或把文件直接拖进窗口"
            painter.drawText(self.sceneRect(), int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), text)
            painter.restore()
            return
        # 页面阴影
        for i, (alpha, pad) in enumerate(((18, 10), (26, 6), (34, 3))):
            shadow = QRectF(
                self._pixmap_pos.x() - pad + 2,
                self._pixmap_pos.y() - pad + 5,
                self._page_pixmap.width() + pad * 2,
                self._page_pixmap.height() + pad * 2,
            )
            path = QPainterPath()
            path.addRoundedRect(shadow, 6, 6)
            painter.fillPath(path, QColor(15, 23, 42, alpha))
        painter.drawPixmap(self._pixmap_pos, self._page_pixmap)
        painter.restore()

    def drawForeground(self, painter: QPainter, rect: QRectF):
        super().drawForeground(painter, rect)
        if self._page_pixmap is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        label_font = QFont("Microsoft YaHei UI", 8)
        label_font.setBold(True)
        painter.setFont(label_font)

        for box in self._boxes:
            rect_box = self._box_rect(box)
            selected = box.get("id") == self._selected_id
            warning = bool(box.get("warning"))
            if selected:
                fill = QColor(245, 158, 11, 46)
                border = QColor("#f59e0b")
                pen_w = 2.2
            elif warning:
                fill = QColor(239, 68, 68, 26)
                border = QColor("#ef4444")
                pen_w = 1.6
            else:
                fill = QColor(99, 102, 241, 28)
                border = QColor("#6366f1")
                pen_w = 1.4

            path = QPainterPath()
            path.addRoundedRect(rect_box, 4, 4)
            painter.fillPath(path, fill)
            pen = QPen(border, pen_w)
            pen.setStyle(Qt.PenStyle.SolidLine if selected else Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect_box, 4, 4)

            # 标签胶囊：仅选中或内容超出的文字框显示，避免页面上多个文字框标签互相遮挡
            if selected:
                label = str(box.get("name") or box.get("id") or "文本框")
            elif warning:
                label = str(box.get("name") or box.get("id") or "文本框") + " · 内容超出"
            else:
                label = None
            if label is not None:
                metrics = painter.fontMetrics()
                text_w = metrics.horizontalAdvance(label) + 14
                text_h = metrics.height() + 4
                chip = QRectF(rect_box.left(), rect_box.top() - text_h - 2, min(text_w, rect_box.width() + 60), text_h)
                if chip.top() < 0:
                    chip.moveTop(rect_box.top() + 2)
                chip_path = QPainterPath()
                chip_path.addRoundedRect(chip, 5, 5)
                painter.fillPath(chip_path, border if selected else QColor(border.red(), border.green(), border.blue(), 220))
                painter.setPen(QColor("#ffffff"))
                painter.drawText(chip, int(Qt.AlignmentFlag.AlignCenter), label)

            if selected:
                handle_rect = QRectF(
                    rect_box.right() - HANDLE_SIZE / 2,
                    rect_box.bottom() - HANDLE_SIZE / 2,
                    HANDLE_SIZE,
                    HANDLE_SIZE,
                )
                painter.setPen(QPen(QColor("#ffffff"), 1.6))
                painter.setBrush(QBrush(QColor("#f59e0b")))
                painter.drawRect(handle_rect)

        # 正在拖拽框选的新框
        if self._interaction == "new" and self._drag_rect is not None:
            r = self._drag_rect.normalized()
            path = QPainterPath()
            path.addRoundedRect(r, 4, 4)
            painter.fillPath(path, QColor(16, 185, 129, 40))
            pen = QPen(QColor("#10b981"), 1.8)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRoundedRect(r, 4, 4)
            painter.setPen(QColor("#0f766e"))
            painter.drawText(
                QRectF(r.left() + 6, r.top() + 4, max(60, r.width() - 8), 20),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                f"{int(r.width() / self._scale)} × {int(r.height() / self._scale)} px",
            )
        painter.restore()

    # ------------------------------------------------------------------ 鼠标交互
    def mousePressEvent(self, event):
        if self._page_pixmap is None:
            super().mousePressEvent(event)
            return
        if event.button() == Qt.MouseButton.LeftButton:
            pt = self.mapToScene(event.position().toPoint())
            # 只在页面范围内允许创建
            box, on_handle = self._hit_test(pt)
            self._moved = False
            if box is not None:
                self._selected_id = box.get("id")
                self._active_box = box
                self.boxSelected.emit(str(box.get("id")))
                rect = self._box_rect(box)
                if on_handle:
                    self._interaction = "resize"
                    self._drag_start = pt
                else:
                    self._interaction = "move"
                    self._drag_offset = pt - rect.topLeft()
                    self._drag_start = pt
            else:
                x_l, y_l = self._scene_to_logical(pt)
                if 0 <= x_l <= self._logical_w and 0 <= y_l <= self._logical_h:
                    self._interaction = "new"
                    self._drag_start = pt
                    self._drag_rect = QRectF(pt, pt)
                    self._active_box = None
                    self._selected_id = None
                    self.selectionCleared.emit()
                else:
                    self._selected_id = None
                    self._interaction = None
                    self.selectionCleared.emit()
            self.viewport().update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._page_pixmap is None or self._interaction is None:
            # 光标反馈
            if self._page_pixmap is not None:
                pt = self.mapToScene(event.position().toPoint())
                box, on_handle = self._hit_test(pt)
                if on_handle:
                    self.viewport().setCursor(Qt.CursorShape.SizeFDiagCursor)
                elif box is not None:
                    self.viewport().setCursor(Qt.CursorShape.SizeAllCursor)
                else:
                    self.viewport().setCursor(Qt.CursorShape.CrossCursor)
            return
        pt = self.mapToScene(event.position().toPoint())
        self._moved = True
        if self._interaction == "new":
            self._drag_rect = QRectF(self._drag_start, pt)
            self.viewport().update()
        elif self._interaction == "move" and self._active_box is not None:
            x_l, y_l = self._scene_to_logical(pt - self._drag_offset)
            box = self._active_box
            s = self._scale
            w = float(box["w"])
            h = float(box["h"])
            box["x"] = max(0.0, min(float(x_l), self._logical_w - w))
            box["y"] = max(0.0, min(float(y_l), self._logical_h - h))
            self.viewport().update()
            _ = s
        elif self._interaction == "resize" and self._active_box is not None:
            x_l, y_l = self._scene_to_logical(pt)
            box = self._active_box
            box["w"] = max(8.0, min(float(x_l) - float(box["x"]), self._logical_w - float(box["x"])))
            box["h"] = max(8.0, min(float(y_l) - float(box["y"]), self._logical_h - float(box["y"])))
            self.viewport().update()
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._page_pixmap is None or self._interaction is None:
            super().mouseReleaseEvent(event)
            return
        pt = self.mapToScene(event.position().toPoint())
        mode = self._interaction
        moved = self._moved
        self._interaction = None

        if mode == "new":
            r = QRectF(self._drag_start, pt).normalized()
            x_l, y_l = self._scene_to_logical(r.topLeft())
            x2, y2 = self._scene_to_logical(r.bottomRight())
            w = x2 - x_l
            h = y2 - y_l
            self._drag_rect = None
            if w >= 12 and h >= 10 and moved:
                self.boxCreated.emit(self._page, x_l, y_l, w, h)
            self.viewport().update()
        elif mode in ("move", "resize") and self._active_box is not None:
            box = self._active_box
            if moved:
                self.boxModified.emit(
                    str(box["id"]),
                    float(box["x"]),
                    float(box["y"]),
                    float(box["w"]),
                    float(box["h"]),
                )
            self._active_box = None
            self.viewport().update()
        event.accept()

    def mouseDoubleClickEvent(self, event):
        if self._page_pixmap is not None and event.button() == Qt.MouseButton.LeftButton:
            pt = self.mapToScene(event.position().toPoint())
            box, _ = self._hit_test(pt)
            if box is not None:
                self._selected_id = box.get("id")
                self.boxDoubleClicked.emit(str(box.get("id")))
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self._selected_id:
            self.boxDeleteRequested.emit(self._selected_id)
            event.accept()
            return
        super().keyPressEvent(event)