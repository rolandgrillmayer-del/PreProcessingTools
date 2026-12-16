# -*- coding: utf-8 -*-
import os
from datetime import datetime

from qgis.PyQt.QtCore import QCoreApplication, QVariant
from qgis.PyQt.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTableWidget,
    QPushButton,
    QComboBox,
    QDoubleSpinBox,
    QHeaderView,
    QAbstractItemView,
)
from qgis.core import (
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingFeatureSourceDefinition,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterCrs,
    QgsProcessingParameterMatrix,
    QgsProcessingParameterDistance,
    QgsProcessingParameterNumber,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFileDestination,
    QgsCoordinateTransform,
    QgsCsException,
    QgsFeatureRequest,
    QgsFeatureSink,
    QgsFeature,
    QgsFields,
    QgsField,
    QgsGeometry,
    QgsRectangle,
    QgsSpatialIndex,
    QgsVectorLayer,
    QgsProject,
    QgsWkbTypes,
)

try:
    from qgis.core import Qgis

    QGIS_VERSION_STR = Qgis.QGIS_VERSION
    CAP_STYLES = [
        Qgis.EndCapStyle.Round,
        Qgis.EndCapStyle.Flat,
        Qgis.EndCapStyle.Square,
    ]
    JOIN_ROUND = Qgis.JoinStyle.Round
    POLYGON_WKB = Qgis.WkbType.Polygon
    POLYGON_GEOM_TYPE = Qgis.GeometryType.Polygon
except AttributeError:
    QGIS_VERSION_STR = 'QGIS 3'
    CAP_STYLES = [
        QgsGeometry.CapRound,
        QgsGeometry.CapFlat,
        QgsGeometry.CapSquare,
    ]
    JOIN_ROUND = QgsGeometry.JoinStyleRound
    POLYGON_WKB = QgsWkbTypes.Polygon
    POLYGON_GEOM_TYPE = QgsWkbTypes.PolygonGeometry

try:
    from processing.gui.wrappers import WidgetWrapper

    HAS_GUI = True
except ImportError:
    WidgetWrapper = object
    HAS_GUI = False


def _sort_cat_key(val):
    s = str(val)
    return (0, float(s)) if s.replace('.', '', 1).lstrip('-').isdigit() else (1, s)


class EdgeCatBufferWidgetWrapper(WidgetWrapper):
    """Dynamische Auswahlliste (EDGECAT + Bufferbreite) für beliebig viele Kategorien."""

    def createWidget(self):
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(['EDGECAT', 'Bufferbreite'])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setMinimumHeight(150)
        layout.addWidget(self.table)

        btn_layout = QHBoxLayout()
        btn_add = QPushButton('+ EDGECAT hinzufügen')
        btn_remove = QPushButton('- Auswahl entfernen')
        btn_add.clicked.connect(lambda: self._add_row())
        btn_remove.clicked.connect(self._remove_selected_rows)
        btn_layout.addWidget(btn_add)
        btn_layout.addWidget(btn_remove)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        self.unique_edgecats = []
        self.input_wrapper = None
        self.field_wrapper = None
        self._add_row()
        return container

    def _notify_changed(self):
        self.widgetValueHasChanged.emit(self)

    def postInitialize(self, wrappers):
        for wrapper in wrappers:
            param_name = wrapper.parameterDefinition().name()
            if param_name == 'INPUT':
                self.input_wrapper = wrapper
                wrapper.widgetValueHasChanged.connect(self._refresh_unique_values)
            elif param_name == 'EDGECAT_FIELD':
                self.field_wrapper = wrapper
                wrapper.widgetValueHasChanged.connect(self._refresh_unique_values)
        self._refresh_unique_values()

    def _resolve_layer(self):
        if self.input_wrapper is None:
            return None
        val = self.input_wrapper.parameterValue()
        if isinstance(val, QgsProcessingFeatureSourceDefinition):
            val = val.source
        if hasattr(val, 'staticValue'):
            val = val.staticValue()
        if isinstance(val, QgsVectorLayer):
            return val if val.isValid() else None
        if isinstance(val, str) and val:
            layer = QgsProject.instance().mapLayer(val)
            if isinstance(layer, QgsVectorLayer) and layer.isValid():
                return layer
            vl = QgsVectorLayer(val, 'tmp_gip', 'ogr')
            if vl.isValid():
                return vl
        return None

    def _refresh_unique_values(self, *args):
        layer = self._resolve_layer()
        field_name = 'EDGECAT'
        if self.field_wrapper is not None:
            f_val = self.field_wrapper.parameterValue()
            if isinstance(f_val, str) and f_val.strip():
                field_name = f_val.strip()

        cats = []
        if layer is not None:
            idx = layer.fields().lookupField(field_name)
            if idx != -1:
                cleaned = []
                for v in layer.uniqueValues(idx):
                    if v is None or (hasattr(v, 'isNull') and v.isNull()):
                        continue
                    s = str(v).strip()
                    if s:
                        cleaned.append(s)
                cats = sorted(set(cleaned), key=_sort_cat_key)

        self.unique_edgecats = cats
        if self.table is None:
            return

        for row in range(self.table.rowCount()):
            combo = self.table.cellWidget(row, 0)
            if isinstance(combo, QComboBox):
                current = combo.currentText()
                combo.blockSignals(True)
                combo.clear()
                combo.addItems(self.unique_edgecats)
                combo.setCurrentText(current)
                combo.blockSignals(False)

    def _add_row(self, edgecat_val='', buffer_val=5.0):
        row = self.table.rowCount()
        self.table.insertRow(row)

        combo = QComboBox()
        combo.setEditable(True)
        combo.addItems(self.unique_edgecats)
        if combo.lineEdit() is not None:
            combo.lineEdit().setPlaceholderText('EDGECAT wählen...')
        combo.setCurrentText(str(edgecat_val) if edgecat_val != '' else '')
        combo.currentTextChanged.connect(lambda _: self._notify_changed())
        self.table.setCellWidget(row, 0, combo)

        spin = QDoubleSpinBox()
        spin.setRange(0.0, 100000.0)
        spin.setDecimals(2)
        spin.setSingleStep(1.0)
        spin.setSuffix(' m')
        spin.setValue(float(buffer_val))
        spin.valueChanged.connect(lambda _: self._notify_changed())
        self.table.setCellWidget(row, 1, spin)

        self._notify_changed()

    def _remove_selected_rows(self):
        selected = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        for row in selected:
            self.table.removeRow(row)
        if self.table.rowCount() == 0:
            self._add_row()
        self._notify_changed()

    def value(self):
        result = []
        for row in range(self.table.rowCount()):
            combo = self.table.cellWidget(row, 0)
            spin = self.table.cellWidget(row, 1)
            if isinstance(combo, QComboBox) and isinstance(spin, QDoubleSpinBox):
                cat = combo.currentText().strip()
                if cat != '':
                    result.extend([cat, spin.value()])
        return result

    def setValue(self, value):
        self.table.setRowCount(0)
        if isinstance(value, (list, tuple)) and len(value) >= 2:
            for i in range(0, len(value) - 1, 2):
                try:
                    buf = float(value[i + 1])
                except (TypeError, ValueError):
                    buf = 5.0
                self._add_row(value[i], buf)
        if self.table.rowCount() == 0:
            self._add_row()


