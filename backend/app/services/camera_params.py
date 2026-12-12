"""Basic camera features, as in pylon Viewer: exposure, gain, white balance, gamma, ...

Values saved in Settings are written to the camera when it is opened and whenever they
change. Features with nothing saved keep whatever the camera already has.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

AUTO_MODES = ("Off", "Once", "Continuous")


def ensure_pylon_dll_path() -> None:
    """Make Basler Runtime DLLs findable for pypylon (_genicam / _pylon) on Windows."""
    candidates: list[Path] = []
    root = os.environ.get("PYLON_ROOT", "").strip()
    if root:
        candidates.append(Path(root) / "Runtime" / "x64")
        candidates.append(Path(root) / "Runtime")
    candidates.extend(
        [
            Path(r"C:\Program Files\Basler\pylon\Runtime\x64"),
            Path(r"C:\Program Files\Basler\pylon\Runtime"),
            Path(r"C:\Program Files (x86)\Basler\pylon\Runtime\x64"),
        ]
    )
    for folder in candidates:
        if not folder.is_dir():
            continue
        path = str(folder)
        os.environ["PATH"] = path + os.pathsep + os.environ.get("PATH", "")
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(path)
            except OSError:
                pass
        break


def _genicam() -> Any:
    """Import genicam after the Runtime path is on PATH (lazy; survives early imports)."""
    global _genicam_mod
    if _genicam_mod is not None:
        return _genicam_mod
    ensure_pylon_dll_path()
    try:
        from pypylon import genicam as genicam_mod
    except ImportError:  # pragma: no cover - machines without the Basler SDK
        return None
    _genicam_mod = genicam_mod
    return _genicam_mod


_genicam_mod: Any = None


@dataclass(frozen=True)
class Param:
    key: str
    nodes: tuple[str, ...]  # GenICam node names, ace 2 (SFNC 2) name first
    kind: str  # "number" | "enum" | "bool"
    selector: tuple[str, str] | None = None  # (selector node, entry) to set before access
    auto: str | None = None  # auto feature that has to be Off before this can be written


# Ordered: auto modes before the values they control, the frame-rate switch before the rate.
PARAMS: tuple[Param, ...] = (
    Param("exposureAuto", ("ExposureAuto",), "enum"),
    Param("exposureUs", ("ExposureTime", "ExposureTimeAbs"), "number", auto="exposureAuto"),
    Param("gainAuto", ("GainAuto",), "enum"),
    Param("gainDb", ("Gain",), "number", auto="gainAuto"),
    Param("balanceWhiteAuto", ("BalanceWhiteAuto",), "enum"),
    Param("balanceRed", ("BalanceRatio", "BalanceRatioAbs"), "number", ("BalanceRatioSelector", "Red"), "balanceWhiteAuto"),
    Param("balanceGreen", ("BalanceRatio", "BalanceRatioAbs"), "number", ("BalanceRatioSelector", "Green"), "balanceWhiteAuto"),
    Param("balanceBlue", ("BalanceRatio", "BalanceRatioAbs"), "number", ("BalanceRatioSelector", "Blue"), "balanceWhiteAuto"),
    Param("gamma", ("Gamma",), "number"),
    Param("blackLevel", ("BlackLevel",), "number"),
    Param("frameRateLimit", ("AcquisitionFrameRateEnable",), "bool"),
    Param("frameRate", ("AcquisitionFrameRate", "AcquisitionFrameRateAbs"), "number"),
)
PARAM_KEYS = tuple(param.key for param in PARAMS)
AUTO_KEYS = tuple(param.key for param in PARAMS if param.key.endswith("Auto"))


def dependents(auto_key: str) -> list[str]:
    return [param.key for param in PARAMS if param.auto == auto_key]


def _error(exc: Exception) -> str:
    text = str(exc).strip()
    return (text.splitlines()[0] if text else "Camera error")[:120]


def _node(nodemap: Any, param: Param) -> Any:
    genicam = _genicam()
    if genicam is None:
        return None
    if param.selector:
        selector = nodemap.GetNode(param.selector[0])
        if selector is None or not genicam.IsWritable(selector):
            return None
        if param.selector[1] not in selector.Symbolics:
            return None
        selector.Value = param.selector[1]
    for name in param.nodes:
        node = nodemap.GetNode(name)
        if node is not None and genicam.IsAvailable(node):
            return node
    return None


def _round(value: Any) -> Any:
    return round(value, 4) if isinstance(value, float) else value


def describe(camera: Any) -> dict[str, dict[str, Any]]:
    """Current value, range and options of every feature the camera has."""
    genicam = _genicam()
    if genicam is None:
        return {}
    nodemap = camera.GetNodeMap()
    controls: dict[str, dict[str, Any]] = {}
    for param in PARAMS:
        try:
            node = _node(nodemap, param)
            if node is None or not genicam.IsReadable(node):
                continue
            info: dict[str, Any] = {"value": _round(node.Value), "writable": bool(genicam.IsWritable(node))}
            if param.kind == "enum":
                info["options"] = [mode for mode in AUTO_MODES if mode in node.Symbolics]
            elif param.kind == "number":
                info["min"], info["max"] = _round(node.Min), _round(node.Max)
                if isinstance(node.Value, int):
                    info["inc"] = node.Inc
            controls[param.key] = info
        except Exception:
            continue
    return controls


def _auto_mode(nodemap: Any, auto_key: str) -> str | None:
    genicam = _genicam()
    if genicam is None:
        return None
    param = next(param for param in PARAMS if param.key == auto_key)
    node = _node(nodemap, param)
    return str(node.Value) if node is not None and genicam.IsReadable(node) else None


def _fit(node: Any, value: float) -> float | int:
    value = min(max(value, node.Min), node.Max)
    if isinstance(node.Value, int):
        inc = node.Inc or 1
        return int(node.Min + round((value - node.Min) / inc) * inc)
    return float(value)


def apply(camera: Any, values: dict[str, Any]) -> dict[str, str]:
    """Write the given values to the camera; returns an error per feature that failed."""
    genicam = _genicam()
    if genicam is None:
        return {key: "Basler pylon SDK not available" for key, value in values.items() if value is not None}
    nodemap = camera.GetNodeMap()
    errors: dict[str, str] = {}
    for param in PARAMS:
        value = values.get(param.key)
        if value is None:
            continue
        if param.auto and values.get(param.auto) not in (None, "Off"):
            continue  # the auto function sets this value itself
        try:
            if param.auto and param.auto not in values and _auto_mode(nodemap, param.auto) not in (None, "Off"):
                errors[param.key] = "Locked while auto is on"
                continue
            node = _node(nodemap, param)
            if node is None:
                errors[param.key] = "Not available on this camera"
                continue
            if not genicam.IsWritable(node):
                errors[param.key] = "Locked while auto is on" if param.auto else "Not writable right now"
                continue
            if param.kind == "number":
                node.Value = _fit(node, float(value))
            elif param.kind == "bool":
                node.Value = bool(value)
            elif value in node.Symbolics:
                node.Value = str(value)
            else:
                errors[param.key] = f"{value} is not supported"
        except Exception as exc:
            errors[param.key] = _error(exc)
    return errors
