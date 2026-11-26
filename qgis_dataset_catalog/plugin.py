# SPDX-License-Identifier: GPL-2.0-or-later
from qgis.PyQt.QtGui import QIcon
try:
    from qgis.PyQt.QtGui import QAction
except ImportError:
    from qgis.PyQt.QtWidgets import QAction

from .window import CatalogWindow


class DatasetCatalogPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.window = None

    def initGui(self):
        self.action = QAction(QIcon(":/images/themes/default/mIconConnect.svg"),
                              "Lenga Maps", self.iface.mainWindow())
        self.action.triggered.connect(self.show)
        self.iface.addPluginToMenu("&Lenga Maps", self.action)
        self.iface.addToolBarIcon(self.action)

    def show(self):
        if self.window is None:
            self.window = CatalogWindow(self.iface)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def unload(self):
        if self.window is not None:
            self.window.shutdown()
            self.window.deleteLater()
            self.window = None
        self.iface.removePluginMenu("&Lenga Maps", self.action)
        self.iface.removeToolBarIcon(self.action)
        self.action.deleteLater()
