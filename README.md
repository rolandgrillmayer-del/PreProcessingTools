# PreProcessingTools
Tools for Preprocessing Land-Cover and Land-Use Datasets for Ecological Resistance Modeling
* [RasterVectorObjectExtractor](https://github.com/rolandgrillmayer-del/PreProcessingTools/blob/main/RasterVectorObjectExtractor.py)
* SIedlungsumhüllende
* GIP-Straßenaufbereitung

##  [RasterVectorObjectExtractor](https://github.com/rolandgrillmayer-del/PreProcessingTools/blob/main/RasterVectorObjectExtractor.py)

A custom **QGIS Processing script** that extracts all pixels matching a specific target value from a raster dataset, merges directly adjacent pixels into contiguous vector polygons, and filters out small sliver polygons using a minimum pixel count threshold.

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