class GipEdgeCatBufferAlgorithm(QgsProcessingAlgorithm):
    INPUT = 'INPUT'
    BRUNNEL_INPUT = 'BRUNNEL_INPUT'
    AREA = 'AREA'
    EDGECAT_FIELD = 'EDGECAT_FIELD'
    TARGET_CRS = 'TARGET_CRS'
    CATEGORY_BUFFERS = 'CATEGORY_BUFFERS'
    DEFAULT_BUFFER = 'DEFAULT_BUFFER'
    END_CAP_STYLE = 'END_CAP_STYLE'
    SEGMENTS = 'SEGMENTS'
    OUTPUT = 'OUTPUT'
    PARAM_LOG = 'PARAM_LOG'

    KEEP_ATTRIBUTES = ['MAINNAMETEXT', 'REGCODE', 'EDGECAT']
    BRUNNEL_EXTRA_BUFFER = 5.0
    CAP_STYLE_LABELS = ['Rund', 'Flach', 'Rechteckig']

    def tr(self, string):
        return QCoreApplication.translate('Processing', string)

    def createInstance(self):
        return GipEdgeCatBufferAlgorithm()

    def name(self):
        return 'gip_edgecat_buffer_to_gpkg'

    def displayName(self):
        return self.tr('GIP Straßen nach EDGECAT puffern (GeoPackage)')

    def group(self):
        return self.tr('GIP Werkzeuge')

    def groupId(self):
        return 'gip_tools'

    def shortHelpString(self):
        return self.tr(
            '1. Schritt: Selektiert alle GIP-Straßenabschnitte (inkl. ihrer EDGECAT-Kategorien), '
            'die in das gewählte Gebiet (Bundesland/Gemeinde) fallen.\n'
            '2. Schritt: Projiziert die selektierten Straßen in das gewählte Ziel-KBS '
            '(Standard: EPSG:31287) und puffert ausgewählte EDGECAT-Kategorien mit individuellen '
            'Bufferbreiten sowie alle übrigen Kategorien mit der Standard-Bufferbreite.\n'
            '3. Schritt: Vereinigt (Dissolve) alle Pufferpolygone derselben EDGECAT.\n'
            '4. Schritt: Projiziert den GIP-Brunnel-Datensatz in dasselbe Ziel-KBS, ermittelt für '
            'jeden Brunnel-Linestring die Bufferbreite der darunterliegenden Straßenkategorie '
            '(+ 5 m Sicherheitszuschlag), stanzt diese Flächen als Löcher aus den Straßenpolygonen '
            'aus, speichert das Ergebnis als reinen SinglePolygon-Datensatz (MAINNAMETEXT, REGCODE, EDGECAT) '
            'und dokumentiert alle verwendeten Parameter in einer Textdatei.'
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT,
                self.tr('GIP Straßen-Layer (Linien)'),
                [QgsProcessing.TypeVectorLine],
            )
        )

        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.BRUNNEL_INPUT,
                self.tr('GIP Brunnel-Layer (Linien – Brücken/Tunnel für Aussparungen)'),
                [QgsProcessing.TypeVectorLine],
                optional=True,
            )
        )

        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.AREA,
                self.tr('Untersuchungsgebiet (Bundesland / Gemeinde)'),
                [QgsProcessing.TypeVectorPolygon],
            )
        )

        self.addParameter(
            QgsProcessingParameterField(
                self.EDGECAT_FIELD,
                self.tr('EDGECAT-Attributfeld'),
                defaultValue='EDGECAT',
                parentLayerParameterName=self.INPUT,
                type=QgsProcessingParameterField.Any,
            )
        )

        self.addParameter(
            QgsProcessingParameterCrs(
                self.TARGET_CRS,
                self.tr('Ziel-Koordinatenbezugssystem für Projektion & Pufferung'),
                defaultValue='EPSG:31287',
            )
        )

        matrix_param = QgsProcessingParameterMatrix(
            self.CATEGORY_BUFFERS,
            self.tr('Individuelle Bufferbreiten pro ausgewählter EDGECAT'),
            numberRows=1,
            hasFixedNumberRows=False,
            headers=[self.tr('EDGECAT'), self.tr('Bufferbreite')],
            defaultValue=[],
        )
        if HAS_GUI:
            matrix_param.setMetadata(
                {'widget_wrapper': {'class': EdgeCatBufferWidgetWrapper}}
            )
        self.addParameter(matrix_param)

        self.addParameter(
            QgsProcessingParameterDistance(
                self.DEFAULT_BUFFER,
                self.tr('Standard-Bufferbreite für alle nicht selektierten EDGECAT'),
                defaultValue=3.0,
                parentParameterName=self.TARGET_CRS,
                minValue=0.0,
            )
        )

        self.addParameter(
            QgsProcessingParameterEnum(
                self.END_CAP_STYLE,
                self.tr('Endkappen-Stil'),
                options=[self.tr('Rund'), self.tr('Flach'), self.tr('Rechteckig')],
                defaultValue=0,
            )
        )

        self.addParameter(
            QgsProcessingParameterNumber(
                self.SEGMENTS,
                self.tr('Segmente für Rundungen'),
                type=QgsProcessingParameterNumber.Integer,
                defaultValue=8,
                minValue=1,
                maxValue=64,
            )
        )

        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                self.tr('Gepufferte GIP-Straßen SinglePolygon (GeoPackage)'),
                type=QgsProcessing.TypeVectorPolygon,
            )
        )

        self.addParameter(
            QgsProcessingParameterFileDestination(
                self.PARAM_LOG,
                self.tr('Parameter-Dokumentation (Textdatei)'),
                fileFilter='Textdateien (*.txt)',
            )
        )

    def _describe_source_param(self, param_name, parameters, context, source):
        if source is None:
            return {
                'name': 'Nicht angegeben',
                'uri': '-',
                'crs': '-',
                'feature_count': 0,
                'selected_only': False,
            }

        raw_val = parameters.get(param_name)
        selected_only = False
        src_ref = raw_val
        if isinstance(raw_val, QgsProcessingFeatureSourceDefinition):
            selected_only = bool(raw_val.selectedFeaturesOnly)
            src_ref = raw_val.source
        if hasattr(src_ref, 'staticValue'):
            src_ref = src_ref.staticValue()

        uri = str(src_ref) if src_ref is not None else source.sourceName()
        if isinstance(src_ref, QgsVectorLayer):
            uri = src_ref.source()
        elif isinstance(src_ref, str) and src_ref:
            proj = context.project() or QgsProject.instance()
            lyr = proj.mapLayer(src_ref)
            if isinstance(lyr, QgsVectorLayer):
                uri = lyr.source()

        crs = source.sourceCrs()
        crs_str = f'{crs.authid()} ({crs.description()})' if crs.isValid() else 'Unbekannt'

        return {
            'name': source.sourceName(),
            'uri': uri,
            'crs': crs_str,
            'feature_count': source.featureCount(),
            'selected_only': selected_only,
        }

    def _write_parameter_report(self, log_path, report_data):
        if not log_path:
            return

        parent_dir = os.path.dirname(os.path.abspath(log_path))
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)

        lines = [
            '================================================================================',
            'GIP STRASSEN-EXTRAKTION & PUFFERUNG - PARAMETER-DOKUMENTATION',
            '================================================================================',
            f"Startzeitpunkt:               {report_data['start_time']}",
            f"Endzeitpunkt:                 {report_data['end_time']}",
            f"Verarbeitungsdauer:           {report_data['duration_sec']:.2f} Sekunden",
            f"Algorithmus:                  {self.displayName()} ({self.name()})",
            f"QGIS-Version:                 {QGIS_VERSION_STR}",
            '',
            '--------------------------------------------------------------------------------',
            '1. EINGABEDATEN',
            '--------------------------------------------------------------------------------',
            f"GIP Straßen-Layer:            {report_data['input_info']['name']}",
            f"  Datenquelle / Pfad:         {report_data['input_info']['uri']}",
            f"  Quell-KBS:                  {report_data['input_info']['crs']}",
            f"  Anzahl Features (gesamt):   {report_data['input_info']['feature_count']}",
            f"  Nur gewählte Objekte:       {'Ja' if report_data['input_info']['selected_only'] else 'Nein'}",
            '',
            f"GIP Brunnel-Layer:            {report_data['brunnel_info']['name']}",
            f"  Datenquelle / Pfad:         {report_data['brunnel_info']['uri']}",
            f"  Quell-KBS:                  {report_data['brunnel_info']['crs']}",
            f"  Anzahl Features (gesamt):   {report_data['brunnel_info']['feature_count']}",
            f"  Nur gewählte Objekte:       {'Ja' if report_data['brunnel_info']['selected_only'] else 'Nein'}",
            '',
            f"Untersuchungsgebiet:          {report_data['area_info']['name']}",
            f"  Datenquelle / Pfad:         {report_data['area_info']['uri']}",
            f"  Quell-KBS:                  {report_data['area_info']['crs']}",
            f"  Anzahl Gebiets-Polygone:    {report_data['area_info']['feature_count']}",
            f"  Nur gewählte Objekte:       {'Ja' if report_data['area_info']['selected_only'] else 'Nein'}",
            '',
            '--------------------------------------------------------------------------------',
            '2. KOORDINATENBEZUGSSYSTEM & PUFFER-EINSTELLUNGEN',
            '--------------------------------------------------------------------------------',
            f"Ziel-KBS (Projektion/Puffer): {report_data['target_crs']}",
            f"EDGECAT-Attributfeld:         {report_data['edgecat_field']}",
            f"Endkappen-Stil:               {report_data['end_cap_label']}",
            f"Segmente für Rundungen:       {report_data['segments']}",
            f"Standard-Bufferbreite:        {report_data['default_buffer']:.2f} m (für nicht selektierte EDGECAT)",
            f"Brunnel-Sicherheitszuschlag:  +{self.BRUNNEL_EXTRA_BUFFER:.2f} m (auf jeweilige Straßen-Bufferbreite)",
            f"Brunnel Standard-Aussparung:  {report_data['default_buffer'] + self.BRUNNEL_EXTRA_BUFFER:.2f} m (für nicht selektierte EDGECAT)",
            '',
            '--------------------------------------------------------------------------------',
            '3. INDIVIDUELL SELEKTIERTE EDGECAT-KATEGORIEN & BUFFERBREITEN',
            '--------------------------------------------------------------------------------',
        ]

        custom_buffers = report_data['custom_buffers']
        if custom_buffers:
            lines.append(
                f"{'EDGECAT':<25} | {'Straßen-Buffer (m)':>20} | {'Brunnel-Aussparung (+5 m)':>26}"
            )
            lines.append('-' * 77)
            for cat_key in sorted(custom_buffers.keys(), key=_sort_cat_key):
                buf_val = custom_buffers[cat_key]
                hole_val = buf_val + self.BRUNNEL_EXTRA_BUFFER
                lines.append(f'{cat_key:<25} | {buf_val:>20.2f} | {hole_val:>26.2f}')
        else:
            lines.append(
                'Keine individuellen EDGECAT-Kategorien ausgewählt (alle Kategorien mit Standard-Bufferbreite berechnet).'
            )

        found_cats = report_data['found_edgecats']
        lines.extend([
            '',
            '--------------------------------------------------------------------------------',
            '4. AUSGABEDATEN & VERARBEITUNGSSTATISTIK',
            '--------------------------------------------------------------------------------',
            f"Ausgabe-GeoPackage:           {report_data['output_gpkg']}",
            f"Parameter-Textdatei:          {log_path}",
            f"Geometrietyp:                 SinglePolygon (WKB Polygon)",
            f"Gespeicherte Attribute:       {', '.join(self.KEEP_ATTRIBUTES)}",
            f"Vorkommende EDGECAT im Gebiet:{' ' + ', '.join(found_cats) if found_cats else ' keine'}",
            f"Straßen im Gebiet selektiert: {report_data['selected_roads']}",
            f"  davon individuelle Breite:  {report_data['count_custom']}",
            f"  davon Standard-Breite:      {report_data['count_default']}",
            f"  übersprungene Abschnitte:   {report_data['count_skipped']}",
            f"Verarbeitete Brunnel-Linien:  {report_data['brunnel_processed']}",
            f"Vereinigte EDGECAT-Gruppen:   {report_data['dissolved_groups']}",
            f"Erzeugte SinglePolygone:      {report_data['singlepolygon_count']}",
            '================================================================================',
            '',
        ])

        with open(log_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))

    def _determine_brunnel_base_buffer(
        self,
        brunnel_geom,
        brunnel_fallback_cat,
        road_index,
        road_records,
        custom_buffers,
        default_buffer,
    ):
        """Ermittelt die definierte Bufferbreite der Straßenkategorie, auf der der Brunnel-Linestring liegt."""
        search_rect = brunnel_geom.boundingBox()
        search_rect.grow(1.0)
        candidate_ids = road_index.intersects(search_rect)

        best_shared_len = -1.0
        best_base_dist_by_len = None

        for fid in candidate_ids:
            road_geom, road_cat, base_dist = road_records[fid]
            road_tol = road_geom.buffer(0.1, 2)
            if road_tol is None or road_tol.isEmpty():
                continue
            inter = brunnel_geom.intersection(road_tol)
            if inter is None or inter.isEmpty():
                continue
            shared_len = inter.length()
            if shared_len > best_shared_len + 1e-6:
                best_shared_len = shared_len
                best_base_dist_by_len = base_dist
            elif abs(shared_len - best_shared_len) <= 1e-6 and best_base_dist_by_len is not None:
                if base_dist > best_base_dist_by_len:
                    best_base_dist_by_len = base_dist

        if best_shared_len > 0.0 and best_base_dist_by_len is not None:
            return best_base_dist_by_len

        best_min_dist = float('inf')
        best_nearest_base_dist = None
        for fid in candidate_ids:
            road_geom, road_cat, base_dist = road_records[fid]
            d = brunnel_geom.distance(road_geom)
            if d <= 1.0 and d < best_min_dist:
                best_min_dist = d
                best_nearest_base_dist = base_dist

        if best_nearest_base_dist is not None:
            return best_nearest_base_dist

        if brunnel_fallback_cat:
            return custom_buffers.get(brunnel_fallback_cat, default_buffer)

        return default_buffer

    def processAlgorithm(self, parameters, context, feedback):
        start_dt = datetime.now()

        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, self.INPUT))

        brunnel_source = self.parameterAsSource(parameters, self.BRUNNEL_INPUT, context)

        area_source = self.parameterAsSource(parameters, self.AREA, context)
        if area_source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, self.AREA))

        target_crs = self.parameterAsCrs(parameters, self.TARGET_CRS, context)
        if not target_crs.isValid():
            raise QgsProcessingException(
                self.tr('Das gewählte Ziel-Koordinatenbezugssystem ist ungültig.')
            )

        if target_crs.isGeographic():
            feedback.pushWarning(
                self.tr(
                    'Warnung: Das gewählte Ziel-KBS ist geografisch (Grad). '
                    'Für Meter-Angaben sollte ein projiziertes KBS (z. B. EPSG:31287) verwendet werden.'
                )
            )

        edgecat_field = self.parameterAsString(parameters, self.EDGECAT_FIELD, context)
        matrix_values = self.parameterAsMatrix(parameters, self.CATEGORY_BUFFERS, context)
        default_buffer = self.parameterAsDouble(parameters, self.DEFAULT_BUFFER, context)
        cap_idx = self.parameterAsEnum(parameters, self.END_CAP_STYLE, context)
        segments = self.parameterAsInt(parameters, self.SEGMENTS, context)
        cap_style = CAP_STYLES[cap_idx]
        cap_label = self.CAP_STYLE_LABELS[cap_idx]
        log_path = self.parameterAsFileOutput(parameters, self.PARAM_LOG, context)

        custom_buffers = {}
        for i in range(0, len(matrix_values) - 1, 2):
            cat_key = str(matrix_values[i]).strip()
            if cat_key == '':
                continue
            try:
                dist_val = float(matrix_values[i + 1])
            except (TypeError, ValueError):
                raise QgsProcessingException(
                    self.tr(f"Ungültige Bufferbreite für EDGECAT '{cat_key}': {matrix_values[i + 1]}")
                )
            custom_buffers[cat_key] = dist_val

        source_fields = source.fields()
        edgecat_src_idx = source_fields.lookupField(edgecat_field)
        if edgecat_src_idx == -1:
            raise QgsProcessingException(
                self.tr(f"Das Feld '{edgecat_field}' wurde im Eingabelayer nicht gefunden.")
            )

        out_fields = QgsFields()
        field_mapping = []
        for target_name in self.KEEP_ATTRIBUTES:
            src_idx = source_fields.lookupField(target_name)
            if src_idx != -1:
                new_field = QgsField(source_fields.field(src_idx))
                new_field.setName(target_name)
                out_fields.append(new_field)
                field_mapping.append(src_idx)
            else:
                feedback.pushWarning(
                    self.tr(f"Feld '{target_name}' fehlt im Eingabelayer und wird leer angelegt.")
                )
                out_fields.append(QgsField(target_name, QVariant.String))
                field_mapping.append(-1)

        (sink, dest_id) = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            out_fields,
            POLYGON_WKB,
            target_crs,
        )
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))

        report_data = {
            'start_time': start_dt.strftime('%Y-%m-%d %H:%M:%S'),
            'end_time': '',
            'duration_sec': 0.0,
            'input_info': self._describe_source_param(self.INPUT, parameters, context, source),
            'brunnel_info': self._describe_source_param(
                self.BRUNNEL_INPUT, parameters, context, brunnel_source
            ),
            'area_info': self._describe_source_param(self.AREA, parameters, context, area_source),
            'target_crs': f'{target_crs.authid()} ({target_crs.description()})',
            'edgecat_field': edgecat_field,
            'end_cap_label': cap_label,
            'segments': segments,
            'default_buffer': default_buffer,
            'custom_buffers': custom_buffers,
            'output_gpkg': str(dest_id),
            'found_edgecats': [],
            'selected_roads': 0,
            'count_custom': 0,
            'count_default': 0,
            'count_skipped': 0,
            'brunnel_processed': 0,
            'dissolved_groups': 0,
            'singlepolygon_count': 0,
        }

        # =====================================================================
        # SCHRITT 1: Straßenabschnitte & EDGECAT-Kategorien im Gebiet selektieren
        # =====================================================================
        feedback.pushInfo(
            self.tr('Schritt 1/4: Selektiere GIP-Straßenabschnitte im gewählten Gebiet (Bundesland/Gemeinde)...')
        )

        area_geoms = []
        for area_feat in area_source.getFeatures():
            if feedback.isCanceled():
                return {self.OUTPUT: dest_id, self.PARAM_LOG: log_path}
            g = area_feat.geometry()
            if g is not None and not g.isNull() and not g.isEmpty():
                area_geoms.append(QgsGeometry(g))

        if not area_geoms:
            raise QgsProcessingException(
                self.tr('Das gewählte Gebiet enthält keine gültigen Polygongeometrien.')
            )

        area_geom = area_geoms[0] if len(area_geoms) == 1 else QgsGeometry.unaryUnion(area_geoms)
        if area_geom is None or area_geom.isEmpty():
            raise QgsProcessingException(
                self.tr('Die Geometrie des Untersuchungsgebiets konnte nicht vereinigt werden.')
            )

        source_crs = source.sourceCrs()
        area_crs = area_source.sourceCrs()
        if source_crs.isValid() and area_crs.isValid() and source_crs != area_crs:
            area_to_src = QgsCoordinateTransform(
                area_crs, source_crs, context.transformContext()
            )
            try:
                area_geom.transform(area_to_src)
            except QgsCsException as exc:
                raise QgsProcessingException(
                    self.tr(f'Gebietspolygon konnte nicht in das KBS des GIP-Layers transformiert werden: {exc}')
                )

        area_engine = QgsGeometry.createGeometryEngine(area_geom.constGet())
        area_engine.prepareGeometry()

        needed_indices = sorted(
            {idx for idx in [edgecat_src_idx] + field_mapping if idx != -1}
        )
        spatial_request = QgsFeatureRequest()
        spatial_request.setFilterRect(area_geom.boundingBox())
        spatial_request.setSubsetOfAttributes(needed_indices)

        selected_features = []
        found_edgecats = set()

        for feat in source.getFeatures(spatial_request):
            if feedback.isCanceled():
                return {self.OUTPUT: dest_id, self.PARAM_LOG: log_path}

            geom = feat.geometry()
            if geom is None or geom.isNull() or geom.isEmpty():
                continue

            if area_engine.intersects(geom.constGet()):
                selected_features.append(feat)
                raw_cat = feat[edgecat_src_idx]
                if raw_cat is not None and not (hasattr(raw_cat, 'isNull') and raw_cat.isNull()):
                    cat_str = str(raw_cat).strip()
                    if cat_str:
                        found_edgecats.add(cat_str)

        feedback.setProgress(20)
        sorted_found_cats = sorted(found_edgecats, key=_sort_cat_key)
        report_data['found_edgecats'] = sorted_found_cats
        report_data['selected_roads'] = len(selected_features)

        feedback.pushInfo(
            self.tr(
                f'Schritt 1 abgeschlossen: {len(selected_features)} Straßenabschnitte im Gebiet selektiert '
                f'(vorkommende EDGECAT: {", ".join(sorted_found_cats) if sorted_found_cats else "keine"}).'
            )
        )

        if not selected_features:
            feedback.pushWarning(
                self.tr('Im gewählten Untersuchungsgebiet wurden keine GIP-Straßen gefunden.')
            )
            end_dt = datetime.now()
            report_data['end_time'] = end_dt.strftime('%Y-%m-%d %H:%M:%S')
            report_data['duration_sec'] = (end_dt - start_dt).total_seconds()
            self._write_parameter_report(log_path, report_data)
            feedback.pushInfo(self.tr(f'Parameter-Dokumentation gespeichert: {log_path}'))
            return {self.OUTPUT: dest_id, self.PARAM_LOG: log_path}

        # =====================================================================
        # SCHRITT 2: Selektierte Straßen in Ziel-KBS projizieren & puffern
        # =====================================================================
        needs_reprojection = source_crs.isValid() and source_crs != target_crs
        transform = None
        if needs_reprojection:
            transform = QgsCoordinateTransform(
                source_crs, target_crs, context.transformContext()
            )
            feedback.pushInfo(
                self.tr(
                    f'Schritt 2/4: Reprojiziere {len(selected_features)} selektierte Straßen von '
                    f'{source_crs.authid()} nach {target_crs.authid()} und puffere...'
                )
            )
        else:
            feedback.pushInfo(
                self.tr(
                    f'Schritt 2/4: Puffere {len(selected_features)} selektierte Straßen in {target_crs.authid()}...'
                )
            )

        feedback.pushInfo(
            self.tr(f'Individuelle EDGECAT-Regeln ({len(custom_buffers)}): {custom_buffers}')
        )
        feedback.pushInfo(
            self.tr(f'Standard-Bufferbreite für übrige EDGECAT: {default_buffer}')
        )

        total_selected = len(selected_features)
        count_custom = 0
        count_default = 0
        count_skipped = 0

        grouped_geoms = {}
        grouped_attrs = {}

        road_index = QgsSpatialIndex()
        road_records = {}
        roads_extent_target = QgsRectangle()
        roads_extent_target.setMinimal()
        max_used_buffer = default_buffer

        for current, feat in enumerate(selected_features):
            if feedback.isCanceled():
                return {self.OUTPUT: dest_id, self.PARAM_LOG: log_path}

            geom = QgsGeometry(feat.geometry())
            if needs_reprojection and transform is not None:
                try:
                    res = geom.transform(transform)
                    if int(res) != 0 or geom.isEmpty():
                        count_skipped += 1
                        continue
                except QgsCsException as exc:
                    feedback.pushWarning(
                        self.tr(f'Feature {feat.id()} konnte nicht reprojiziert werden: {exc}')
                    )
                    count_skipped += 1
                    continue

            raw_cat = feat[edgecat_src_idx]
            if raw_cat is None or (hasattr(raw_cat, 'isNull') and raw_cat.isNull()):
                cat_key = ''
            else:
                cat_key = str(raw_cat).strip()

            if cat_key in custom_buffers:
                dist = custom_buffers[cat_key]
                count_custom += 1
            else:
                dist = default_buffer
                count_default += 1

            if dist > max_used_buffer:
                max_used_buffer = dist

            rec_id = current + 1
            road_records[rec_id] = (QgsGeometry(geom), cat_key, dist)
            idx_feat = QgsFeature(rec_id)
            idx_feat.setGeometry(geom)
            road_index.addFeature(idx_feat)
            roads_extent_target.combineExtentWith(geom.boundingBox())

            buffered_geom = geom.buffer(dist, segments, cap_style, JOIN_ROUND, 2.0)
            if buffered_geom is None or buffered_geom.isEmpty():
                count_skipped += 1
                continue

            grouped_geoms.setdefault(cat_key, []).append(buffered_geom)

            row_attrs = [feat[idx] if idx != -1 else None for idx in field_mapping]
            if cat_key not in grouped_attrs:
                grouped_attrs[cat_key] = row_attrs
            else:
                existing = grouped_attrs[cat_key]
                for col_i, val in enumerate(row_attrs):
                    if existing[col_i] is None and val is not None:
                        existing[col_i] = val

            feedback.setProgress(20 + int((current + 1) / total_selected * 35))

        report_data['count_custom'] = count_custom
        report_data['count_default'] = count_default
        report_data['count_skipped'] = count_skipped

        feedback.pushInfo(
            self.tr(
                f'Schritt 2 abgeschlossen: {count_custom} Abschnitte mit individueller EDGECAT-Breite, '
                f'{count_default} Abschnitte mit Standard-Breite gepuffert '
                f'({count_skipped} übersprungen).'
            )
        )

        # =====================================================================
        # SCHRITT 3: Polygone gleicher EDGECAT vereinigen (Dissolve)
        # =====================================================================
        sorted_groups = sorted(grouped_geoms.keys(), key=_sort_cat_key)
        total_groups = len(sorted_groups)
        feedback.pushInfo(
            self.tr(
                f'Schritt 3/4: Vereinige (Dissolve) Pufferpolygone für {total_groups} EDGECAT-Kategorien...'
            )
        )

        dissolved_by_cat = {}
        for grp_idx, cat_key in enumerate(sorted_groups):
            if feedback.isCanceled():
                return {self.OUTPUT: dest_id, self.PARAM_LOG: log_path}

            geom_list = grouped_geoms[cat_key]
            if not geom_list:
                continue

            dissolved = (
                QgsGeometry(geom_list[0])
                if len(geom_list) == 1
                else QgsGeometry.unaryUnion(geom_list)
            )
            if dissolved is None or dissolved.isNull() or dissolved.isEmpty():
                continue

            if not dissolved.isGeosValid():
                dissolved = dissolved.makeValid()
                if dissolved is None or dissolved.isEmpty():
                    continue

            dissolved_by_cat[cat_key] = dissolved
            if total_groups > 0:
                feedback.setProgress(55 + int((grp_idx + 1) / total_groups * 15))

        # =====================================================================
        # SCHRITT 4: Brunnel-Datensatz projizieren, puffern (+5 m), Löcher
        #            ausstanzen und als SinglePolygon ins GeoPackage schreiben
        # =====================================================================
        brunnel_union = None
        brunnel_processed_count = 0

        if brunnel_source is not None and road_records:
            brunnel_crs = brunnel_source.sourceCrs()
            brunnel_needs_reproj = brunnel_crs.isValid() and brunnel_crs != target_crs
            brunnel_to_target = None
            target_to_brunnel = None

            if brunnel_needs_reproj:
                brunnel_to_target = QgsCoordinateTransform(
                    brunnel_crs, target_crs, context.transformContext()
                )
                target_to_brunnel = QgsCoordinateTransform(
                    target_crs, brunnel_crs, context.transformContext()
                )
                feedback.pushInfo(
                    self.tr(
                        f'Schritt 4/4: Reprojiziere Brunnel-Datensatz von {brunnel_crs.authid()} '
                        f'nach {target_crs.authid()} und berechne Aussparungen (+{self.BRUNNEL_EXTRA_BUFFER} m)...'
                    )
                )
            else:
                feedback.pushInfo(
                    self.tr(
                        f'Schritt 4/4: Verarbeite Brunnel-Datensatz in {target_crs.authid()} '
                        f'und berechne Aussparungen (+{self.BRUNNEL_EXTRA_BUFFER} m)...'
                    )
                )

            search_extent = QgsRectangle(roads_extent_target)
            search_extent.grow(max_used_buffer + self.BRUNNEL_EXTRA_BUFFER + 50.0)
            brunnel_request = QgsFeatureRequest()

            if brunnel_needs_reproj and target_to_brunnel is not None:
                try:
                    brunnel_filter_rect = target_to_brunnel.transformBoundingBox(search_extent)
                    brunnel_request.setFilterRect(brunnel_filter_rect)
                except QgsCsException:
                    pass
            else:
                brunnel_request.setFilterRect(search_extent)

            brunnel_edgecat_idx = brunnel_source.fields().lookupField(edgecat_field)
            if brunnel_edgecat_idx != -1:
                brunnel_request.setSubsetOfAttributes([brunnel_edgecat_idx])
            else:
                brunnel_request.setNoAttributes()

            brunnel_buffer_geoms = []
            for b_feat in brunnel_source.getFeatures(brunnel_request):
                if feedback.isCanceled():
                    return {self.OUTPUT: dest_id, self.PARAM_LOG: log_path}

                b_geom = QgsGeometry(b_feat.geometry())
                if b_geom.isNull() or b_geom.isEmpty():
                    continue

                if brunnel_needs_reproj and brunnel_to_target is not None:
                    try:
                        res = b_geom.transform(brunnel_to_target)
                        if int(res) != 0 or b_geom.isEmpty():
                            continue
                    except QgsCsException as exc:
                        feedback.pushWarning(
                            self.tr(f'Brunnel-Feature {b_feat.id()} konnte nicht reprojiziert werden: {exc}')
                        )
                        continue

                if not b_geom.boundingBox().intersects(search_extent):
                    continue

                b_fallback_cat = ''
                if brunnel_edgecat_idx != -1:
                    raw_b_cat = b_feat[brunnel_edgecat_idx]
                    if raw_b_cat is not None and not (hasattr(raw_b_cat, 'isNull') and raw_b_cat.isNull()):
                        b_fallback_cat = str(raw_b_cat).strip()

                base_dist = self._determine_brunnel_base_buffer(
                    b_geom,
                    b_fallback_cat,
                    road_index,
                    road_records,
                    custom_buffers,
                    default_buffer,
                )
                hole_dist = base_dist + self.BRUNNEL_EXTRA_BUFFER

                b_buf = b_geom.buffer(hole_dist, segments, cap_style, JOIN_ROUND, 2.0)
                if b_buf is not None and not b_buf.isEmpty():
                    brunnel_buffer_geoms.append(b_buf)
                    brunnel_processed_count += 1

            if brunnel_buffer_geoms:
                brunnel_union = (
                    brunnel_buffer_geoms[0]
                    if len(brunnel_buffer_geoms) == 1
                    else QgsGeometry.unaryUnion(brunnel_buffer_geoms)
                )
                if brunnel_union is not None and not brunnel_union.isEmpty():
                    if not brunnel_union.isGeosValid():
                        brunnel_union = brunnel_union.makeValid()

            feedback.pushInfo(
                self.tr(
                    f'Brunnel-Aussparungen berechnet: {brunnel_processed_count} Brunnel-Linestrings '
                    f'mit jeweils Straßen-Bufferbreite + {self.BRUNNEL_EXTRA_BUFFER} m gepuffert.'
                )
            )
        else:
            feedback.pushInfo(
                self.tr('Schritt 4/4: Kein Brunnel-Layer angegeben – konvertiere direkt in SinglePolygon...')
            )

        feedback.setProgress(85)

        singlepolygon_count = 0
        final_keys = sorted(dissolved_by_cat.keys(), key=_sort_cat_key)

        for grp_idx, cat_key in enumerate(final_keys):
            if feedback.isCanceled():
                break

            result_geom = dissolved_by_cat[cat_key]

            if brunnel_union is not None and not brunnel_union.isEmpty():
                if result_geom.intersects(brunnel_union):
                    diff_geom = result_geom.difference(brunnel_union)
                    if diff_geom is None or diff_geom.isNull() or diff_geom.isEmpty():
                        continue
                    if not diff_geom.isGeosValid():
                        diff_geom = diff_geom.makeValid()
                        if diff_geom is None or diff_geom.isEmpty():
                            continue
                    result_geom = diff_geom

            parts = result_geom.asGeometryCollection()
            if not parts:
                parts = [result_geom]

            attrs = grouped_attrs[cat_key]

            for part in parts:
                if part is None or part.isNull() or part.isEmpty():
                    continue
                if part.type() != POLYGON_GEOM_TYPE:
                    continue

                single_geom = QgsGeometry(part)
                if single_geom.isMultipart():
                    single_geom.convertToSingleType()

                if (
                    single_geom.isEmpty()
                    or QgsWkbTypes.flatType(single_geom.wkbType()) != QgsWkbTypes.Polygon
                ):
                    continue

                out_feat = QgsFeature(out_fields)
                out_feat.setGeometry(single_geom)
                out_feat.setAttributes(attrs)
                sink.addFeature(out_feat, QgsFeatureSink.FastInsert)
                singlepolygon_count += 1

            if final_keys:
                feedback.setProgress(85 + int((grp_idx + 1) / len(final_keys) * 15))

        end_dt = datetime.now()
        report_data['end_time'] = end_dt.strftime('%Y-%m-%d %H:%M:%S')
        report_data['duration_sec'] = (end_dt - start_dt).total_seconds()
        report_data['brunnel_processed'] = brunnel_processed_count
        report_data['dissolved_groups'] = len(final_keys)
        report_data['singlepolygon_count'] = singlepolygon_count

        self._write_parameter_report(log_path, report_data)

        feedback.pushInfo(
            self.tr(
                f'Abgeschlossen ({target_crs.authid()}): {len(final_keys)} EDGECAT-Kategorien vereinigt, '
                f'{brunnel_processed_count} Brunnel-Abschnitte ausgestanzt und als '
                f'{singlepolygon_count} SinglePolygon-Objekte im GeoPackage gespeichert.'
            )
        )
        feedback.pushInfo(self.tr(f'Parameter-Dokumentation gespeichert: {log_path}'))

        return {self.OUTPUT: dest_id, self.PARAM_LOG: log_path}