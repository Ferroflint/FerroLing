"""Local, low-resolution desktop sampling for the floating subtitle window."""

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import qGray


def analyze(image, area, current, masks):
    """Return target in logical desktop coordinates, including negative origins."""
    if image.isNull() or area.isEmpty():
        return current.topLeft()
    sx = image.width() / area.width()
    sy = image.height() / area.height()

    def pixels(rect):
        return QRect(round((rect.x() - area.x()) * sx), round((rect.y() - area.y()) * sy),
                     max(1, round(rect.width() * sx)), max(1, round(rect.height() * sy)))

    # Exclude our own text so it cannot trigger an endless sequence of moves.
    covered = set()
    for mask in masks:
        box = pixels(mask).adjusted(-1, -1, 1, 1).intersected(image.rect())
        for y in range(box.top(), box.bottom() + 1):
            covered.update((x, y) for x in range(box.left(), box.right() + 1))

    def samples(rect):
        box = pixels(rect).intersected(image.rect())
        return [image.pixel(x, y) for y in range(box.top(), box.bottom() + 1)
                for x in range(box.left(), box.right() + 1) if (x, y) not in covered]

    def score(rect):
        colors = samples(rect)
        if not colors:
            return float("inf")
        luminance = [qGray(c) for c in colors]
        mean = sum(luminance) / len(colors)
        return sum((v - mean) ** 2 for v in luminance) / len(colors)

    best = current
    cost = score(current) if area.contains(current) else float("inf")
    dx, dy = area.width() - current.width(), area.height() - current.height()
    if min(dx, dy) >= 0 and cost > 36:
        for i in range(5):
            for j in range(8):
                pos = area.topLeft() + QPoint(dx * i // 4, dy * j // 7)
                rect = QRect(pos, current.size())
                value = score(rect) + (pos - current.topLeft()).manhattanLength() / 12
                if value + 24 < cost:
                    best, cost = rect, value

    return best.topLeft()


def sample(screen, rect, masks):
    area = screen.availableGeometry()
    offset = area.topLeft() - screen.geometry().topLeft()
    frame = screen.grabWindow(0, offset.x(), offset.y(), area.width(), area.height())
    if frame.isNull():
        return rect.topLeft()
    image = frame.scaledToWidth(160, Qt.TransformationMode.FastTransformation).toImage()
    return analyze(image, area, rect, masks)
