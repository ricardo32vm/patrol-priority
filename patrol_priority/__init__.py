# -*- coding: utf-8 -*-
"""
PatrolPriority - Smart Patrol Allocation for QGIS
Initializes the plugin when QGIS loads it.
"""


def classFactory(iface):
    """Entry point called by QGIS to load the plugin."""
    from .patrol_priority import PatrolPriorityPlugin
    return PatrolPriorityPlugin(iface)
