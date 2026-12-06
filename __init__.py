def classFactory(iface):
    from .street_tree_analyzer import TreeStreets
    return TreeStreets(iface)