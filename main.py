"""
main.py  -  entry point of the Novecento+ acquisition GUI
=========================================================

Usage (from this folder):
    python main.py              # real device (configure IP in the Setup tab)
    python main.py --simulate   # start with the software simulator pre-selected

A small splash window is shown immediately, BEFORE the heavy scientific
libraries (numpy, scipy, pyqtgraph) are imported. On Windows the first start
after a reboot can take a while because the antivirus scans every library
file the first time it is loaded; the splash shows the program is loading.

The user's appearance settings (theme, text size; View > Appearance...) are read
here from their settings file and applied before the windows are built.

See README.md for installation and usage.
"""

import argparse
import sys

from PyQt5 import QtCore, QtGui, QtWidgets

from novecento_gui.gui import themes        # light: no numpy / pyqtgraph behind it


def make_splash(theme: themes.Theme) -> QtWidgets.QSplashScreen:
    """Splash window drawn in code (no image file needed), in the colours of the subject feedback."""
    pixmap = QtGui.QPixmap(460, 150)
    pixmap.fill(QtGui.QColor(theme.feedback_background))
    painter = QtGui.QPainter(pixmap)
    painter.setPen(QtGui.QColor(theme.feedback_target))
    font = QtGui.QFont()
    font.setPointSize(18)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect().adjusted(0, 25, 0, 0), QtCore.Qt.AlignHCenter, "Novecento+ acquisition GUI")
    painter.end()
    splash = QtWidgets.QSplashScreen(pixmap)
    splash.showMessage("Loading libraries...", QtCore.Qt.AlignHCenter | QtCore.Qt.AlignBottom,
                       QtGui.QColor(theme.feedback_axis))
    return splash


def main() -> int:
    parser = argparse.ArgumentParser(description="Novecento+ acquisition GUI")
    parser.add_argument("--simulate", action="store_true",
                        help="pre-select the simulated device (no hardware needed)")
    args = parser.parse_args()

    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling, True)
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_UseHighDpiPixmaps, True)
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    appearance = themes.load_settings()
    splash = make_splash(appearance.active())
    splash.show()
    app.processEvents()

    # Heavy imports (numpy, scipy, pyqtgraph) happen here, while the splash is visible
    from novecento_gui.gui import style
    from novecento_gui.gui.main_window import MainWindow

    style.apply_text_settings(appearance.text_scale, appearance.font_family)
    style.configure_pyqtgraph(appearance.active())
    window = MainWindow(start_simulated=args.simulate, appearance=appearance)
    window.show()
    splash.finish(window)
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
