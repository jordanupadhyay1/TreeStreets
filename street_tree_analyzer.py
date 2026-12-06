from pathlib import Path

from qgis.PyQt.QtGui import QIcon
try:
    from qgis.PyQt.QtGui import QAction  # Qt6 / QGIS 4
except ImportError:
    from qgis.PyQt.QtWidgets import QAction
from qgis.core import QgsApplication

from .street_tree_provider import StreetTreeProvider


class TreeStreets:
    """Registers the Processing provider and a toolbar button."""

    MENU = 'TreeStreets'
    ALGORITHM_ID = 'treestreets:streettreeanalysis'

    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.action = None

    def initGui(self):
        self.provider = StreetTreeProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

        icon_path = Path(__file__).parent / 'icon.png'
        if icon_path.exists():
            icon = QIcon(str(icon_path))
        else:
            icon = QgsApplication.getThemeIcon('/processingAlgorithm.svg')

        self.action = QAction(icon, 'TreeStreets', self.iface.mainWindow())
        self.action.setToolTip('Count and analyze trees along street segments')
        self.action.triggered.connect(self.run)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu(self.MENU, self.action)

    def unload(self):
        if self.action is not None:
            self.iface.removePluginMenu(self.MENU, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

    def run(self):
        import processing
        processing.execAlgorithmDialog(self.ALGORITHM_ID, {})