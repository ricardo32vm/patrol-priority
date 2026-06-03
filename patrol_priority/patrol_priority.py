# -*- coding: utf-8 -*-
"""
patrol_priority.py  –  PatrolPriority
----------------------------------------
Main plugin class. Registers the plugin with QGIS, creates toolbar
button, menu entry, and manages the dialog lifecycle.
"""

import os
from qgis.PyQt.QtWidgets import QAction, QMessageBox
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtCore import QCoreApplication, Qt
from qgis.core import QgsProject, QgsApplication

from .patrol_priority_dialog import PatrolPriorityDialog


class PatrolPriorityPlugin:
    """QGIS Plugin Implementation."""

    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.actions = []
        self.menu = "PatrolPriority"
        self.toolbar = self.iface.addToolBar("PatrolPriority")
        self.toolbar.setObjectName("PatrolPriorityToolbar")
        self.dialog = None

    # ------------------------------------------------------------------
    # QGIS lifecycle
    # ------------------------------------------------------------------

    def initGui(self):
        """Create the menu entries and toolbar buttons."""
        icon_path = os.path.join(self.plugin_dir, "icons", "patrol_priority.png")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QgsApplication.getThemeIcon("/mActionStart.svg")

        action = QAction(icon, "PatrolPriority", self.iface.mainWindow())
        action.triggered.connect(self.run)
        action.setEnabled(True)
        action.setToolTip("PatrolPriority — Smart Patrol Allocation")

        self.toolbar.addAction(action)
        self.iface.addPluginToMenu(self.menu, action)
        self.actions.append(action)

    def unload(self):
        """Remove the plugin menu item and toolbar icon."""
        for action in self.actions:
            self.iface.removePluginMenu(self.menu, action)
            self.iface.removeToolBarIcon(action)
        del self.toolbar

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def run(self):
        """Opens the PatrolPriority dialog."""
        if self.dialog is None:
            self.dialog = PatrolPriorityDialog(self.iface)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
