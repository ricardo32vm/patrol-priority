# -*- coding: utf-8 -*-
"""
scoring_engine.py  –  PatrolPriority
--------------------------------------
Generates a composite risk score per district polygon by combining:
  - Crime history (density + recency)
  - Public lighting coverage (inverse: low light = higher risk)
  - Urban transport stops (proximity = higher exposure)
  - Population density (amplifier)
  - Security camera coverage (inverse: no cameras = higher risk)

Each factor contributes a normalised sub-score [0–1].
The composite score is a weighted sum, weights configurable from the UI.

All spatial operations use QGIS native processing or PyQGIS geometry,
so no external GIS library (e.g. geopandas) is required at runtime.
"""

from qgis.core import (
    QgsVectorLayer, QgsFeature, QgsField, QgsFields,
    QgsWkbTypes, QgsSpatialIndex, QgsGeometry, QgsPointXY,
    QgsProject, QgsRectangle, QgsCoordinateTransform,
    QgsCoordinateReferenceSystem, QgsDistanceArea
)
from qgis.PyQt.QtCore import QVariant
import math
from datetime import datetime, timedelta


# ---------------------------------------------------------------------------
# Default weights (must sum to 1.0)
# ---------------------------------------------------------------------------
DEFAULT_WEIGHTS = {
    "crimes":      0.40,   # Historical crime density + recency
    "lighting":    0.20,   # Absence of public lighting
    "transport":   0.15,   # Proximity to transport stops (exposure)
    "population":  0.15,   # Population density amplifier
    "cameras":     0.10,   # Absence of camera coverage
}

PRIORITY_THRESHOLDS = {
    "HIGH":   0.65,
    "MEDIUM": 0.35,
    # below 0.35 → LOW
}


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

def _normalize(values: list) -> list:
    """Min-max normalisation of a list of floats → [0, 1]."""
    if not values:
        return values
    mn, mx = min(values), max(values)
    if mx == mn:
        return [0.5] * len(values)
    return [(v - mn) / (mx - mn) for v in values]


def _build_spatial_index(layer: QgsVectorLayer):
    """Returns a QgsSpatialIndex for fast bbox queries."""
    idx = QgsSpatialIndex()
    for feat in layer.getFeatures():
        idx.insertFeature(feat)
    return idx


def _count_points_in_polygon(point_layer, point_index, polygon_geom):
    """
    Count features from point_layer whose geometry falls inside polygon_geom.
    Uses spatial index for efficiency.
    """
    bbox = polygon_geom.boundingBox()
    candidate_ids = point_index.intersects(bbox)
    count = 0
    for fid in candidate_ids:
        feat = next(point_layer.getFeatures(f"$id = {fid}"), None)
        if feat and polygon_geom.contains(feat.geometry()):
            count += 1
    return count


def _area_covered_by_layer(coverage_layer, coverage_index, polygon_geom):
    """
    Returns the fraction [0–1] of polygon_geom covered by features in coverage_layer.
    Works with polygon coverage layers (e.g. lighting buffers, camera viewsheds).
    Falls back to point counting for point layers.
    """
    bbox = polygon_geom.boundingBox()
    candidate_ids = coverage_index.intersects(bbox)
    poly_area = polygon_geom.area()
    if poly_area <= 0:
        return 0.0

    covered_area = 0.0
    for fid in candidate_ids:
        feat = next(coverage_layer.getFeatures(f"$id = {fid}"), None)
        if feat is None:
            continue
        geom = feat.geometry()
        if geom.wkbType() in (QgsWkbTypes.Point, QgsWkbTypes.MultiPoint):
            # Point layer: treat each point as a 50m coverage circle
            if polygon_geom.intersects(geom):
                covered_area += math.pi * 50 * 50
        else:
            inter = polygon_geom.intersection(geom)
            if inter and not inter.isEmpty():
                covered_area += inter.area()

    return min(1.0, covered_area / poly_area)


