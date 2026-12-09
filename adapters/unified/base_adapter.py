# -*- coding: utf-8 -*-
"""
adapters/base_adapter.py (Python 3.8+)
Unified protocol for all four traffic engineering software adapters
(ArcGIS 10.8, TransCAD 6.0, VISSIM 2026 Student, Synchro 11).
"""
import os
import json

class AdapterGateError(RuntimeError):
    """Explicit gate failure raised by any software adapter (never uses assert)."""
    def __init__(self, software, code, message, context=None):
        super().__init__(f"[{code}] ({software}) {message}")
        self.software = software
        self.code = code
        self.message = message
        self.context = context or {}

    def to_dict(self):
        return {
            "software": self.software,
            "code": self.code,
            "message": self.message,
            "context": self.context,
        }

class BaseTrafficAdapter(object):
    """Base contract implemented by ArcGISAdapter, TransCADAdapter, VISSIMAdapter, SynchroAdapter."""
    software_name = "Generic"

    def __init__(self, profile=None):
        self.profile = profile or {}

    def _get_machine_path(self, key):
        if isinstance(self.profile, dict):
            return self.profile.get("machine_paths", {}).get(key, "")
        return getattr(self.profile, "machine_paths", {}).get(key, "")

    def preflight(self):
        raise NotImplementedError

    def validate_inputs(self, *args, **kwargs):
        raise NotImplementedError

    def verify_outputs(self, *args, **kwargs):
        raise NotImplementedError
