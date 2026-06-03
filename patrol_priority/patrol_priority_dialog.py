# -*- coding: utf-8 -*-
"""
patrol_priority_dialog.py  –  PatrolPriority
----------------------------------------------
Main dialog window. Built entirely in PyQGIS/PyQt5 (no .ui file needed).

Tabs:
  1. Capas       – Layer selectors + field mapping
  2. Parámetros  – Weights, time filter, crime type filter, days window
  3. Resultados  – Ranking table with traffic-light badges + mini bar chart
  4. Exportar    – Excel / PDF export options
"""

import os
from datetime import datetime

from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout,
    QTabWidget, QWidget, QLabel, QComboBox, QPushButton,
    QSlider, QSpinBox, QDoubleSpinBox, QCheckBox, QListWidget,
    QListWidgetItem, QTableWidget, QTableWidgetItem, QHeaderView,
    QFileDialog, QProgressBar, QSizePolicy, QFrame, QGroupBox,
    QScrollArea, QMessageBox, QLineEdit, QAbstractItemView,
    QSplitter, QTextEdit
)
from qgis.PyQt.QtCore import Qt, QThread, pyqtSignal, QSize
from qgis.PyQt.QtGui import QColor, QFont, QIcon, QPalette, QPixmap, QPainter

from qgis.core import (
    QgsProject, QgsVectorLayer, QgsWkbTypes, QgsMapLayerProxyModel
)
from qgis.gui import QgsMapLayerComboBox, QgsFieldComboBox

from .scoring_engine import compute_scores, DEFAULT_WEIGHTS
from .layer_utils import (
    validate_layer, guess_date_field, guess_time_field,
    guess_type_field, guess_population_field, get_unique_values,
    create_result_layer, apply_priority_symbology
)
from .temporal_analysis import compute_temporal_distribution, suggest_patrol_windows
from .report_exporter import export_excel, export_pdf, get_available_formats


# ---------------------------------------------------------------------------
# Colour palette
# ---------------------------------------------------------------------------
COLORS = {
    "HIGH":   "#E8393A",
    "MEDIUM": "#F5A623",
    "LOW":    "#3DA85C",
    "bg":     "#1E2A38",
    "accent": "#2C7BE5",
    "panel":  "#F0F4F8",
    "border": "#D1D9E0",
}

BADGE_STYLE = {
    "HIGH":   "background:#E8393A;color:#fff;border-radius:4px;padding:2px 8px;font-weight:bold;",
    "MEDIUM": "background:#F5A623;color:#fff;border-radius:4px;padding:2px 8px;font-weight:bold;",
    "LOW":    "background:#3DA85C;color:#fff;border-radius:4px;padding:2px 8px;font-weight:bold;",
}


# ---------------------------------------------------------------------------
# Worker thread (prevents UI freeze during scoring)
# ---------------------------------------------------------------------------

class ScoringWorker(QThread):
    progress   = pyqtSignal(int)
    finished   = pyqtSignal(list)
    error      = pyqtSignal(str)

    def __init__(self, params):
        super().__init__()
        self.params = params

    def run(self):
        try:
            results = compute_scores(**self.params,
                                     progress_callback=self.progress.emit)
            self.finished.emit(results)
        except Exception as e:
            self.error.emit(str(e))


# ---------------------------------------------------------------------------
# Main dialog
# ---------------------------------------------------------------------------

