"""Hooks de EDMC para EliteTradeBridge (no bloquean EDMC; sin red síncrona en el arranque)."""

from __future__ import annotations

import importlib.util
import os

PLUGIN_NAME = "EliteTradeBridge"
VERSION = "0.1.0"
_HERE = os.path.dirname(os.path.abspath(__file__))
_bridge = None


def _load_bridge_module():
    path = os.path.join(_HERE, "bridge.py")
    spec = importlib.util.spec_from_file_location("etp_elitetradebridge_bridge", path)
    if spec is None or spec.loader is None:
        raise ImportError("No se pudo cargar bridge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _traceback_to_edmc(context):
    try:
        import traceback

        traceback.print_exc()
    except Exception:
        pass


def plugin_start3(plugin_dir):
    global _bridge
    try:
        _bridge = _load_bridge_module()
        _bridge.start_plugin()
    except Exception:
        _bridge = None
        _traceback_to_edmc("plugin_start3")
    return PLUGIN_NAME


def plugin_stop():
    if _bridge is not None:
        try:
            _bridge.stop_plugin()
        except Exception:
            pass


def journal_entry(cmdr, is_beta, system, station, entry, state):
    if _bridge is None:
        return None
    try:
        event = _bridge.build_journal_event(cmdr, system, station, entry, state)
        if event:
            _bridge.get_bridge().enqueue(event, commander=cmdr)
    except Exception:
        try:
            _bridge.log_exception("journal_entry")
        except Exception:
            pass
    return None


def dashboard_entry(cmdr, is_beta, entry):
    if _bridge is None:
        return None
    try:
        event = _bridge.build_dashboard_event(cmdr, entry)
        if event:
            _bridge.get_bridge().enqueue(event, commander=cmdr)
    except Exception:
        try:
            _bridge.log_exception("dashboard_entry")
        except Exception:
            pass
    return None


def cmdr_data(data, is_beta):
    if _bridge is None:
        return None
    try:
        event = _bridge.build_cmdr_data_event(data)
        if event:
            _bridge.get_bridge().enqueue(event)
    except Exception:
        try:
            _bridge.log_exception("cmdr_data")
        except Exception:
            pass
    return None