def _recency_weight(crime_date_str: str, days_window: int = 180) -> float:
    """
    Returns a decay weight [0–1] based on how recent the crime is.
    Crimes within 30 days → weight 1.0
    Crimes at days_window → weight 0.0 (linear decay)
    """
    if not crime_date_str:
        return 0.5
    try:
        crime_date = datetime.strptime(str(crime_date_str)[:10], "%Y-%m-%d")
    except (ValueError, TypeError):
        return 0.5
    delta = (datetime.now() - crime_date).days
    if delta < 0:
        return 1.0
    return max(0.0, 1.0 - delta / days_window)


# ---------------------------------------------------------------------------
# Main scoring function
# ---------------------------------------------------------------------------

def compute_scores(
    district_layer: QgsVectorLayer,
    crime_layer: QgsVectorLayer,
    lighting_layer: QgsVectorLayer,
    transport_layer: QgsVectorLayer,
    population_field: str,
    camera_layer: QgsVectorLayer,
    weights: dict = None,
    crime_date_field: str = None,
    days_window: int = 180,
    time_filter: dict = None,         # {"field": "hora", "from": 20, "to": 6}
    crime_type_filter: list = None,   # e.g. ["Robo", "Hurto"]
    crime_type_field: str = None,
    progress_callback=None
) -> list:
    """
    Core function. Returns a list of dicts, one per district feature:

    {
        "fid":           int,
        "district_name": str,
        "score":         float,   # composite [0–1]
        "priority":      str,     # "HIGH" / "MEDIUM" / "LOW"
        "sub_scores": {
            "crimes":     float,
            "lighting":   float,
            "transport":  float,
            "population": float,
            "cameras":    float,
        },
        "crime_count":   int,
        "geometry":      QgsGeometry
    }
    """
    if weights is None:
        weights = DEFAULT_WEIGHTS.copy()

    # Normalise weights so they always sum to 1
    total_w = sum(weights.values())
    weights = {k: v / total_w for k, v in weights.items()}

    # Build spatial indices for all point/polygon layers
    crime_index     = _build_spatial_index(crime_layer)     if crime_layer     else None
    lighting_index  = _build_spatial_index(lighting_layer)  if lighting_layer  else None
    transport_index = _build_spatial_index(transport_layer) if transport_layer else None
    camera_index    = _build_spatial_index(camera_layer)    if camera_layer    else None

    districts = list(district_layer.getFeatures())
    n = len(districts)

    raw_crimes      = []
    raw_lighting    = []
    raw_transport   = []
    raw_population  = []
    raw_cameras     = []
    crime_counts    = []
    district_names  = []

    # -----------------------------------------------------------------------
    # Per-district raw computation
    # -----------------------------------------------------------------------
    for i, district in enumerate(districts):
        if progress_callback:
            progress_callback(int(i / n * 70))  # 0-70% for per-district loop

        geom = district.geometry()

        # -- Name field (try common field names) ----------------------------
        name = None
        for field_candidate in ["nombre", "name", "distrito", "seccion",
                                 "sector", "zona", "NOMBRE", "NAME"]:
            try:
                val = district[field_candidate]
                if val:
                    name = str(val)
                    break
            except KeyError:
                pass
        if name is None:
            name = f"Distrito {district.id()}"
        district_names.append(name)

        # -- CRIME SCORE ----------------------------------------------------
        crime_score = 0.0
        count = 0
        if crime_layer and crime_index:
            bbox = geom.boundingBox()
            candidate_ids = crime_index.intersects(bbox)
            for fid in candidate_ids:
                feat = next(crime_layer.getFeatures(f"$id = {fid}"), None)
                if feat is None or not geom.contains(feat.geometry()):
                    continue
                # Type filter
                if crime_type_filter and crime_type_field:
                    try:
                        if feat[crime_type_field] not in crime_type_filter:
                            continue
                    except KeyError:
                        pass
                # Time filter (hour-of-day)
                if time_filter:
                    try:
                        hour = int(str(feat[time_filter["field"]])[:2])
                        h_from, h_to = time_filter["from"], time_filter["to"]
                        if h_from <= h_to:
                            if not (h_from <= hour <= h_to):
                                continue
                        else:  # overnight range e.g. 20–06
                            if not (hour >= h_from or hour <= h_to):
                                continue
                    except (KeyError, ValueError, TypeError):
                        pass

                recency = 1.0
                if crime_date_field:
                    try:
                        recency = _recency_weight(
                            feat[crime_date_field], days_window
                        )
                    except KeyError:
                        pass
                crime_score += recency
                count += 1

        raw_crimes.append(crime_score)
        crime_counts.append(count)

        # -- LIGHTING SCORE (inverse: low coverage = high risk) -------------
        lighting_coverage = 0.0
        if lighting_layer and lighting_index:
            lighting_coverage = _area_covered_by_layer(
                lighting_layer, lighting_index, geom
            )
        raw_lighting.append(1.0 - lighting_coverage)   # invert

        # -- TRANSPORT SCORE (more stops = more exposure) -------------------
        transport_count = 0.0
        if transport_layer and transport_index:
            transport_count = _count_points_in_polygon(
                transport_layer, transport_index, geom
            )
            # Normalise by area (density per km²)
            area_km2 = geom.area() / 1e6
            if area_km2 > 0:
                transport_count = transport_count / area_km2
        raw_transport.append(transport_count)

        # -- POPULATION SCORE -----------------------------------------------
        pop = 0.0
        if population_field:
            try:
                pop = float(district[population_field] or 0)
            except (KeyError, TypeError, ValueError):
                pop = 0.0
        raw_population.append(pop)

        # -- CAMERA SCORE (inverse: low coverage = high risk) ---------------
        camera_coverage = 0.0
        if camera_layer and camera_index:
            camera_coverage = _area_covered_by_layer(
                camera_layer, camera_index, geom
            )
        raw_cameras.append(1.0 - camera_coverage)      # invert

    # -----------------------------------------------------------------------
    # Normalise all sub-scores to [0, 1]
    # -----------------------------------------------------------------------
    if progress_callback:
        progress_callback(75)

    norm_crimes     = _normalize(raw_crimes)
    norm_lighting   = _normalize(raw_lighting)
    norm_transport  = _normalize(raw_transport)
    norm_population = _normalize(raw_population)
    norm_cameras    = _normalize(raw_cameras)

    # -----------------------------------------------------------------------
    # Composite score + priority classification
    # -----------------------------------------------------------------------
    results = []
    for i, district in enumerate(districts):
        sub = {
            "crimes":     round(norm_crimes[i],     3),
            "lighting":   round(norm_lighting[i],   3),
            "transport":  round(norm_transport[i],  3),
            "population": round(norm_population[i], 3),
            "cameras":    round(norm_cameras[i],    3),
        }

        composite = (
            weights.get("crimes",     0) * sub["crimes"]     +
            weights.get("lighting",   0) * sub["lighting"]   +
            weights.get("transport",  0) * sub["transport"]  +
            weights.get("population", 0) * sub["population"] +
            weights.get("cameras",    0) * sub["cameras"]
        )
        composite = round(composite, 4)

        if composite >= PRIORITY_THRESHOLDS["HIGH"]:
            priority = "HIGH"
        elif composite >= PRIORITY_THRESHOLDS["MEDIUM"]:
            priority = "MEDIUM"
        else:
            priority = "LOW"

        results.append({
            "fid":           district.id(),
            "district_name": district_names[i],
            "score":         composite,
            "priority":      priority,
            "sub_scores":    sub,
            "crime_count":   crime_counts[i],
            "geometry":      district.geometry(),
        })

    if progress_callback:
        progress_callback(100)

    # Sort by score descending
    results.sort(key=lambda r: r["score"], reverse=True)
    return results
