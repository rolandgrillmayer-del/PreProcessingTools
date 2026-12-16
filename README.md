# PreProcessingTools
Tools for Preprocessing Land-Cover and Land-Use Datasets for Ecological Resistance Modeling
* [Derive Settlement Envelope & Ground-Mounted PV (Batch 100k + Regions)](#settlement)
* [GIP-Straßenaufbereitung](#street)
* [RasterVectorObjectExtractor](#raster-vector-extractor)

***
<hr style="border: none; height: 4px; background-color: #333333;">
<a id="settlement"></a>
### QGIS Processing Toolbox: [Derive Settlement Envelope & Ground-Mounted PV (Batch 100k + Regions)](https://github.com/rolandgrillmayer-del/PreProcessingTools/blob/main/DeriveSettlementEnvelope_GroundMountedPV.py)

A high-performance PyQGIS Processing algorithm [DeriveSettlementEnvelope_GroundMountedPV.py](https://github.com/rolandgrillmayer-del/PreProcessingTools/blob/main/DeriveSettlementEnvelope_GroundMountedPV.py) (`QgsProcessingAlgorithm`) for the automated derivation of contiguous **settlement envelopes** (*Siedlungsumhüllende*) and the separate extraction of **ground-mounted photovoltaic (PV) installations** (*Freiflächen-PV-Anlagen*) from high-resolution land-use and landscape fragmentation datasets (e.g., Fragmentation Index datasets).

The tool is specifically engineered for nationwide large-scale datasets (hundreds of thousands to millions of polygons) and combines **C++ GEOS Prepared Geometries**, **database-side R-Tree spatial filtering**, and **memory-efficient 100,000-feature batch partitioning**.

---

#### Table of Contents

- [Key Features](#key-features)
- [Requirements](#requirements)
- [Installation in QGIS](#installation-in-qgis)
- [Parameters & Default Values](#parameters--default-values)
- [Methodological Workflow](#methodological-workflow)
- [Output Files & Layer Structure](#output-files--layer-structure)
- [Technical Performance Optimizations](#technical-performance-optimizations)

---

#### Key Features

1. **Real-Time Regional Pre-Selection (Federal States / Municipalities):**
   - Allows targeting one or more regions up front (via text input or selected map features).
   - Captures all settlement features and PV installations located inside the region **or intersecting the regional boundary** (`Intersects` predicate), without clipping cross-border features prior to buffering.
2. **Memory-Efficient 100,000-Feature Partitioning (Chunking):**
   - Automatically splits large feature sets into batches of **100,000 geometries** to prevent RAM overflows and GeoPackage primary key conflicts (`UNIQUE constraint failed: fid`).
3. **Dual-Track Geometry Processing:**
   - **Settlement Envelope (`OGD_FI_agg` = 210 or 220):** Removal of sliver polygons (fuzzy filter), morphological closing (positive/negative buffer), hole filling, and Minimum Mapping Unit (MMU) filtering.
   - **Ground-Mounted PV Installations (`OGD_FI` = 511):** Geometry aggregation and hole filling **without** fuzzy or MMU restrictions, ensuring every ground-mounted PV installation is preserved regardless of its area.

---

#### Requirements

- **QGIS:** Version `3.28 LTR` or newer (tested on `QGIS 3.44.8-Solothurn` with Python 3.12 / GDAL 3.12 / GEOS 3.14)
- **Input Data:** Vector polygon layer in a **metric Coordinate Reference System** (e.g., `EPSG:31287` MGI / Austria Lambert or `EPSG:3416` ETRS89 / Austria Lambert) containing the following attribute fields:
  - `OGD_FI_agg` (Aggregated land-use class for settlement features: `210`, `220`)
  - `OGD_FI` (Detailed class for ground-mounted PV installations: `511`)

---

#### Installation in QGIS

1. Download the script file `siedlungsumhuellende_chunked.py` from this repository.
2. Open QGIS and open the **Processing Toolbox** (`Ctrl + Alt + T`).
3. Click the **Python icon** in the toolbox toolbar $\rightarrow$ **Add Script to Toolbox...** and select `siedlungsumhuellende_chunked.py`.
4. The tool will then appear under **Siedlungsanalyse** $\rightarrow$ **Siedlungsumhüllende & Freiflächen-PV (High-Performance Regionen-Vorauswahl)**.

---

#### Parameters & Default Values

| Parameter (GUI Label) | Internal Key | Data Type | Default Value | Description |
| :--- | :--- | :--- | :--- | :--- |
| **Restrict calculation to specific regions** | `FILTER_BY_REGION` | `Boolean` | `True` | Enables regional pre-selection before geometry processing. If `False`, the entire input layer is processed. |
| **Region Layer (e.g., Federal States)** | `REGION_LAYER` | `FeatureSource` (Polygon) | *Optional* | Polygon layer containing administrative or custom boundaries. Supports QGIS's *"Selected features only"* option. |
| **Region Name Field** | `REGION_FIELD` | `Field` | *Optional* | Attribute column in the region layer containing unique region names (e.g., `BL_NAME`). |
| **Selected Region(s)** | `REGION_VALUES` | `String` | `""` *(empty)* | Comma-separated list of target regions (e.g., `Niederösterreich, Wien`). If left empty, all features (or all map-selected features) in the region layer are processed. |
| **Input Layer (Large Dataset)** | `INPUT` | `VectorLayer` (Polygon) | *Required* | Source polygon dataset containing the fields `OGD_FI_agg` and `OGD_FI`. |
| **Fuzzy Polygon Threshold in m² (Settlement only)** | `FUZZY_AREA` | `Double` | `100.0` | Removes sliver and micro-polygons prior to buffering (`$area < 100.0 m²`) to prevent isolated tiny objects from inflating into artificial settlement areas. |
| **Positive Buffer in Meters** | `POS_BUFFER` | `Double` | `15.0` | Expansion distance in meters. Bridges gaps (roads, gardens, yards) up to twice the buffer distance ($2 \times 15\text{ m} = 30\text{ m}$). |
| **Negative Buffer in Meters** | `NEG_BUFFER` | `Double` | `-12.0` | Erosion distance in meters. Pulls the outer boundary back toward the actual built-up edge after dissolving (leaving a 3 m margin at $+15\text{ m} / -12\text{ m}$). |
| **Minimum Mapping Unit (MMU) in m² (Settlement only)** | `MMU_AREA` | `Double` | `500.0` | Minimum area threshold for the final settlement envelope. Singlepart polygons below this value are discarded. |
| **Output Folder for Chunks & Regional Layers** | `CHUNK_FOLDER` | `FolderDestination` | `TEMPORARY_OUTPUT` | Target directory for numbered 100k intermediate chunks and regional GeoPackages (`Siedlungsumhuellende_<Region>.gpkg`, `Freiflaechen_PV_Anlagen_<Region>.gpkg`). |
| **Settlement Envelope (`Siedlungsumhüllende`)** | `OUTPUT` | `VectorDestination` | `TEMPORARY_OUTPUT` | Merged overall settlement envelope dataset across all processed regions. |
| **Ground-Mounted PV (`Freiflächen-PV-Anlagen`)** | `OUTPUT_PV` | `VectorDestination` | `TEMPORARY_OUTPUT` | Merged overall ground-mounted PV dataset (`OGD_FI = 511`) without MMU filtering. |

---

#### Methodological Workflow

##### Track A: Settlement Envelope (`"OGD_FI_agg" = 210 OR "OGD_FI_agg" = 220`)
1. **Spatial & Attribute Pre-Selection:** Queries features via Bounding-Box index (`setFilterRect`), attribute expression, and C++ `GEOS Prepared Geometry` (`intersects`), including all features intersecting the regional boundary.
2. **Batching (100k Chunks):** Groups up to 100,000 geometries into a clean memory layer (stripping legacy `fid` fields).
3. **Fuzzy Filtering:** Deletes micro-polygons with `$area < 100.0 m²` (`FUZZY_AREA`).
4. **Morphological Closing:**
   - **Expansion:** `native:buffer` at `+15.0 m` (`POS_BUFFER`) with `DISSOLVE = True`.
   - **Erosion:** `native:buffer` at `-12.0 m` (`NEG_BUFFER`) with `DISSOLVE = False`.
5. **Topological Cleanup:** Splits multipolygons into singleparts (`native:multiparttosingleparts`) and fills all interior rings/holes (`native:deleteholes` with `MIN_AREA = 0.0`).
6. **Area Calculation & MMU Filtering:** Computes the `Area` field ($m^2$) and removes all settlement polygons with `"Area" < 500.0 m²` (`MMU_AREA`).
7. **Output & Aggregation:** Writes each 100k chunk as a numbered GeoPackage and merges (`Merge` $\rightarrow$ `Dissolve` $\rightarrow$ `Singleparts`) them into the regional and overall datasets.

##### Track B: Ground-Mounted PV Installations (`"OGD_FI" = 511`)
- Extracts all polygons with `"OGD_FI" = 511` using the same high-performance spatial/attribute filter.
- Runs through positive/negative buffering, multipart-to-singlepart conversion, hole filling, and `Area` calculation.
- **Key Difference:** Neither the fuzzy filter nor the Minimum Mapping Unit (MMU) threshold is applied.

---

#### Output Files & Layer Structure

| Output Type | Filename in Output Folder | Layer Name in QGIS | Attribute Schema |
| :--- | :--- | :--- | :--- |
| **Overall Settlement Envelope** | User-defined / Temporary | `Siedlungsumhüllende` | `fid` (PK), `Area` (`Double`, $m^2$) |
| **Overall Ground-Mounted PV** | User-defined / Temporary | `Freiflächen-PV-Anlagen` | `fid` (PK), `Area` (`Double`, $m^2$) |
| **Regional Settlement** *(with region filter)* | `Siedlungsumhuellende_<Region>.gpkg` | `Siedlungsumhüllende_<Region>` | `fid` (PK), `Area` (`Double`, $m^2$) |
| **Regional PV** *(with region filter)* | `Freiflaechen_PV_Anlagen_<Region>.gpkg` | `Freiflächen-PV-Anlagen_<Region>` | `fid` (PK), `Area` (`Double`, $m^2$) |
| **100k Intermediate Chunks** | `Siedlungsumhuellende_[<Region>_]Teil_001.gpkg` | `Siedlungsumhuellende_[<Region>_]Teil_001` | `fid` (PK), `Area` (`Double`, $m^2$) |

---

#### Technical Performance Optimizations

- **Bypassing `native:extractbylocation`:** Standard "Extract by Location" duplicates all attributes and geometries in memory, causing severe bottlenecks on large datasets. Instead, this script uses `QgsFeatureRequest.setFilterRect()` (directly leveraging the GeoPackage SQLite R-Tree index), `setNoAttributes()` (minimizing I/O overhead), and `QgsGeometry.createGeometryEngine().prepareGeometry()` for C++-accelerated `intersects()` checks.
- **Preventing `fid` Conflicts:** Stripping inherited primary keys before `Multipart to Singleparts` reliably eliminates the SQLite `UNIQUE constraint failed: fid` error when writing to GeoPackages.


<a id="street"></a>

***
<a id="raster-vector-extractor"></a>
## QGIS Processing Toolbox: [RasterVectorObjectExtractor](https://github.com/rolandgrillmayer-del/PreProcessingTools/blob/main/RasterVectorObjectExtractor.py)

The [RasterVectorObjectExtractor.py](https://github.com/rolandgrillmayer-del/PreProcessingTools/blob/main/RasterVectorObjectExtractor.py) script that extracts all pixels matching a specific target value from a raster dataset, merges directly adjacent pixels into contiguous vector polygons, and filters out small sliver polygons using a minimum pixel count threshold.

---

#### Features

* **Value-Based Extraction:** Isolates pixels matching an exact numeric target value from a selected raster band.
* **Contiguous Polygons:** Merges directly adjacent pixels into unified polygons (supports both 4-connected orthogonal neighbors and 8-connected diagonal neighbors).
* **Sliver Polygon Filter:** Removes unwanted small polygons by enforcing a user-defined minimum number of connected pixels.
* **Automatic Attribute Calculation:** Populates the output attribute table with the extracted target value, exact pixel count, and polygon area.
* **Modeler Compatible:** Works like any native QGIS algorithm inside the Processing Toolbox, Batch Processing interface, and Graphical Modeler.

---

#### Requirements

* **QGIS 3.x** (with the built-in **GDAL** and **Processing** plugins enabled)

---

#### Installation

1. Download the `VektorExtraktor.py` file.
2. In QGIS, open **Processing → Toolbox**.
3. Click the **Python icon** at the top of the Processing Toolbox and select **Add Script to Toolbox...** (or create a new script and paste the code).
4. Select `VektorExtraktor.py`.
5. The tool will appear under **Scripts → Eigene Werkzeuge → VektorExtraktor**.

---

#### Parameters

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| **Input Raster Layer** (`Eingabe-Rasterlayer`) | Raster Layer | – | The input raster dataset to analyze. |
| **Raster Band** (`Rasterband`) | Band | `1` | The raster band to evaluate. |
| **Target Pixel Value** (`Zielwert der zu extrahierenden Pixel`) | Number (Double) | `1.0` | The exact pixel value to extract and vectorize. |
| **Minimum Connected Pixels** (`Mindestanzahl zusammenhängender Pixel`) | Integer | `5` | Polygons containing fewer pixels than this threshold are discarded. |
| **Connect Diagonal Pixels** (`Auch diagonal berührende Pixel verbinden`) | Boolean | `False` | Controls pixel connectivity (`False` = 4-connected edges only, `True` = 8-connected including diagonals). |
| **Extracted Polygons** (`Extrahierte Polygone`) | Vector Layer (Polygon) | Temporary Layer | Output destination for the resulting polygon layer (e.g., GeoPackage or Shapefile). |

---

#### Output Attributes

Each generated polygon feature includes the following fields in its attribute table:

| Field Name | Data Type | Description |
| :--- | :--- | :--- |
| `id` | Integer | Sequential unique identifier for each polygon. |
| `pixel_wert` | Double | The extracted target pixel value from the input raster. |
| `pixel_anzahl` | Integer | Total number of pixels forming the polygon. |
| `flaeche` | Double | Polygon area in square units of the layer's Coordinate Reference System (CRS). |

---

#### License

This project is licensed under the [MIT License](LICENSE).



