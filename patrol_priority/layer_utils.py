# -*- coding: utf-8 -*-
"""
layer_utils.py  –  PatrolPriority
-----------------------------------
Helpers for layer validation, field introspection, CRS handling
and result layer creation.
"""

from qgis.core import (
    QgsVectorLayer, QgsVectorDataProvider, QgsField, QgsFeature,
    QgsGeometry, QgsProject, QgsCoordinateReferenceSystem,
    QgsCoordinateTransform, QgsWkbTypes, QgsCategorizedSymbolRenderer,
    QgsRendererCategory, QgsSymbol, QgsSimpleFillSymbolLayer,
    QgsFillSymbol, QgsGraduatedSymbolRenderer, QgsClassificationJenks,
    QgsColorBrewerColorRamp, QgsGradientColorRamp, QgsRendererRange,
    QgsRuleBasedRenderer
)
from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtGui import QColor
import re


# ---------------------------------------------------------------------------
# Layer validation
# ---------------------------------------------------------------------------

def validate_layer(layer, expected_geometry=None, required=True):
    """
    Returns (True, None) if layer is valid, or (False, error_message).

    expected_geometry: one of QgsWkbTypes.PointGeometry,
                                QgsWkbTypes.LineGeometry,
                                QgsWkbTypes.PolygonGeometry
                       or None to skip geometry check.
    """
    if layer is None:
        if required:
            return False, "No layer provided."
        return True, None

    if not isinstance(layer, QgsVectorLayer):
        return False, "Layer is not a vector layer."

    if not layer.isValid():
        return False, f"Layer '{layer.name()}' is not valid."

    if expected_geometry is not None:
        geom_type = QgsWkbTypes.geometryType(layer.wkbType())
        if geom_type != expected_geometry:
            expected_name = {
                QgsWkbTypes.PointGeometry:   "Point",
                QgsWkbTypes.LineGeometry:    "Line",
                QgsWkbTypes.PolygonGeometry: "Polygon",
            }.get(expected_geometry, "unknown")
            actual_name = {
                QgsWkbTypes.PointGeometry:   "Point",
                QgsWkbTypes.LineGeometry:    "Line",
                QgsWkbTypes.PolygonGeometry: "Polygon",
            }.get(geom_type, "unknown")
            return False, (
                f"Layer '{layer.name()}' has {actual_name} geometry; "
                f"{expected_name} expected."
            )

    if layer.featureCount() == 0:
        return False, f"Layer '{layer.name()}' has no features."

    return True, None


# ---------------------------------------------------------------------------
# Field introspection
# ---------------------------------------------------------------------------

KNOWN_DATE_FIELDS = ["fecha", "date", "fecha_hecho", "fec_hecho",
                     "dt_ocurrencia", "fecha_evento", "f_hecho"]
KNOWN_TIME_FIELDS = ["hora", "hour", "franja", "franja_horaria",
                     "hora_hecho", "h_hecho", "hora_evento"]
KNOWN_TYPE_FIELDS = ["tipo", "type", "tipo_delito", "delito",
                     "categoria", "modalidad", "subtipo"]
KNOWN_NAME_FIELDS = ["nombre", "name", "distrito", "seccion",
                     "sector", "zona", "descripcion", "desc"]
KNOWN_POP_FIELDS  = ["poblacion", "population", "pop", "hab",
                     "habitantes", "densidad", "dens_pob"]


def _match_field(fields, candidates):
    """Return the first field name that matches any candidate (case-insensitive)."""
    lower_candidates = [c.lower() for c in candidates]
    for f in fields:
        if f.name().lower() in lower_candidates:
            return f.name()
    return None


def guess_date_field(layer: QgsVectorLayer):
    return _match_field(layer.fields(), KNOWN_DATE_FIELDS)


def guess_time_field(layer: QgsVectorLayer):
    return _match_field(layer.fields(), KNOWN_TIME_FIELDS)


def guess_type_field(layer: QgsVectorLayer):
    return _match_field(layer.fields(), KNOWN_TYPE_FIELDS)


def guess_name_field(layer: QgsVectorLayer):
    return _match_field(layer.fields(), KNOWN_NAME_FIELDS)