class PatrolPriorityDialog(QDialog):

    def __init__(self, iface, parent=None):
        super().__init__(parent or iface.mainWindow())
        self.iface    = iface
        self.results  = []
        self.worker   = None

        self.setWindowTitle("PatrolPriority — Asignación Inteligente de Patrullaje")
        self.setMinimumSize(820, 660)
        self.resize(900, 700)
        self._apply_stylesheet()
        self._build_ui()

    # ------------------------------------------------------------------
    # Stylesheet
    # ------------------------------------------------------------------

    def _apply_stylesheet(self):
        self.setStyleSheet(f"""
            QDialog {{
                background: #F7F9FC;
            }}
            QTabWidget::pane {{
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                background: #FFFFFF;
            }}
            QTabBar::tab {{
                background: #EDF2F7;
                color: #4A5568;
                border: 1px solid {COLORS['border']};
                border-bottom: none;
                padding: 8px 20px;
                font-size: 13px;
                border-radius: 4px 4px 0 0;
                margin-right: 2px;
            }}
            QTabBar::tab:selected {{
                background: #FFFFFF;
                color: {COLORS['bg']};
                font-weight: bold;
                border-bottom: 2px solid {COLORS['accent']};
            }}
            QGroupBox {{
                font-weight: bold;
                color: {COLORS['bg']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                margin-top: 10px;
                padding-top: 8px;
                background: #FFFFFF;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 6px;
                color: {COLORS['accent']};
            }}
            QPushButton#run_btn {{
                background: {COLORS['bg']};
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 10px 28px;
                font-size: 14px;
                font-weight: bold;
            }}
            QPushButton#run_btn:hover {{
                background: {COLORS['accent']};
            }}
            QPushButton#run_btn:disabled {{
                background: #A0AEC0;
            }}
            QPushButton {{
                border: 1px solid {COLORS['border']};
                border-radius: 4px;
                padding: 6px 14px;
                background: #FFFFFF;
                color: {COLORS['bg']};
            }}
            QPushButton:hover {{
                background: #EDF2F7;
            }}
            QTableWidget {{
                border: 1px solid {COLORS['border']};
                border-radius: 4px;
                gridline-color: #EDF2F7;
                font-size: 12px;
            }}
            QTableWidget::item:selected {{
                background: #EBF8FF;
                color: {COLORS['bg']};
            }}
            QHeaderView::section {{
                background: {COLORS['bg']};
                color: #FFFFFF;
                padding: 6px;
                border: none;
                font-size: 12px;
                font-weight: bold;
            }}
            QSlider::groove:horizontal {{
                height: 6px;
                background: #EDF2F7;
                border-radius: 3px;
            }}
            QSlider::handle:horizontal {{
                background: {COLORS['accent']};
                width: 16px;
                height: 16px;
                border-radius: 8px;
                margin: -5px 0;
            }}
            QSlider::sub-page:horizontal {{
                background: {COLORS['accent']};
                border-radius: 3px;
            }}
            QProgressBar {{
                border: 1px solid {COLORS['border']};
                border-radius: 4px;
                text-align: center;
                color: {COLORS['bg']};
            }}
            QProgressBar::chunk {{
                background: {COLORS['accent']};
                border-radius: 4px;
            }}
        """)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # Header
        header = self._make_header()
        main_layout.addWidget(header)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.addTab(self._make_layers_tab(),     "🗺  Capas")
        self.tabs.addTab(self._make_params_tab(),     "⚙  Parámetros")
        self.tabs.addTab(self._make_results_tab(),    "📊  Resultados")
        self.tabs.addTab(self._make_export_tab(),     "📄  Exportar")
        main_layout.addWidget(self.tabs)

        # Bottom bar
        bottom = self._make_bottom_bar()
        main_layout.addWidget(bottom)

    def _make_header(self):
        frame = QFrame()
        frame.setStyleSheet(f"""
            QFrame {{
                background: {COLORS['bg']};
                border-radius: 8px;
                padding: 4px;
            }}
        """)
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(16, 8, 16, 8)

        title = QLabel("PatrolPriority")
        title.setStyleSheet("color:#FFFFFF;font-size:20px;font-weight:bold;")
        subtitle = QLabel("Asignación Inteligente de Patrullaje · Córdoba")
        subtitle.setStyleSheet("color:#A0B4C8;font-size:11px;margin-top:3px;")

        text_layout = QVBoxLayout()
        text_layout.addWidget(title)
        text_layout.addWidget(subtitle)
        text_layout.setSpacing(0)

        layout.addLayout(text_layout)
        layout.addStretch()

        version_label = QLabel("v1.0")
        version_label.setStyleSheet("color:#5A7A9A;font-size:10px;")
        layout.addWidget(version_label)
        return frame

    # ------------------------------------------------------------------
    # Tab 1: Layers
    # ------------------------------------------------------------------

    def _make_layers_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setSpacing(12)

        # Districts (required)
        g1 = QGroupBox("Capa base — Distritos policiales  ✱")
        g1_lay = QGridLayout(g1)
        self.cb_districts = QgsMapLayerComboBox()
        self.cb_districts.setFilters(QgsMapLayerProxyModel.PolygonLayer)
        self.cb_districts.layerChanged.connect(self._on_district_changed)
        g1_lay.addWidget(QLabel("Capa:"), 0, 0)
        g1_lay.addWidget(self.cb_districts, 0, 1)
        self.cb_pop_field = QgsFieldComboBox()
        self.cb_pop_field.setAllowEmptyFieldName(True)
        g1_lay.addWidget(QLabel("Campo de población:"), 1, 0)
        g1_lay.addWidget(self.cb_pop_field, 1, 1)
        inner_layout.addWidget(g1)

        # Crimes (required)
        g2 = QGroupBox("Delitos históricos  ✱")
        g2_lay = QGridLayout(g2)
        self.cb_crimes = QgsMapLayerComboBox()
        self.cb_crimes.setFilters(QgsMapLayerProxyModel.PointLayer)
        self.cb_crimes.setAllowEmptyLayer(False)
        self.cb_crimes.layerChanged.connect(self._on_crime_layer_changed)
        g2_lay.addWidget(QLabel("Capa:"), 0, 0)
        g2_lay.addWidget(self.cb_crimes, 0, 1)

        self.cb_crime_date  = QgsFieldComboBox()
        self.cb_crime_date.setAllowEmptyFieldName(True)
        self.cb_crime_time  = QgsFieldComboBox()
        self.cb_crime_time.setAllowEmptyFieldName(True)
        self.cb_crime_type  = QgsFieldComboBox()
        self.cb_crime_type.setAllowEmptyFieldName(True)
        self.cb_crime_type.fieldChanged.connect(self._on_type_field_changed)

        g2_lay.addWidget(QLabel("Campo fecha:"),  1, 0)
        g2_lay.addWidget(self.cb_crime_date,       1, 1)
        g2_lay.addWidget(QLabel("Campo hora:"),   2, 0)
        g2_lay.addWidget(self.cb_crime_time,       2, 1)
        g2_lay.addWidget(QLabel("Campo tipo:"),   3, 0)
        g2_lay.addWidget(self.cb_crime_type,       3, 1)
        inner_layout.addWidget(g2)

        # Optional layers
        g3 = QGroupBox("Capas adicionales")
        g3_lay = QGridLayout(g3)

        self.cb_lighting  = QgsMapLayerComboBox()
        self.cb_lighting.setFilters(
            QgsMapLayerProxyModel.PolygonLayer | QgsMapLayerProxyModel.PointLayer
        )
        self.cb_lighting.setAllowEmptyLayer(True)

        self.cb_transport = QgsMapLayerComboBox()
        self.cb_transport.setFilters(
            QgsMapLayerProxyModel.PointLayer | QgsMapLayerProxyModel.LineLayer
        )
        self.cb_transport.setAllowEmptyLayer(True)

        self.cb_cameras   = QgsMapLayerComboBox()
        self.cb_cameras.setFilters(
            QgsMapLayerProxyModel.PointLayer | QgsMapLayerProxyModel.PolygonLayer
        )
        self.cb_cameras.setAllowEmptyLayer(True)

        g3_lay.addWidget(QLabel("Alumbrado público:"),   0, 0)
        g3_lay.addWidget(self.cb_lighting,                0, 1)
        g3_lay.addWidget(QLabel("Transporte urbano:"),   1, 0)
        g3_lay.addWidget(self.cb_transport,               1, 1)
        g3_lay.addWidget(QLabel("Cámaras de seguridad:"),2, 0)
        g3_lay.addWidget(self.cb_cameras,                 2, 1)
        inner_layout.addWidget(g3)
        inner_layout.addStretch()

        scroll.setWidget(inner)
        layout.addWidget(scroll)
        return widget

    # ------------------------------------------------------------------
    # Tab 2: Parameters
    # ------------------------------------------------------------------

    def _make_params_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setSpacing(12)

        # Weights
        g_weights = QGroupBox("Pesos por factor  (ajustá según prioridad operativa)")
        gw_lay = QGridLayout(g_weights)
        gw_lay.setColumnStretch(1, 1)

        self.weight_labels = {}
        self.weight_sliders = {}

        factors = [
            ("crimes",     "Delitos históricos",  40),
            ("lighting",   "Ausencia alumbrado",  20),
            ("transport",  "Exposición transporte", 15),
            ("population", "Densidad poblacional", 15),
            ("cameras",    "Ausencia cámaras",     10),
        ]

        for row, (key, label, default) in enumerate(factors):
            lbl = QLabel(label + ":")
            lbl.setMinimumWidth(160)
            slider = QSlider(Qt.Horizontal)
            slider.setRange(0, 100)
            slider.setValue(default)
            slider.setTickInterval(10)
            slider.setTickPosition(QSlider.TicksBelow)
            val_lbl = QLabel(f"{default}%")
            val_lbl.setMinimumWidth(36)
            val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            val_lbl.setStyleSheet(f"color:{COLORS['accent']};font-weight:bold;")

            slider.valueChanged.connect(
                lambda v, lbl=val_lbl: lbl.setText(f"{v}%")
            )
            slider.valueChanged.connect(self._update_weights_total)

            self.weight_sliders[key] = slider
            self.weight_labels[key]  = val_lbl

            gw_lay.addWidget(lbl,      row, 0)
            gw_lay.addWidget(slider,   row, 1)
            gw_lay.addWidget(val_lbl,  row, 2)

        # Total indicator
        self.weights_total_lbl = QLabel("Total: 100%")
        self.weights_total_lbl.setStyleSheet("color:#3DA85C;font-weight:bold;")
        gw_lay.addWidget(self.weights_total_lbl, len(factors), 1)
        inner_layout.addWidget(g_weights)

        # Time filter
        g_time = QGroupBox("Filtro de franja horaria (opcional)")
        gt_lay = QHBoxLayout(g_time)
        self.chk_time_filter = QCheckBox("Filtrar por hora")
        self.chk_time_filter.stateChanged.connect(self._toggle_time_filter)
        self.spin_time_from = QSpinBox()
        self.spin_time_from.setRange(0, 23)
        self.spin_time_from.setValue(20)
        self.spin_time_from.setEnabled(False)
        self.spin_time_to = QSpinBox()
        self.spin_time_to.setRange(0, 23)
        self.spin_time_to.setValue(6)
        self.spin_time_to.setEnabled(False)
        gt_lay.addWidget(self.chk_time_filter)
        gt_lay.addWidget(QLabel("Desde:"))
        gt_lay.addWidget(self.spin_time_from)
        gt_lay.addWidget(QLabel("Hasta:"))
        gt_lay.addWidget(self.spin_time_to)
        gt_lay.addStretch()
        inner_layout.addWidget(g_time)

        # Crime type filter
        g_type = QGroupBox("Filtro por tipo de delito (opcional)")
        gtype_lay = QVBoxLayout(g_type)
        self.lw_crime_types = QListWidget()
        self.lw_crime_types.setSelectionMode(QAbstractItemView.MultiSelection)
        self.lw_crime_types.setMaximumHeight(120)
        self.lw_crime_types.setEnabled(False)
        lbl_types = QLabel("Seleccioná tipos (vacío = todos):")
        lbl_types.setStyleSheet("color:#666;font-size:11px;")
        gtype_lay.addWidget(lbl_types)
        gtype_lay.addWidget(self.lw_crime_types)
        inner_layout.addWidget(g_type)

        # Days window
        g_days = QGroupBox("Ventana temporal de delitos")
        gd_lay = QHBoxLayout(g_days)
        self.spin_days = QSpinBox()
        self.spin_days.setRange(7, 730)
        self.spin_days.setValue(180)
        self.spin_days.setSuffix(" días")
        gd_lay.addWidget(QLabel("Considerar delitos de los últimos:"))
        gd_lay.addWidget(self.spin_days)
        gd_lay.addStretch()
        inner_layout.addWidget(g_days)

        inner_layout.addStretch()
        scroll.setWidget(inner)
        layout.addWidget(scroll)
        return widget

    # ------------------------------------------------------------------
    # Tab 3: Results
    # ------------------------------------------------------------------

    def _make_results_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # Summary bar
        self.summary_bar = QFrame()
        self.summary_bar.setStyleSheet(f"""
            QFrame {{
                background: {COLORS['panel']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
            }}
        """)
        sb_layout = QHBoxLayout(self.summary_bar)
        sb_layout.setContentsMargins(12, 6, 12, 6)
        self.lbl_total     = QLabel("Total sectores: –")
        self.lbl_high      = QLabel("ALTA: –")
        self.lbl_high.setStyleSheet(f"color:{COLORS['HIGH']};font-weight:bold;")
        self.lbl_medium    = QLabel("MEDIA: –")
        self.lbl_medium.setStyleSheet(f"color:{COLORS['MEDIUM']};font-weight:bold;")
        self.lbl_low       = QLabel("BAJA: –")
        self.lbl_low.setStyleSheet(f"color:{COLORS['LOW']};font-weight:bold;")
        self.lbl_timestamp = QLabel("")
        self.lbl_timestamp.setStyleSheet("color:#999;font-size:10px;")
        for w in [self.lbl_total, self.lbl_high, self.lbl_medium,
                  self.lbl_low]:
            sb_layout.addWidget(w)
            sb_layout.addSpacing(16)
        sb_layout.addStretch()
        sb_layout.addWidget(self.lbl_timestamp)
        layout.addWidget(self.summary_bar)

        # Results table
        self.results_table = QTableWidget()
        cols = ["#", "Sector", "Prioridad", "Score",
                "Delitos", "Alumbrado", "Transporte", "Población", "Cámaras"]
        self.results_table.setColumnCount(len(cols))
        self.results_table.setHorizontalHeaderLabels(cols)
        self.results_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.results_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.results_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.results_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.results_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.results_table.setAlternatingRowColors(True)
        self.results_table.verticalHeader().setVisible(False)
        layout.addWidget(self.results_table)

        # Patrol windows suggestion
        self.patrol_windows_lbl = QLabel()
        self.patrol_windows_lbl.setWordWrap(True)
        self.patrol_windows_lbl.setStyleSheet(
            f"color:{COLORS['bg']};font-size:11px;"
            f"background:{COLORS['panel']};border-radius:4px;padding:6px;"
        )
        layout.addWidget(self.patrol_windows_lbl)

        return widget

    # ------------------------------------------------------------------
    # Tab 4: Export
    # ------------------------------------------------------------------

    def _make_export_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        avail = get_available_formats()

        g_excel = QGroupBox("Exportar a Excel (.xlsx)")
        ge_lay  = QHBoxLayout(g_excel)
        self.btn_export_excel = QPushButton("Exportar Excel")
        self.btn_export_excel.setEnabled(False)
        self.btn_export_excel.clicked.connect(self._export_excel)
        if "Excel (.xlsx)" not in avail:
            note = QLabel("openpyxl no instalado — pip install openpyxl")
            note.setStyleSheet("color:#E8393A;font-size:11px;")
            ge_lay.addWidget(note)
            self.btn_export_excel.setEnabled(False)
        ge_lay.addWidget(self.btn_export_excel)
        ge_lay.addStretch()
        layout.addWidget(g_excel)

        g_pdf = QGroupBox("Exportar a PDF (.pdf)")
        gp_lay = QVBoxLayout(g_pdf)
        self.chk_include_map = QCheckBox("Incluir captura del mapa activo")
        self.chk_include_map.setChecked(True)
        self.btn_export_pdf = QPushButton("Exportar PDF")
        self.btn_export_pdf.setEnabled(False)
        self.btn_export_pdf.clicked.connect(self._export_pdf)
        if "PDF (.pdf)" not in avail:
            note2 = QLabel("reportlab no instalado — pip install reportlab")
            note2.setStyleSheet("color:#E8393A;font-size:11px;")
            gp_lay.addWidget(note2)
            self.btn_export_pdf.setEnabled(False)
        row = QHBoxLayout()
        row.addWidget(self.chk_include_map)
        row.addStretch()
        row.addWidget(self.btn_export_pdf)
        gp_lay.addLayout(row)
        layout.addWidget(g_pdf)

        # Add result layer to QGIS
        g_layer = QGroupBox("Agregar capa de resultados a QGIS")
        gl_lay  = QHBoxLayout(g_layer)
        self.btn_add_layer = QPushButton("Agregar capa PatrolPriority a QGIS")
        self.btn_add_layer.setEnabled(False)
        self.btn_add_layer.clicked.connect(self._add_result_layer)
        gl_lay.addWidget(self.btn_add_layer)
        gl_lay.addStretch()
        layout.addWidget(g_layer)

        layout.addStretch()
        return widget

    # ------------------------------------------------------------------
    # Bottom bar
    # ------------------------------------------------------------------

    def _make_bottom_bar(self):
        frame = QFrame()
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(0, 4, 0, 0)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setMaximumHeight(16)

        self.status_lbl = QLabel("Listo.")
        self.status_lbl.setStyleSheet("color:#666;font-size:11px;")

        self.run_btn = QPushButton("▶  Calcular Prioridades")
        self.run_btn.setObjectName("run_btn")
        self.run_btn.clicked.connect(self._run_analysis)
        self.run_btn.setMinimumWidth(200)

        close_btn = QPushButton("Cerrar")
        close_btn.clicked.connect(self.hide)

        layout.addWidget(self.status_lbl)
        layout.addWidget(self.progress_bar, 1)
        layout.addStretch()
        layout.addWidget(self.run_btn)
        layout.addWidget(close_btn)
        return frame

    # ------------------------------------------------------------------
    # Slot helpers
    # ------------------------------------------------------------------

    def _on_district_changed(self, layer):
        if layer:
            self.cb_pop_field.setLayer(layer)
            guessed = guess_population_field(layer)
            if guessed:
                self.cb_pop_field.setField(guessed)

    def _on_crime_layer_changed(self, layer):
        if layer:
            for cb in [self.cb_crime_date, self.cb_crime_time, self.cb_crime_type]:
                cb.setLayer(layer)
            d = guess_date_field(layer)
            if d: self.cb_crime_date.setField(d)
            t = guess_time_field(layer)
            if t: self.cb_crime_time.setField(t)
            tp = guess_type_field(layer)
            if tp: self.cb_crime_type.setField(tp)

    def _on_type_field_changed(self, field_name):
        self.lw_crime_types.clear()
        layer = self.cb_crimes.currentLayer()
        if layer and field_name:
            values = get_unique_values(layer, field_name)
            for v in values:
                item = QListWidgetItem(v)
                self.lw_crime_types.addItem(item)
            self.lw_crime_types.setEnabled(True)

    def _toggle_time_filter(self, state):
        enabled = state == Qt.Checked
        self.spin_time_from.setEnabled(enabled)
        self.spin_time_to.setEnabled(enabled)

    def _update_weights_total(self):
        total = sum(s.value() for s in self.weight_sliders.values())
        self.weights_total_lbl.setText(f"Total: {total}%")
        color = "#3DA85C" if total == 100 else "#E8393A"
        self.weights_total_lbl.setStyleSheet(f"color:{color};font-weight:bold;")

    def _set_status(self, msg, color="#666"):
        self.status_lbl.setText(msg)
        self.status_lbl.setStyleSheet(f"color:{color};font-size:11px;")

    # ------------------------------------------------------------------
    # Run analysis
    # ------------------------------------------------------------------

    def _run_analysis(self):
        district_layer = self.cb_districts.currentLayer()
        crime_layer    = self.cb_crimes.currentLayer()

        # Validate mandatory layers
        ok, err = validate_layer(district_layer, QgsWkbTypes.PolygonGeometry)
        if not ok:
            QMessageBox.critical(self, "Error — Distritos", err)
            return
        ok, err = validate_layer(crime_layer, QgsWkbTypes.PointGeometry)
        if not ok:
            QMessageBox.critical(self, "Error — Delitos", err)
            return

        # Build weights dict (normalised to sum=1 inside scoring_engine)
        weights = {k: s.value() / 100.0
                   for k, s in self.weight_sliders.items()}

        # Time filter
        time_filter = None
        if self.chk_time_filter.isChecked():
            time_field = self.cb_crime_time.currentField()
            if time_field:
                time_filter = {
                    "field": time_field,
                    "from":  self.spin_time_from.value(),
                    "to":    self.spin_time_to.value(),
                }

        # Type filter
        selected_types = [
            item.text() for item in self.lw_crime_types.selectedItems()
        ]
        crime_type_field = (
            self.cb_crime_type.currentField()
            if selected_types else None
        )

        params = dict(
            district_layer   = district_layer,
            crime_layer      = crime_layer,
            lighting_layer   = self.cb_lighting.currentLayer(),
            transport_layer  = self.cb_transport.currentLayer(),
            population_field = self.cb_pop_field.currentField() or None,
            camera_layer     = self.cb_cameras.currentLayer(),
            weights          = weights,
            crime_date_field = self.cb_crime_date.currentField() or None,
            days_window      = self.spin_days.value(),
            time_filter      = time_filter,
            crime_type_filter= selected_types or None,
            crime_type_field = crime_type_field,
        )

        self.run_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self._set_status("Calculando…", COLORS["accent"])

        self.worker = ScoringWorker(params)
        self.worker.progress.connect(self.progress_bar.setValue)
        self.worker.finished.connect(self._on_analysis_finished)
        self.worker.error.connect(self._on_analysis_error)
        self.worker.start()

    def _on_analysis_finished(self, results):
        self.results = results
        self.run_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self._set_status(
            f"✓ Análisis completado — {len(results)} sectores", "#3DA85C"
        )
        self._populate_results_table(results)
        self._populate_patrol_windows(results)
        self.btn_export_excel.setEnabled(bool(results))
        self.btn_export_pdf.setEnabled(bool(results))
        self.btn_add_layer.setEnabled(bool(results))
        self.tabs.setCurrentIndex(2)

    def _on_analysis_error(self, msg):
        self.run_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self._set_status(f"Error: {msg}", "#E8393A")
        QMessageBox.critical(self, "Error en el análisis", msg)

    # ------------------------------------------------------------------
    # Populate results table
    # ------------------------------------------------------------------

    def _populate_results_table(self, results):
        table = self.results_table
        table.setRowCount(len(results))

        n_high = n_med = n_low = 0
        for rank, r in enumerate(results, start=1):
            p = r["priority"]
            if p == "HIGH":   n_high += 1
            elif p == "MEDIUM": n_med += 1
            else: n_low += 1

            sub  = r["sub_scores"]
            vals = [
                str(rank),
                r["district_name"],
                p,
                f"{r['score']:.4f}",
                str(r["crime_count"]),
                f"{sub['lighting']:.3f}",
                f"{sub['transport']:.3f}",
                f"{sub['population']:.3f}",
                f"{sub['cameras']:.3f}",
            ]
            for col, val in enumerate(vals):
                item = QTableWidgetItem(val)
                item.setTextAlignment(Qt.AlignCenter)
                if col == 2:   # Priority column
                    item.setBackground(QColor(COLORS[p]))
                    item.setForeground(QColor("#FFFFFF"))
                    font = QFont()
                    font.setBold(True)
                    item.setFont(font)
                table.setItem(rank - 1, col, item)

        # Update summary bar
        self.lbl_total.setText(f"Total: {len(results)}")
        self.lbl_high.setText(f"ALTA: {n_high}")
        self.lbl_medium.setText(f"MEDIA: {n_med}")
        self.lbl_low.setText(f"BAJA: {n_low}")
        self.lbl_timestamp.setText(
            f"Última ejecución: {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        )

    def _populate_patrol_windows(self, results):
        """Suggest patrol time windows based on temporal analysis."""
        crime_layer = self.cb_crimes.currentLayer()
        if not crime_layer:
            return
        try:
            temporal = compute_temporal_distribution(
                crime_layer,
                date_field  = self.cb_crime_date.currentField() or None,
                time_field  = self.cb_crime_time.currentField() or None,
            )
            windows = suggest_patrol_windows(temporal, top_n=3)
            if windows:
                parts = [f"<b>Franjas de mayor concentración delictiva:</b>"]
                for w in windows:
                    pct = round(w["weight"] * 100, 1)
                    parts.append(f"  {w['label']} ({pct}% del total)")
                night = round(temporal["night_ratio"] * 100, 1)
                parts.append(f"  Ratio nocturno (20:00–06:00): {night}%")
                self.patrol_windows_lbl.setText("   |   ".join(parts[1:]) +
                                                f"   ·   {parts[0]}")
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def _build_metadata(self):
        return {
            "analysis_date":   datetime.now().strftime("%d/%m/%Y %H:%M"),
            "district_layer":  (self.cb_districts.currentLayer() or {}).name() if self.cb_districts.currentLayer() else "–",
            "crime_layer":     (self.cb_crimes.currentLayer() or {}).name()    if self.cb_crimes.currentLayer()    else "–",
            "days_window":     self.spin_days.value(),
            "weights_crimes":  self.weight_sliders["crimes"].value(),
            "weights_lighting":self.weight_sliders["lighting"].value(),
            "weights_transport":self.weight_sliders["transport"].value(),
            "weights_population":self.weight_sliders["population"].value(),
            "weights_cameras": self.weight_sliders["cameras"].value(),
        }

    def _export_excel(self):
        if not self.results:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar Excel", "", "Excel (*.xlsx)"
        )
        if not path:
            return
        try:
            export_excel(self.results, path, self._build_metadata())
            self._set_status(f"✓ Excel guardado: {os.path.basename(path)}", "#3DA85C")
        except Exception as e:
            QMessageBox.critical(self, "Error al exportar", str(e))

    def _export_pdf(self):
        if not self.results:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar PDF", "", "PDF (*.pdf)"
        )
        if not path:
            return

        map_image = None
        if self.chk_include_map.isChecked():
            tmp_img = path.replace(".pdf", "_map_tmp.png")
            try:
                canvas = self.iface.mapCanvas()
                canvas.saveAsImage(tmp_img)
                map_image = tmp_img
            except Exception:
                pass

        try:
            export_pdf(self.results, path, map_image, self._build_metadata())
            self._set_status(f"✓ PDF guardado: {os.path.basename(path)}", "#3DA85C")
        except Exception as e:
            QMessageBox.critical(self, "Error al exportar", str(e))
        finally:
            if map_image and os.path.exists(map_image):
                os.remove(map_image)

    def _add_result_layer(self):
        if not self.results:
            return
        district_layer = self.cb_districts.currentLayer()
        if not district_layer:
            return
        try:
            result_layer = create_result_layer(
                district_layer.crs().toWkt(), self.results
            )
            apply_priority_symbology(result_layer)
            QgsProject.instance().addMapLayer(result_layer)
            self._set_status("✓ Capa PatrolPriority agregada a QGIS", "#3DA85C")
        except Exception as e:
            QMessageBox.critical(self, "Error al agregar capa", str(e))
