import os
import re
from qgis.PyQt.QtCore import QCoreApplication
from qgis.core import (
  QgsProcessing,
  QgsProcessingAlgorithm,
  QgsProcessingContext,
  QgsProcessingParameterFeatureSource,
  QgsProcessingParameterNumber,
  QgsProcessingParameterBoolean,
  QgsProcessingParameterField,
  QgsProcessingParameterFolderDestination,
  QgsProcessingParameterVectorDestination,
  QgsProcessingException,
  QgsVectorLayer,
  QgsFeature
)
import processing

class SettlementEnvelopeChunkedAlgorithm(QgsProcessingAlgorithm):
  INPUT = 'INPUT'
  FUZZY_AREA = 'FUZZY_AREA'
  POS_BUFFER = 'POS_BUFFER'
  NEG_BUFFER = 'NEG_BUFFER'
  MMU_AREA = 'MMU_AREA'
  SPLIT_BY_REGION = 'SPLIT_BY_REGION'
  REGION_LAYER = 'REGION_LAYER'
  REGION_FIELD = 'REGION_FIELD'
  CHUNK_FOLDER = 'CHUNK_FOLDER'
  OUTPUT = 'OUTPUT'
  OUTPUT_PV = 'OUTPUT_PV'

  def tr(self, string):
    return QCoreApplication.translate('Processing', string)

  def createInstance(self):
    return SettlementEnvelopeChunkedAlgorithm()

  def name(self):
    return 'siedlungsumhuellende_chunked'

  def displayName(self):
    return self.tr('Siedlungsumhüllende & Freiflächen-PV (Batch 100k + Regionen)')

  def group(self):
    return self.tr('Siedlungsanalyse')

  def groupId(self):
    return 'siedlungsanalyse'

  def shortHelpString(self):
    return self.tr(
      '<h3>Berechnung der Siedlungsumhüllenden & Freiflächen-PV-Anlagen (Batch 100k)</h3>'
      '<p>Dieses Werkzeug verarbeitet große Polygon-Datensätze speicherschonend in Paketen zu je <b>100.000 Objekten</b>.</p>'
      '<h4>1. Strang A: Siedlungsumhüllende (OGD_FI_agg = 210 OR 220)</h4>'
      '<ol>'
      '<li><b>Selektion & Partitionierung:</b> Filterung der Klassen 210 und 220 und Aufteilung in 100.000er Blöcke (ohne fid-Konflikte).</li>'
      '<li><b>Fuzzy-Filter:</b> Löscht Kleinstsplitter unterhalb des Schwellenwerts (Standard: 100 m²) vor dem Puffern.</li>'
      '<li><b>Positiver Buffer (+15 m) & Dissolve:</b> Überbrückt Zwischenräume (Gärten, Straßen) und verschmilzt benachbarte Objekte.</li>'
      '<li><b>Negativer Buffer (-12 m):</b> Führt den äußeren Siedlungsrand wieder an die Bebauungsgrenze zurück.</li>'
      '<li><b>Singleparts & Löcher füllen:</b> Zerlegt Multipolygone in Einzelpolygone und schließt sämtliche Innenringe restlos.</li>'
      '<li><b>Flächenberechnung & MMU-Filter:</b> Berechnet das Feld <i>Area</i> und entfernt Polygone unterhalb der Minimum Mapping Unit (Standard: 500 m²).</li>'
      '<li><b>Ausgabe:</b> Speichert jeden Teil als <i>Siedlungsumhuellende_Teil_XXX.gpkg</i> und führt alle Teile zum Gesamtdatensatz <b>Siedlungsumhüllende</b> zusammen.</li>'
      '</ol>'
      '<h4>2. Strang B: Freiflächen-PV-Anlagen (OGD_FI = 511)</h4>'
      '<p>Extrahiert alle Polygone mit <b>OGD_FI = 511</b>, führt die Geometriebereinigung sowie Flächenberechnung (<i>Area</i>) durch und gibt den Layer <b>Freiflächen-PV-Anlagen</b> aus. Für diese Flächen gelten weder Fuzzy- noch MMU-Schwellenwerte.</p>'
      '<h4>3. Optionale regionale Aufteilung (Bundesländer / Gemeinden)</h4>'
      '<p>Wird die Option <b>Datensatz für bestimmte Gebiete/Regionen ausgeben</b> aktiviert, schneidet der Algorithmus sowohl die <b>Siedlungsumhüllende</b> als auch die <b>Freiflächen-PV-Anlagen</b> anhand des angegebenen Regionen-Layers zu und gibt pro Region jeweils beide Layer aus: <b>Siedlungsumhüllende_[Regionsname]</b> und <b>Freiflächen-PV-Anlagen_[Regionsname]</b>.</p>'
    )

  def initAlgorithm(self, config=None):
    self.addParameter(QgsProcessingParameterFeatureSource(self.INPUT, self.tr('Eingabelayer (Polygone mit OGD_FI_agg und OGD_FI)'), [QgsProcessing.TypeVectorPolygon]))
    self.addParameter(QgsProcessingParameterNumber(self.FUZZY_AREA, self.tr('Schwellenwert Fuzzy-Polygone in m2 (nur Siedlung)'), type=QgsProcessingParameterNumber.Double, defaultValue=100.0, minValue=0.0))
    self.addParameter(QgsProcessingParameterNumber(self.POS_BUFFER, self.tr('Positiver Buffer in Metern'), type=QgsProcessingParameterNumber.Double, defaultValue=15.0, minValue=0.0))
    self.addParameter(QgsProcessingParameterNumber(self.NEG_BUFFER, self.tr('Negativer Buffer in Metern'), type=QgsProcessingParameterNumber.Double, defaultValue=-12.0))
    self.addParameter(QgsProcessingParameterNumber(self.MMU_AREA, self.tr('Minimum Mapping Unit (MMU) in m2 (nur Siedlung)'), type=QgsProcessingParameterNumber.Double, defaultValue=500.0, minValue=0.0))
    self.addParameter(QgsProcessingParameterBoolean(self.SPLIT_BY_REGION, self.tr('Datensatz für bestimmte Gebiete/Regionen (Bundesländer/Gemeinden) ausgeben'), defaultValue=False))
    self.addParameter(QgsProcessingParameterFeatureSource(self.REGION_LAYER, self.tr('Datensatz mit Regionen (z. B. Bundesländer / Gemeinden)'), [QgsProcessing.TypeVectorPolygon], optional=True))
    self.addParameter(QgsProcessingParameterField(self.REGION_FIELD, self.tr('Feld mit den Regionsnamen'), parentLayerParameterName=self.REGION_LAYER, type=QgsProcessingParameterField.Any, optional=True))
    self.addParameter(QgsProcessingParameterFolderDestination(self.CHUNK_FOLDER, self.tr('Ausgabeordner fuer Teildatensaetze & Regions-Layer')))
    self.addParameter(QgsProcessingParameterVectorDestination(self.OUTPUT, self.tr('Siedlungsumhüllende')))
    self.addParameter(QgsProcessingParameterVectorDestination(self.OUTPUT_PV, self.tr('Freiflächen-PV-Anlagen')))

  def processAlgorithm(self, parameters, context, feedback):
    source = self.parameterAsSource(parameters, self.INPUT, context)
    if source is None:
      raise QgsProcessingException(self.invalidSourceError(parameters, self.INPUT))
    fuzzy_area = self.parameterAsDouble(parameters, self.FUZZY_AREA, context)
    pos_buffer = self.parameterAsDouble(parameters, self.POS_BUFFER, context)
    neg_buffer_raw = self.parameterAsDouble(parameters, self.NEG_BUFFER, context)
    neg_buffer = -abs(neg_buffer_raw) if neg_buffer_raw != 0 else 0.0
    mmu_area = self.parameterAsDouble(parameters, self.MMU_AREA, context)
    split_by_region = self.parameterAsBool(parameters, self.SPLIT_BY_REGION, context)
    chunk_folder = self.parameterAsString(parameters, self.CHUNK_FOLDER, context)
    if not os.path.exists(chunk_folder):
      os.makedirs(chunk_folder, exist_ok=True)

    region_source = None
    region_field = None
    if split_by_region:
      region_source = self.parameterAsSource(parameters, self.REGION_LAYER, context)
      region_field = self.parameterAsString(parameters, self.REGION_FIELD, context)
      if region_source is None or not region_field:
        raise QgsProcessingException('Bitte einen Regionen-Datensatz UND ein Feld mit den Regionsnamen angeben, wenn die regionale Ausgabe aktiviert ist!')

    crs = source.sourceCrs()
    chunk_size = 100000

    # --- TEIL A: SIEDLUNGSUMHUELLENDE (OGD_FI_agg = 210 OR 220) ---
    feedback.pushInfo('=== TEIL 1: Selektiere Siedlungskoerper (OGD_FI_agg = 210 OR OGD_FI_agg = 220) ===')
    if source.fields().indexFromName('OGD_FI_agg') == -1:
      raise QgsProcessingException('Das Feld OGD_FI_agg wurde im Eingabelayer nicht gefunden!')
    extracted = processing.run('native:extractbyexpression', {'INPUT': parameters[self.INPUT], 'EXPRESSION': '"OGD_FI_agg" = 210 OR "OGD_FI_agg" = 220', 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    extracted_layer = context.getMapLayer(extracted) if isinstance(extracted, str) else extracted
    total_features = extracted_layer.featureCount()
    feedback.pushInfo(f'Gefundene Siedlungskoerper insgesamt: {total_features}')
    if total_features == 0:
      raise QgsProcessingException('Keine Objekte mit OGD_FI_agg = 210 oder 220 gefunden.')
    chunk_outputs = []
    chunk_index = 1
    current_geoms = []
    for feat in extracted_layer.getFeatures():
      if feedback.isCanceled():
        break
      if feat.hasGeometry():
        current_geoms.append(feat.geometry())
      if len(current_geoms) == chunk_size:
        out_path = self._process_single_chunk(current_geoms, chunk_index, crs, fuzzy_area, pos_buffer, neg_buffer, mmu_area, chunk_folder, context, feedback)
        if out_path:
          chunk_outputs.append(out_path)
        current_geoms = []
        chunk_index += 1
    if len(current_geoms) > 0 and not feedback.isCanceled():
      out_path = self._process_single_chunk(current_geoms, chunk_index, crs, fuzzy_area, pos_buffer, neg_buffer, mmu_area, chunk_folder, context, feedback)
      if out_path:
        chunk_outputs.append(out_path)
    if not chunk_outputs:
      raise QgsProcessingException('Nach der Filterung blieben keine Siedlungspolygone uebrig.')
    feedback.pushInfo('Erstelle Gesamtdatensatz Siedlungsumhüllende...')
    merged = processing.run('native:mergevectorlayers', {'LAYERS': chunk_outputs, 'CRS': crs, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    dissolved_total = processing.run('native:dissolve', {'INPUT': merged, 'FIELD': [], 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    single_total = processing.run('native:multiparttosingleparts', {'INPUT': dissolved_total, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    cleaned_total = processing.run('native:deletecolumn', {'INPUT': single_total, 'COLUMN': ['fid', 'layer', 'path', 'Area'], 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    final_total = processing.run('qgis:fieldcalculator', {'INPUT': cleaned_total, 'FIELD_NAME': 'Area', 'FIELD_TYPE': 0, 'FIELD_LENGTH': 20, 'FIELD_PRECISION': 2, 'FORMULA': '$area', 'OUTPUT': parameters[self.OUTPUT]}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    if final_total in context.layersToLoadOnCompletion():
      context.layersToLoadOnCompletion()[final_total].name = 'Siedlungsumhüllende'

    # --- TEIL B: FREIFLAECHEN-PV-ANLAGEN (OGD_FI = 511, ohne MMU) ---
    feedback.pushInfo('=== TEIL 2: Selektiere Freiflächen-PV-Anlagen (OGD_FI = 511) ===')
    if source.fields().indexFromName('OGD_FI') == -1:
      raise QgsProcessingException('Das Feld OGD_FI wurde im Eingabelayer nicht gefunden!')
    extracted_pv = processing.run('native:extractbyexpression', {'INPUT': parameters[self.INPUT], 'EXPRESSION': '"OGD_FI" = 511', 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    extracted_pv_layer = context.getMapLayer(extracted_pv) if isinstance(extracted_pv, str) else extracted_pv
    total_pv = extracted_pv_layer.featureCount()
    feedback.pushInfo(f'Gefundene Freiflächen-PV-Polygone insgesamt: {total_pv}')
    final_pv = None
    pv_base_for_regions = None
    if total_pv > 0:
      pv_chunks = []
      pv_idx = 1
      pv_geoms = []
      for feat in extracted_pv_layer.getFeatures():
        if feedback.isCanceled():
          break
        if feat.hasGeometry():
          pv_geoms.append(feat.geometry())
        if len(pv_geoms) == chunk_size:
          pv_part = self._process_pv_chunk(pv_geoms, pv_idx, crs, pos_buffer, neg_buffer, context, feedback)
          if pv_part:
            pv_chunks.append(pv_part)
          pv_geoms = []
          pv_idx += 1
      if len(pv_geoms) > 0 and not feedback.isCanceled():
        pv_part = self._process_pv_chunk(pv_geoms, pv_idx, crs, pos_buffer, neg_buffer, context, feedback)
        if pv_part:
          pv_chunks.append(pv_part)
      if len(pv_chunks) == 1:
        pv_base = pv_chunks[0]
      else:
        pv_merged = processing.run('native:mergevectorlayers', {'LAYERS': pv_chunks, 'CRS': crs, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
        pv_diss = processing.run('native:dissolve', {'INPUT': pv_merged, 'FIELD': [], 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
        pv_single = processing.run('native:multiparttosingleparts', {'INPUT': pv_diss, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
        pv_base = processing.run('native:deletecolumn', {'INPUT': pv_single, 'COLUMN': ['fid', 'layer', 'path', 'Area'], 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
      pv_base_for_regions = pv_base
      final_pv = processing.run('qgis:fieldcalculator', {'INPUT': pv_base, 'FIELD_NAME': 'Area', 'FIELD_TYPE': 0, 'FIELD_LENGTH': 20, 'FIELD_PRECISION': 2, 'FORMULA': '$area', 'OUTPUT': parameters[self.OUTPUT_PV]}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    else:
      feedback.pushInfo('Keine Polygone mit OGD_FI = 511 gefunden. Erzeuge leeren Layer Freiflächen-PV-Anlagen...')
      empty_pv = QgsVectorLayer(f'Polygon?crs={crs.authid()}', 'pv_empty', 'memory')
      pv_base_for_regions = empty_pv
      final_pv = processing.run('qgis:fieldcalculator', {'INPUT': empty_pv, 'FIELD_NAME': 'Area', 'FIELD_TYPE': 0, 'FIELD_LENGTH': 20, 'FIELD_PRECISION': 2, 'FORMULA': '$area', 'OUTPUT': parameters[self.OUTPUT_PV]}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    if final_pv in context.layersToLoadOnCompletion():
      context.layersToLoadOnCompletion()[final_pv].name = 'Freiflächen-PV-Anlagen'

    # --- TEIL C: OPTIONALE AUFTEILUNG NACH REGIONEN (SIEDLUNG & PV) ---
    if split_by_region and not feedback.isCanceled():
      feedback.pushInfo('=== TEIL 3: Starte Aufteilung nach Regionen (Siedlungsumhüllende & Freiflächen-PV-Anlagen) ===')
      self._export_by_regions(cleaned_total, pv_base_for_regions, parameters[self.REGION_LAYER], region_source, region_field, crs, chunk_folder, context, feedback)

    return {self.OUTPUT: final_total, self.OUTPUT_PV: final_pv, self.CHUNK_FOLDER: chunk_folder}

  def _export_by_regions(self, total_settlement_layer, total_pv_layer, region_param, region_source, region_field, target_crs, chunk_folder, context, feedback):
    if region_source.sourceCrs() != target_crs:
      feedback.pushInfo('Transformiere Regionen-Layer in das Koordinatensystem des Eingabelayers...')
      region_layer = processing.run('native:reprojectlayer', {'INPUT': region_param, 'TARGET_CRS': target_crs, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    else:
      region_layer = region_param

    # Räumliche Indizes auf beiden Gesamtdatensätzen erstellen fuer schnelles Clipping
    processing.run('native:createspatialindex', {'INPUT': total_settlement_layer}, context=context, feedback=feedback, is_child_algorithm=True)
    if total_pv_layer is not None:
      processing.run('native:createspatialindex', {'INPUT': total_pv_layer}, context=context, feedback=feedback, is_child_algorithm=True)

    region_names = set()
    for r_feat in region_source.getFeatures():
      val = r_feat[region_field]
      if val is not None and str(val).strip() != '':
        region_names.add(str(val).strip())

    sorted_regions = sorted(list(region_names))
    feedback.pushInfo(f'Gefundene Regionen ({len(sorted_regions)}): {", ".join(sorted_regions)}')

    for reg_name in sorted_regions:
      if feedback.isCanceled():
        break
      safe_FileName = re.sub(r'[\\/*?:"<>|]', '_', reg_name)
      escaped_val = reg_name.replace("'", "''")
      expr = f'"{region_field}" = \'{escaped_val}\''

      reg_sub = processing.run('native:extractbyexpression', {'INPUT': region_layer, 'EXPRESSION': expr, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']

      # 1. Siedlungsumhüllende_Regionsname ausschneiden und ausgeben
      clipped_sied = processing.run('native:clip', {'INPUT': total_settlement_layer, 'OVERLAY': reg_sub, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
      single_sied = processing.run('native:multiparttosingleparts', {'INPUT': clipped_sied, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
      sied_filename = f'Siedlungsumhuellende_{safe_FileName}.gpkg'
      sied_filepath = os.path.join(chunk_folder, sied_filename)
      if os.path.exists(sied_filepath):
        os.remove(sied_filepath)
      sied_display_name = f'Siedlungsumhüllende_{reg_name}'
      feedback.pushInfo(f'Erzeuge regionalen Siedlungs-Layer: {sied_display_name} ...')
      processing.run('qgis:fieldcalculator', {'INPUT': single_sied, 'FIELD_NAME': 'Area', 'FIELD_TYPE': 0, 'FIELD_LENGTH': 20, 'FIELD_PRECISION': 2, 'FORMULA': '$area', 'OUTPUT': sied_filepath}, context=context, feedback=feedback, is_child_algorithm=True)
      context.addLayerToLoadOnCompletion(sied_filepath, QgsProcessingContext.LayerDetails(sied_display_name, context.project(), sied_display_name))

      # 2. Freiflächen-PV-Anlagen_Regionsname ausschneiden und ausgeben
      if total_pv_layer is not None:
        clipped_pv = processing.run('native:clip', {'INPUT': total_pv_layer, 'OVERLAY': reg_sub, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
        single_pv = processing.run('native:multiparttosingleparts', {'INPUT': clipped_pv, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
        pv_filename = f'Freiflaechen_PV_Anlagen_{safe_FileName}.gpkg'
        pv_filepath = os.path.join(chunk_folder, pv_filename)
        if os.path.exists(pv_filepath):
          os.remove(pv_filepath)
        pv_display_name = f'Freiflächen-PV-Anlagen_{reg_name}'
        feedback.pushInfo(f'Erzeuge regionalen PV-Layer: {pv_display_name} ...')
        processing.run('qgis:fieldcalculator', {'INPUT': single_pv, 'FIELD_NAME': 'Area', 'FIELD_TYPE': 0, 'FIELD_LENGTH': 20, 'FIELD_PRECISION': 2, 'FORMULA': '$area', 'OUTPUT': pv_filepath}, context=context, feedback=feedback, is_child_algorithm=True)
        context.addLayerToLoadOnCompletion(pv_filepath, QgsProcessingContext.LayerDetails(pv_display_name, context.project(), pv_display_name))

  def _process_single_chunk(self, geometries, chunk_idx, crs, fuzzy_area, pos_buffer, neg_buffer, mmu_area, chunk_folder, context, feedback):
    feedback.pushInfo(f'--- Starte Prozessierung fuer Siedlungs-Teildatensatz {chunk_idx} ({len(geometries)} Objekte) ---')
    mem_layer = QgsVectorLayer(f'Polygon?crs={crs.authid()}', f'chunk_{chunk_idx}', 'memory')
    pr = mem_layer.dataProvider()
    new_feats = []
    for g in geometries:
      f = QgsFeature()
      f.setGeometry(g)
      new_feats.append(f)
    pr.addFeatures(new_feats)
    mem_layer.updateExtents()
    no_fuzzy = processing.run('native:extractbyexpression', {'INPUT': mem_layer, 'EXPRESSION': f'$area >= {fuzzy_area}', 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    buffered_pos = processing.run('native:buffer', {'INPUT': no_fuzzy, 'DISTANCE': pos_buffer, 'SEGMENTS': 8, 'END_CAP_STYLE': 0, 'JOIN_STYLE': 0, 'MITER_LIMIT': 2, 'DISSOLVE': True, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    buffered_neg = processing.run('native:buffer', {'INPUT': buffered_pos, 'DISTANCE': neg_buffer, 'SEGMENTS': 8, 'END_CAP_STYLE': 0, 'JOIN_STYLE': 0, 'MITER_LIMIT': 2, 'DISSOLVE': False, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    singleparts = processing.run('native:multiparttosingleparts', {'INPUT': buffered_neg, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    no_holes = processing.run('native:deleteholes', {'INPUT': singleparts, 'MIN_AREA': 0.0, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    with_area = processing.run('qgis:fieldcalculator', {'INPUT': no_holes, 'FIELD_NAME': 'Area', 'FIELD_TYPE': 0, 'FIELD_LENGTH': 20, 'FIELD_PRECISION': 2, 'FORMULA': '$area', 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    chunk_filename = f'Siedlungsumhuellende_Teil_{chunk_idx:03d}.gpkg'
    chunk_filepath = os.path.join(chunk_folder, chunk_filename)
    if os.path.exists(chunk_filepath):
      os.remove(chunk_filepath)
    layer_name = f'Siedlungsumhuellende_Teil_{chunk_idx:03d}'
    processing.run('native:extractbyexpression', {'INPUT': with_area, 'EXPRESSION': f'"Area" >= {mmu_area}', 'OUTPUT': chunk_filepath}, context=context, feedback=feedback, is_child_algorithm=True)
    context.addLayerToLoadOnCompletion(chunk_filepath, QgsProcessingContext.LayerDetails(layer_name, context.project(), layer_name))
    return chunk_filepath

  def _process_pv_chunk(self, geometries, chunk_idx, crs, pos_buffer, neg_buffer, context, feedback):
    feedback.pushInfo(f'--- Starte Prozessierung fuer Freiflächen-PV Teil {chunk_idx} ({len(geometries)} Objekte, ohne MMU) ---')
    mem_layer = QgsVectorLayer(f'Polygon?crs={crs.authid()}', f'pv_chunk_{chunk_idx}', 'memory')
    pr = mem_layer.dataProvider()
    new_feats = []
    for g in geometries:
      f = QgsFeature()
      f.setGeometry(g)
      new_feats.append(f)
    pr.addFeatures(new_feats)
    mem_layer.updateExtents()
    buffered_pos = processing.run('native:buffer', {'INPUT': mem_layer, 'DISTANCE': pos_buffer, 'SEGMENTS': 8, 'END_CAP_STYLE': 0, 'JOIN_STYLE': 0, 'MITER_LIMIT': 2, 'DISSOLVE': True, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    buffered_neg = processing.run('native:buffer', {'INPUT': buffered_pos, 'DISTANCE': neg_buffer, 'SEGMENTS': 8, 'END_CAP_STYLE': 0, 'JOIN_STYLE': 0, 'MITER_LIMIT': 2, 'DISSOLVE': False, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    singleparts = processing.run('native:multiparttosingleparts', {'INPUT': buffered_neg, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    no_holes = processing.run('native:deleteholes', {'INPUT': singleparts, 'MIN_AREA': 0.0, 'OUTPUT': 'memory:'}, context=context, feedback=feedback, is_child_algorithm=True)['OUTPUT']
    return no_holes
