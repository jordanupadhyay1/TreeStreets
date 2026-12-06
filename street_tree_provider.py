from qgis.core import QgsProcessingProvider

from .street_tree_algorithm import StreetTreeCountAlgorithm


class StreetTreeProvider(QgsProcessingProvider):

    def id(self):
        return 'treestreets'

    def name(self):
        return 'TreeStreets'

    def loadAlgorithms(self):
        self.addAlgorithm(StreetTreeCountAlgorithm())