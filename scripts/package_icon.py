"""Generate the UsageDesk dial in both styles and package multi-size Windows icons."""
import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

assets = Path(__file__).resolve().parents[1] / "src/usagedesk/assets"


def render(floating):
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
    <defs>
    <linearGradient id="mint" x2=".36" y2="1"><stop stop-color="#96ffec"/>
    <stop offset="1" stop-color="#009fad"/></linearGradient>
    <linearGradient id="ink" x2=".36" y2="1"><stop stop-color="#354867"/>
    <stop offset="1" stop-color="#0a142b"/></linearGradient>
    </defs>
    <circle cx="50" cy="50" r="49" fill="url(#mint)"/>
    <circle cx="50" cy="50" r="{49 if floating else 44}" fill="url(#ink)"/>
    <g fill="none" stroke-width="10" stroke-linecap="round">
    <path d="M19 62A33 33 0 1 1 81 62" stroke="#526886"/>
    <path d="M19 62A33 33 0 0 1 60 19" stroke="url(#mint)"/>
    <path d="M73 27L77 32" stroke="#ffad54" stroke-width="9"/></g>
    <path d="M42 49L80 27 55 60Z" fill="#f7fcff"/>
    <circle cx="49" cy="54" r="9" fill="#f7fcff"/>
    <circle cx="49" cy="54" r="4" fill="#102039"/>
    <rect x="34" y="72" width="32" height="7" rx="3.5" fill="#65ead7"/></svg>"""
    image = QImage(1024, 1024, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return image


def main():
    icon = render(False)
    for image, name in [(icon, "usagedesk-icon"), (render(True), "orbit")]:
        if not image.scaledToWidth(512, Qt.SmoothTransformation).save(str(assets / (name + ".png"))):
            raise OSError(name)
    sizes = (16, 24, 32, 48, 64, 128, 256)
    directory = struct.pack("<HHH", 0, 1, len(sizes))
    frames = bytearray()
    for size in sizes:
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        if not icon.scaledToWidth(size, Qt.SmoothTransformation).save(buffer, "PNG"):
            raise OSError(size)
        directory += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32,
                                 buffer.size(), 6 + 16 * len(sizes) + len(frames))
        frames.extend(bytes(buffer.data()))
    (assets / "usagedesk.ico").write_bytes(directory + frames)


if __name__ == "__main__":
    main()
