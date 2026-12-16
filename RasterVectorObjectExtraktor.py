from qgis.PyQt.QtCore import QCoreApplication, QVariant
from qgis.core import (
    QgsFeature,
    QgsField,
    QgsFields,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterBand,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterLayer,
    QgsVectorLayer,
    QgsWkbTypes,
)
import processing


class VektorExtraktor(QgsProcessingAlgorithm):
    """
    Extrahiert Pixel mit einem bestimmten Rasterwert als zusammenhängende
    Vektorpolygone und filtert Splitter-Polygone anhand einer Mindestpixelanzahl.
    """

    INPUT = 'INPUT'
    BAND = 'BAND'
    TARGET_VALUE = 'TARGET_VALUE'
    MIN_PIXELS = 'MIN_PIXELS'
    EIGHT_CONNECTED = 'EIGHT_CONNECTED'
    OUTPUT = 'OUTPUT'

    def tr(self, string):
        return QCoreApplication.translate('Processing', string)

    def createInstance(self):
        return VektorExtraktor()

    def name(self):
        return 'vektorextraktor'

    def displayName(self):
        return self.tr('VektorExtraktor')

    def group(self):
        return self.tr('Eigene Werkzeuge')

    def groupId(self):
        return 'eigene_werkzeuge'

    def shortHelpString(self):
        return self.tr(
            'Extrahiert alle Pixel eines Rasterlayers mit einem definierten Wert '
            'als Vektorpolygone. Direkt angrenzende Pixel werden zu einem Polygon '
            'verschmolzen. Polygone mit weniger als der angegebenen Mindestanzahl '
            'an Pixeln werden entfernt.'
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterRasterLayer(
                self.INPUT,
                self.tr('Eingabe-Rasterlayer'),
            )
        )

        self.addParameter(
            QgsProcessingParameterBand(
                self.BAND,
                self.tr('Rasterband'),
                defaultValue=1,
                parentLayerParameterName=self.INPUT,
            )
        )

        self.addParameter(
            QgsProcessingParameterNumber(
                self.TARGET_VALUE,
                self.tr('Zielwert der zu extrahierenden Pixel'),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=1.0,
            )
        )

        self.addParameter(
            QgsProcessingParameterNumber(
                self.MIN_PIXELS,
                self.tr('Mindestanzahl zusammenhängender Pixel (Splitter-Filter)'),
                type=QgsProcessingParameterNumber.Integer,
                minValue=1,
                defaultValue=5,
            )
        )

        self.addParameter(
            QgsProcessingParameterBoolean(
                self.EIGHT_CONNECTED,
                self.tr('Auch diagonal berührende Pixel verbinden (8er-Nachbarschaft)'),
                defaultValue=False,
            )
        )

        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                self.tr('Extrahierte Polygone'),
                type=QgsProcessing.TypeVectorPolygon,
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        raster_layer = self.parameterAsRasterLayer(parameters, self.INPUT, context)
        if raster_layer is None or not raster_layer.isValid():
            raise QgsProcessingException(self.tr('Ungültiger Eingabe-Rasterlayer.'))

        band = self.parameterAsInt(parameters, self.BAND, context)
        target_value = self.parameterAsDouble(parameters, self.TARGET_VALUE, context)
        min_pixels = self.parameterAsInt(parameters, self.MIN_PIXELS, context)
        eight_connected = self.parameterAsBool(parameters, self.EIGHT_CONNECTED, context)

        # Fläche eines einzelnen Pixels in Layer-Einheiten berechnen
        px_width = abs(raster_layer.rasterUnitsPerPixelX())
        px_height = abs(raster_layer.rasterUnitsPerPixelY())
        single_pixel_area = px_width * px_height

        if single_pixel_area <= 0:
            raise QgsProcessingException(
                self.tr('Pixelgröße des Rasters konnte nicht bestimmt werden.')
            )

        # Leichte Toleranz (0.999) verhindert Rundungsfehler bei exakter Pixelanzahl
        min_area = min_pixels * single_pixel_area * 0.999

        # Ziel-Attributtabelle definieren
        fields = QgsFields()
        fields.append(QgsField('id', QVariant.Int))
        fields.append(QgsField('pixel_wert', QVariant.Double))
        fields.append(QgsField('pixel_anzahl', QVariant.Int))
        fields.append(QgsField('flaeche', QVariant.Double))

        (sink, dest_id) = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            fields,
            QgsWkbTypes.Polygon,
            raster_layer.crs(),
        )

        if sink is None:
            raise QgsProcessingException(self.tr('Ausgabe-Layer konnte nicht erstellt werden.'))

        # Schritt 1: Binäre Maske erzeugen (1 = Zielwert, 0 = NoData)
        feedback.setProgressText(self.tr('Filtere Pixel mit Zielwert...'))
        mask_result = processing.run(
            'gdal:rastercalculator',
            {
                'INPUT_A': raster_layer,
                'BAND_A': band,
                'FORMULA': f'abs(A - ({target_value})) < 1e-6',
                'NO_DATA': 0,
                'RTYPE': 0,  # Byte
                'OUTPUT': 'TEMPORARY_OUTPUT',
            },
            context=context,
            feedback=feedback,
            is_child_algorithm=True,
        )

        if feedback.isCanceled():
            return {}

        # Schritt 2: Zusammenhängende Pixel in Polygone umwandeln
        feedback.setProgressText(self.tr('Vektorisiere angrenzende Pixel...'))
        poly_result = processing.run(
            'gdal:polygonize',
            {
                'INPUT': mask_result['OUTPUT'],
                'BAND': 1,
                'FIELD': 'DN',
                'EIGHT_CONNECTEDNESS': eight_connected,
                'OUTPUT': 'TEMPORARY_OUTPUT',
            },
            context=context,
            feedback=feedback,
            is_child_algorithm=True,
        )

        if feedback.isCanceled():
            return {}

        poly_layer = QgsVectorLayer(poly_result['OUTPUT'], 'polygonized', 'ogr')
        if not poly_layer.isValid():
            raise QgsProcessingException(self.tr('Fehler bei der Vektorisierung des Rasters.'))

        # Schritt 3: Splitter-Polygone herausfiltern und Attribute schreiben
        feedback.setProgressText(self.tr('Filtere Splitter-Polygone...'))
        total_features = poly_layer.featureCount()
        feature_id = 1

        for idx, feat in enumerate(poly_layer.getFeatures()):
            if feedback.isCanceled():
                break

            if feat['DN'] != 1:
                continue

            geom = feat.geometry()
            if geom.isNull() or geom.isEmpty():
                continue

            area = geom.area()
            if area >= min_area:
                pixel_count = int(round(area / single_pixel_area))
                out_feat = QgsFeature(fields)
                out_feat.setGeometry(geom)
                out_feat.setAttributes([
                    feature_id,
                    target_value,
                    pixel_count,
                    round(area, 4),
                ])
                sink.addFeature(out_feat)
                feature_id += 1

            if total_features > 0:
                feedback.setProgress(int((idx + 1) / total_features * 100))

        return {self.OUTPUT: dest_id}