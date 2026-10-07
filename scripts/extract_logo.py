"""Extract the icon (monitor + arrow) from the new logo and create SVG assets.

The new logo has the icon on the left and "WallNext" text on the right.
We extract just the icon part for the app icon, and keep the full logo for README.
"""

import sys
from pathlib import Path

from PySide6.QtCore import QRect, QRectF, QSize
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgGenerator

ROOT = Path(__file__).resolve().parents[1]
NEW_LOGO = ROOT / "assets" / "img.png"
ASSETS = ROOT / "assets"
ICONS_DIR = ROOT / "src" / "wallnext" / "gui" / "icons"


def extract_icon(source: Path, dest: Path):
    """Extract the icon portion (monitor + arrow) from the full logo."""
    pixmap = QPixmap(str(source))
    # The icon is the monitor with arrow, roughly left 40% of the image
    # Image is 1024x559, icon ends around x=400
    icon_width = 400
    # Center vertically with some padding
    margin = 50
    rect = QRect(0, margin, icon_width, pixmap.height() - 2 * margin)
    icon_pixmap = pixmap.copy(rect)
    icon_pixmap.save(str(dest), "PNG")
    print(f"Extracted icon: {dest} ({icon_pixmap.width()}x{icon_pixmap.height()})")
    return icon_pixmap


def create_svg_from_pixmap(pixmap: QPixmap, svg_path: Path, size: int = 256):
    """Convert a pixmap to SVG."""
    generator = QSvgGenerator()
    generator.setFileName(str(svg_path))
    generator.setSize(QSize(size, size))
    generator.setViewBox(QRectF(0, 0, size, size))
    generator.setResolution(300)
    
    painter = QPainter(generator)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pixmap.scaled(
        QSize(size, size),
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation
    )
    painter.drawPixmap(0, 0, pixmap.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    painter.end()
    print(f"Created SVG: {svg_path}")


def main():
    QGuiApplication(sys.argv)
    
    # Load the new logo
    if not NEW_LOGO.exists():
        print(f"Error: {NEW_LOGO} not found")
        sys.exit(1)
    
    # Extract the icon portion
    icon_png = ASSETS / "wallnext_icon.png"
    icon_pixmap = extract_icon(NEW_LOGO, icon_png)
    
    # Create SVG from the icon
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    svg_path = ICONS_DIR / "wallnext.svg"
    create_svg_from_pixmap(icon_pixmap, svg_path)
    
    # Also save a square version for README
    readme_png = ASSETS / "wallnext_readme.png"
    icon_pixmap.scaled(256, 256, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation).save(str(readme_png), "PNG")
    print(f"Saved README icon: {readme_png}")
    
    print("\nNext steps:")
    print("1. Review the extracted icon in assets/wallnext_icon.png")
    print("2. If needed, adjust icon_width_ratio in the script")
    print("3. Run 'just icon' to generate .ico and .png assets")


if __name__ == "__main__":
    main()