def guess_population_field(layer: QgsVectorLayer):
    return _match_field(layer.fields(), KNOWN_POP_FIELDS)


def get_field_names(layer: QgsVectorLayer, type_filter=None):
    """
    Returns list of field names. Optionally filter by QVariant type.
    type_filter: list of QVariant.Type, e.g. [QVariant.Int, QVariant.Double]
    """
    if type_filter is None:
        return [f.name() for f in layer.fields()]
    return [f.name() for f in layer.fields() if f.type() in type_filter]


def get_unique_values(layer: QgsVectorLayer, field_name: str, limit=200):
    """Return sorted unique values for a categorical field."""
    values = set()
    for feat in layer.getFeatures():
        try:
            v = feat[field_name]
            if v is not None:
                values.add(str(v))
        except KeyError:
            pass
        if len(values) >= limit:
            break
    return sorted(values)


# ---------------------------------------------------------------------------
# CRS handling
# ---------------------------------------------------------------------------

def ensure_same_crs(target_layer: QgsVectorLayer,
                    reference_layer: QgsVectorLayer) -> bool:
    """Returns True if both layers share the same CRS."""
    return target_layer.crs() == reference_layer.crs()


def crs_warning_message(layer: QgsVectorLayer,
                        reference: QgsVectorLayer) -> str:
    if layer.crs() != reference.crs():
        return (
            f"CRS mismatch: '{layer.name()}' ({layer.crs().authid()}) "
            f"vs '{reference.name()}' ({reference.crs().authid()}). "
            f"Results may be inaccurate. Reproject layers to a common CRS."
        )
    return ""


# ---------------------------------------------------------------------------
# Result layer creation
# ---------------------------------------------------------------------------

RESULT_FIELDS = [
    QgsField("pp_district",  QVariant.String),
    QgsField("pp_score",     QVariant.Double),
    QgsField("pp_priority",  QVariant.String),
    QgsField("pp_crimes",    QVariant.Int),
    QgsField("pp_s_crime",   QVariant.Double),   # sub-score crimes
    QgsField("pp_s_light",   QVariant.Double),   # sub-score lighting
    QgsField("pp_s_trans",   QVariant.Double),   # sub-score transport
    QgsField("pp_s_pop",     QVariant.Double),   # sub-score population
    QgsField("pp_s_cam",     QVariant.Double),   # sub-score cameras
    QgsField("pp_rank",      QVariant.Int),
]


def create_result_layer(crs_wkt: str, results: list) -> QgsVectorLayer:
    """
    Creates an in-memory polygon layer with PatrolPriority results.
    """
    layer = QgsVectorLayer("Polygon?crs=" + crs_wkt, "PatrolPriority_Results", "memory")
    provider = layer.dataProvider()
    provider.addAttributes(RESULT_FIELDS)
    layer.updateFields()

    features = []
    for rank, r in enumerate(results, start=1):
        feat = QgsFeature()
        feat.setGeometry(r["geometry"])
        sub = r["sub_scores"]
        feat.setAttributes([
            r["district_name"],
            float(r["score"]),
            r["priority"],
            int(r["crime_count"]),
            float(sub["crimes"]),
            float(sub["lighting"]),
            float(sub["transport"]),
            float(sub["population"]),
            float(sub["cameras"]),
            rank,
        ])
        features.append(feat)

    provider.addFeatures(features)
    layer.updateExtents()
    return layer


def apply_priority_symbology(layer: QgsVectorLayer):
    """
    Applies a traffic-light categorised renderer to the result layer
    based on the pp_priority field.
    """
    COLORS = {
        "HIGH":   QColor("#E8393A"),   # red
        "MEDIUM": QColor("#F5A623"),   # amber
        "LOW":    QColor("#3DA85C"),   # green
    }

    categories = []
    for priority, color in COLORS.items():
        symbol = QgsFillSymbol.createSimple({
            "color":        color.name(),
            "outline_color": "#1a1a1a",
            "outline_width": "0.4",
        })
        cat = QgsRendererCategory(priority, symbol, priority.capitalize())
        categories.append(cat)

    renderer = QgsCategorizedSymbolRenderer("pp_priority", categories)
    layer.setRenderer(renderer)
    layer.triggerRepaint()
