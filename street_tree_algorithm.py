from collections import Counter
from statistics import median

from qgis.PyQt.QtCore import QCoreApplication, QMetaType
from qgis.core import (
    Qgis,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureRequest,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterDistance,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsSpatialIndex,
    QgsVariantUtils,
)


def _species_stats(species_values):
    """Return (species_count, top_species, top_species_pct) for one segment.

    Blank and NULL values are ignored. Names are compared case-insensitively
    and the percentage is the share of trees that have a species value.
    """
    labels = {}
    keys = []
    for value in species_values:
        if QgsVariantUtils.isNull(value):
            continue
        text = str(value).strip()
        if not text:
            continue
        key = text.lower()
        labels.setdefault(key, text)
        keys.append(key)

    if not keys:
        return 0, None, None
    top_key, top_n = Counter(keys).most_common(1)[0]
    return (len(set(keys)), labels[top_key],
            round(top_n / len(keys) * 100, 1))


def _size_stats(size_values):
    """Return (mean, median) of the valid sizes on one segment.

    NULL, non-numeric, zero, and negative values are ignored. Returns
    (None, None) if no valid sizes remain.
    """
    sizes = []
    for value in size_values:
        if QgsVariantUtils.isNull(value):
            continue
        try:
            v = float(value)
        except (TypeError, ValueError):
            continue
        if v > 0:
            sizes.append(v)
    if not sizes:
        return None, None
    return round(sum(sizes) / len(sizes), 2), round(median(sizes), 2)


class StreetTreeCountAlgorithm(QgsProcessingAlgorithm):

    STREETS = 'STREETS'
    TREES = 'TREES'
    SPECIES_FIELD = 'SPECIES_FIELD'
    SIZE_FIELD = 'SIZE_FIELD'
    DISTANCE = 'DISTANCE'
    REF_LENGTH = 'REF_LENGTH'
    OUTPUT = 'OUTPUT'

    def tr(self, string):
        return QCoreApplication.translate('StreetTreeCountAlgorithm', string)

    def createInstance(self):
        return StreetTreeCountAlgorithm()

    def name(self):
        return 'streettreeanalysis'

    def displayName(self):
        return self.tr('Street tree count')

    def group(self):
        return self.tr('Street trees')

    def groupId(self):
        return 'streettrees'

    def shortHelpString(self):
        return self.tr(
            'Buffers each street segment by the chosen distance and counts '
            'the trees inside. Each tree is counted for one segment only: '
            'if it falls inside several buffers, it goes to the segment '
            'whose centerline is closest. If a species field is chosen, '
            'the number of species, the most common species and its share '
            'of trees are also reported. If a size field is chosen, its '
            'average and median per segment are reported in fields named '
            'avg_<field> and median_<field>. Zero and negative sizes are '
            'ignored. Segment length and tree density per reference length '
            'are always reported.')

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.STREETS, self.tr('Street centerlines'),
            [Qgis.ProcessingSourceType.VectorLine]))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.TREES, self.tr('Trees'),
            [Qgis.ProcessingSourceType.VectorPoint]))
        self.addParameter(QgsProcessingParameterField(
            self.SPECIES_FIELD, self.tr('Species field'),
            parentLayerParameterName=self.TREES,
            type=Qgis.ProcessingFieldParameterDataType.Any,
            optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.SIZE_FIELD, self.tr('Size field to average (for example DBH)'),
            parentLayerParameterName=self.TREES,
            type=Qgis.ProcessingFieldParameterDataType.Numeric,
            optional=True))
        self.addParameter(QgsProcessingParameterDistance(
            self.DISTANCE, self.tr('Buffer distance'),
            defaultValue=50.0, parentParameterName=self.STREETS,
            minValue=0.0))
        self.addParameter(QgsProcessingParameterDistance(
            self.REF_LENGTH,
            self.tr('Density reference length (trees per this length)'),
            defaultValue=100.0, parentParameterName=self.STREETS,
            minValue=0.1))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, self.tr('Street tree count'),
            Qgis.ProcessingSourceType.VectorLine))

    def processAlgorithm(self, parameters, context, feedback):
        streets = self.parameterAsSource(parameters, self.STREETS, context)
        trees = self.parameterAsSource(parameters, self.TREES, context)
        if streets is None:
            raise QgsProcessingException(
                self.invalidSourceError(parameters, self.STREETS))
        if trees is None:
            raise QgsProcessingException(
                self.invalidSourceError(parameters, self.TREES))

        species_field = self.parameterAsString(
            parameters, self.SPECIES_FIELD, context)
        size_field = self.parameterAsString(
            parameters, self.SIZE_FIELD, context)

        if streets.sourceCrs().isGeographic():
            raise QgsProcessingException(self.tr(
                'The street layer uses a geographic CRS. Reproject it to a '
                'projected CRS (for example EPSG:2272) first.'))
        if streets.sourceCrs().authid() == 'EPSG:3857':
            feedback.pushWarning(self.tr(
                'Streets are in EPSG:3857, which distorts distances. '
                'Reproject to a local CRS (for example EPSG:2272) for '
                'accurate buffers.'))

        distance = self.parameterAsDouble(parameters, self.DISTANCE, context)
        ref_length = self.parameterAsDouble(
            parameters, self.REF_LENGTH, context)

        transform = QgsCoordinateTransform(
            trees.sourceCrs(), streets.sourceCrs(), context.transformContext())

        total = max(streets.featureCount() + trees.featureCount(), 1)
        step = 0

        # 1. Buffer every street and index the buffers
        street_feats = {}
        street_geoms = {}
        buffers = {}
        index = QgsSpatialIndex()
        for street in streets.getFeatures():
            if feedback.isCanceled():
                return {}
            street_feats[street.id()] = street
            geom = street.geometry()
            if not geom.isNull() and not geom.isEmpty():
                buf = geom.buffer(distance, 8)
                if not buf.isNull() and not buf.isEmpty():
                    street_geoms[street.id()] = geom
                    buffers[street.id()] = buf
                    box = QgsFeature(street.id())
                    box.setGeometry(buf)
                    index.addFeature(box)
            step += 1
            feedback.setProgress(step / total * 100)

        # 2. Assign each tree to one street
        counts = {sid: 0 for sid in street_feats}
        species = {sid: [] for sid in street_feats}
        sizes = {sid: [] for sid in street_feats}

        needed = [f for f in (species_field, size_field) if f]
        request = QgsFeatureRequest()
        request.setSubsetOfAttributes(needed, trees.fields())

        assigned = 0
        unassigned = 0
        for tree in trees.getFeatures(request):
            if feedback.isCanceled():
                return {}
            tree_geom = tree.geometry()
            if not tree_geom.isNull() and not tree_geom.isEmpty():
                tree_geom.transform(transform)
                pt_geom = QgsGeometry.fromPointXY(tree_geom.centroid().asPoint())

                best_id, best_dist = None, None
                for sid in index.intersects(pt_geom.boundingBox()):
                    if buffers[sid].intersects(pt_geom):
                        d = street_geoms[sid].distance(pt_geom)
                        if best_dist is None or d < best_dist:
                            best_id, best_dist = sid, d
                if best_id is None:
                    unassigned += 1
                else:
                    counts[best_id] += 1
                    assigned += 1
                    if species_field:
                        species[best_id].append(tree[species_field])
                    if size_field:
                        sizes[best_id].append(tree[size_field])
            step += 1
            feedback.setProgress(step / total * 100)

        feedback.pushInfo(self.tr(
            f'Trees assigned to a street: {assigned}. '
            f'Trees outside every buffer: {unassigned}.'))

        # 3. Output fields, avoiding name collisions with the street layer
        fields = QgsFields(streets.fields())
        existing = {f.name() for f in fields}

        def unique(name):
            while name in existing:
                name += '_'
            existing.add(name)
            return name

        fields.append(QgsField(unique('tree_count'), QMetaType.Type.Int))
        if species_field:
            fields.append(QgsField(unique('species_count'), QMetaType.Type.Int))
            fields.append(QgsField(unique('top_species'), QMetaType.Type.QString))
            fields.append(QgsField(unique('top_species_pct'), QMetaType.Type.Double))
        if size_field:
            fields.append(QgsField(
                unique(f'avg_{size_field.lower()}'), QMetaType.Type.Double))
            fields.append(QgsField(
                unique(f'median_{size_field.lower()}'), QMetaType.Type.Double))
        fields.append(QgsField(unique('seg_length'), QMetaType.Type.Double))
        fields.append(QgsField(unique('tree_density'), QMetaType.Type.Double))

        sink, dest_id = self.parameterAsSink(
            parameters, self.OUTPUT, context, fields,
            streets.wkbType(), streets.sourceCrs())
        if sink is None:
            raise QgsProcessingException(
                self.invalidSinkError(parameters, self.OUTPUT))

        # 4. Write the output
        for sid, street in street_feats.items():
            if feedback.isCanceled():
                return {}
            has_geom = sid in buffers
            values = [counts[sid] if has_geom else None]
            if species_field:
                if has_geom:
                    values += list(_species_stats(species[sid]))
                else:
                    values += [None, None, None]
            if size_field:
                if has_geom:
                    values += list(_size_stats(sizes[sid]))
                else:
                    values += [None, None]
            if has_geom:
                seg_len = street_geoms[sid].length()
                density = (round(counts[sid] / seg_len * ref_length, 2)
                           if seg_len > 0 else None)
                values += [round(seg_len, 1), density]
            else:
                values += [None, None]

            feat = QgsFeature(fields)
            feat.setGeometry(street.geometry())
            feat.setAttributes(street.attributes() + values)
            sink.addFeature(feat, QgsFeatureSink.Flag.FastInsert)

        return {self.OUTPUT: dest_id}