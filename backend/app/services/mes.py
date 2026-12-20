"""MES vehicle intake.

Production MES connects as a TCP client and pushes one UTF-8 XML message per vehicle.
Simulator mode builds the same XML locally and sends it through the same mapper, so a
later switch to the real MES keeps the mapping, trigger lookup, and stored fields.
"""

from __future__ import annotations

import socket
import threading
import time
from datetime import datetime, timezone
from typing import Any
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from app.services.mes_settings import read_mes_settings

MAX_MESSAGE_BYTES = 64 * 1024
READ_TIMEOUT_SECONDS = 5.0


class MesError(ValueError):
    pass


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1]


def _parse_xml(xml_text: str) -> ElementTree.Element:
    text = (xml_text or "").strip()
    if not text:
        raise MesError("MES message is empty")
    try:
        return ElementTree.fromstring(text)
    except ElementTree.ParseError as exc:
        raise MesError(f"MES message is not valid XML: {exc}") from exc


def element_json(node: ElementTree.Element) -> Any:
    children = list(node)
    if not children:
        return (node.text or "").strip()
    data: dict[str, Any] = {}
    for child in children:
        key = _local(child.tag)
        value = element_json(child)
        if key in data:
            existing = data[key]
            if not isinstance(existing, list):
                data[key] = [existing]
            data[key].append(value)
        else:
            data[key] = value
    return data


def xml_to_json(xml_text: str) -> dict[str, Any]:
    root = _parse_xml(xml_text)
    return {_local(root.tag): element_json(root)}


def _path_value(root: ElementTree.Element, path: str) -> str:
    parts = [part for part in str(path or "").replace("/", ".").split(".") if part]
    if not parts:
        return ""
    node: ElementTree.Element | None = root
    if _local(root.tag) == parts[0]:
        parts = parts[1:]
    for part in parts:
        if node is None:
            return ""
        node = next((child for child in node if _local(child.tag) == part), None)
    if node is None:
        return ""
    return (node.text or "").strip()


FIELD_ALIASES = {
    "vin": {"vin", "vehicleid", "chassis", "chassisno"},
    "colour": {"color", "colour", "paint", "paintcolor", "paintcolour"},
    "traceId": {"traceid", "trace", "trace_id"},
    "vsn": {"vsn"},
}


def xml_paths(xml_text: str) -> list[dict[str, str]]:
    """Leaf element paths in the sample XML, used to keep mapping aligned with that XML."""
    root = _parse_xml(xml_text)
    found: list[dict[str, str]] = []

    def walk(node: ElementTree.Element, prefix: str) -> None:
        name = _local(node.tag)
        path = f"{prefix}.{name}" if prefix else name
        children = list(node)
        if not children:
            found.append({"path": path, "name": name, "value": (node.text or "").strip()})
            return
        for child in children:
            walk(child, path)

    walk(root, "")
    return found


def _alias_key(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


def align_mapping(xml_text: str, mapping: dict[str, Any] | None = None) -> dict[str, Any]:
    """Keep each mapping path on the current sample XML, and point a missing path at the matching field."""
    paths = xml_paths(xml_text)
    present = {item["path"] for item in paths}
    current = mapping if isinstance(mapping, dict) else {}
    aligned: dict[str, str] = {}
    for key in ("vin", "colour", "traceId", "vsn"):
        path = str(current.get(key) or "").strip()
        if path and path in present:
            aligned[key] = path
            continue
        aliases = {_alias_key(alias) for alias in FIELD_ALIASES[key]}
        match = next((item for item in paths if _alias_key(item["name"]) in aliases), None)
        aligned[key] = match["path"] if match else path
    return {"mapping": aligned, "paths": paths, "json": xml_to_json(xml_text)}


def map_xml(xml_text: str, mapping: dict[str, Any] | None = None) -> dict[str, Any]:
    """Map one MES XML message to the vehicle fields used by a trigger."""
    settings_mapping = mapping if isinstance(mapping, dict) else read_mes_settings()["mapping"]
    root = _parse_xml(xml_text)
    mapped = {key: _path_value(root, str(settings_mapping.get(key) or "")) for key in ("vin", "colour", "traceId", "vsn")}
    if not mapped["vin"]:
        raise MesError("MES message has no VIN")
    if not mapped["colour"]:
        raise MesError("MES message has no colour")
    return {
        **mapped,
        "json": xml_to_json(xml_text),
        "mapped": dict(mapped),
        "xml": xml_text.strip(),
    }


def sample_xml(vin: str, colour: str, trace_id: str, vsn: str) -> str:
    return (
        "<PaintDetection>\n"
        f"  <VIN>{escape(vin)}</VIN>\n"
        f"  <Color>{escape(colour)}</Color>\n"
        f"  <TraceID>{escape(trace_id)}</TraceID>\n"
        f"  <VSN>{escape(vsn)}</VSN>\n"
        "</PaintDetection>"
    )


class MesService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._server: socket.socket | None = None
        self._bound: tuple[str, int] | None = None
        self._status = {"listening": False, "message": "Starting", "host": "", "port": 0}
        self._latest: dict[str, Any] | None = None
        self._sequence = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="mes", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._close_server()
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    def restart(self) -> None:
        self._close_server()

    def status(self) -> dict[str, Any]:
        with self._lock:
            latest = dict(self._latest) if self._latest else None
            return {**self._status, "latest": latest, "settings": read_mes_settings()}

    def latest(self) -> dict[str, Any] | None:
        with self._lock:
            return dict(self._latest) if self._latest else None

    def accept_xml(self, xml_text: str, source: str) -> dict[str, Any]:
        mapped = map_xml(xml_text, read_mes_settings()["mapping"])
        record = {
            **mapped,
            "source": source,
            "receivedAt": datetime.now(timezone.utc).isoformat(),
        }
        with self._lock:
            self._latest = record
        return record

    def vehicle_for_trigger(self) -> dict[str, Any]:
        settings = read_mes_settings()
        if settings["source"] == "simulator":
            return self._simulate(settings)
        latest = self.latest()
        if latest is None:
            raise MesError("No MES vehicle has been received")
        return latest

    def _simulate(self, settings: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            index = self._sequence
            self._sequence += 1
        xml_text = self._simulator_xml(settings, index)
        return self.accept_xml(xml_text, "simulator")

    def _simulator_xml(self, settings: dict[str, Any], index: int) -> str:
        if index % 3 == 0:
            return str(settings.get("sampleXml") or "")
        colours = self._master_names()
        stamp = datetime.now().strftime("%H%M%S")
        vin = f"MG{stamp}{index:04d}"[-13:]
        trace_id = f"TRC{stamp}{index:04d}"
        vsn = f"VSN{index:05d}"
        if index % 3 == 2 or not colours:
            colour = "MismatchColour"
        else:
            colour = colours[index % len(colours)]
        return sample_xml(vin, colour, trace_id, vsn)

    @staticmethod
    def _master_names() -> list[str]:
        try:
            from app.services.colour.masters import current_masters

            return [master.name for master in current_masters() if master.name]
        except Exception:
            return []

    def _set_status(self, listening: bool, message: str, host: str = "", port: int = 0) -> None:
        with self._lock:
            self._status = {"listening": listening, "message": message, "host": host, "port": port}

    def _close_server(self) -> None:
        server = self._server
        self._server = None
        self._bound = None
        if server is not None:
            try:
                server.close()
            except OSError:
                pass

    def _run(self) -> None:
        while not self._stop.is_set():
            settings = read_mes_settings()
            host = settings["host"]
            port = int(settings["port"])
            if self._server is None or self._bound != (host, port):
                self._close_server()
                try:
                    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    server.bind((host, port))
                    server.listen(8)
                    server.settimeout(1.0)
                    self._server = server
                    self._bound = (host, port)
                    self._set_status(True, "", host, port)
                    print(f"MES receiver listening on {host}:{port}", flush=True)
                except OSError as exc:
                    self._set_status(False, f"Cannot listen on {host}:{port} ({exc})", host, port)
                    self._stop.wait(2.0)
                    continue
            server = self._server
            if server is None:
                continue
            try:
                client, _addr = server.accept()
            except socket.timeout:
                continue
            except OSError:
                if self._stop.is_set():
                    return
                self._close_server()
                continue
            threading.Thread(target=self._serve, args=(client,), name="mes-client", daemon=True).start()

    def _serve(self, client: socket.socket) -> None:
        try:
            client.settimeout(READ_TIMEOUT_SECONDS)
            chunks: list[bytes] = []
            size = 0
            while size < MAX_MESSAGE_BYTES:
                try:
                    piece = client.recv(4096)
                except socket.timeout:
                    break
                if not piece:
                    break
                chunks.append(piece)
                size += len(piece)
                buffered = b"".join(chunks)
                if b"</" in buffered and buffered.rstrip().endswith(b">"):
                    # One MES message is one XML document. Stop once the root has closed.
                    if buffered.count(b"<") >= 2 and buffered.rstrip().endswith(b">"):
                        text = buffered.decode("utf-8", errors="replace")
                        if text.strip().endswith(">"):
                            try:
                                ElementTree.fromstring(text.strip())
                                break
                            except ElementTree.ParseError:
                                pass
            raw = b"".join(chunks)
            if not raw:
                client.sendall(b"ERR empty message\n")
                return
            if len(raw) >= MAX_MESSAGE_BYTES:
                client.sendall(b"ERR message too large\n")
                return
            xml_text = raw.decode("utf-8")
            self.accept_xml(xml_text, "live")
            client.sendall(b"OK\n")
        except Exception as exc:
            try:
                client.sendall(f"ERR {exc}\n".encode("utf-8", errors="replace"))
            except OSError:
                pass
            print(f"MES message rejected: {exc}", flush=True)
        finally:
            try:
                client.close()
            except OSError:
                pass
            time.sleep(0)


_service = MesService()


def start_mes() -> None:
    _service.start()


def stop_mes() -> None:
    _service.stop()


def restart_mes() -> None:
    _service.restart()


def mes_status() -> dict[str, Any]:
    return _service.status()


def vehicle_for_trigger() -> dict[str, Any]:
    return _service.vehicle_for_trigger()


def accept_xml(xml_text: str, source: str = "live") -> dict[str, Any]:
    return _service.accept_xml(xml_text, source)


def apply_mes(values: dict[str, Any]) -> dict[str, Any]:
    """Attach the current MES vehicle unless this trigger already carries one."""
    if values.get("mesApplied"):
        return values
    try:
        vehicle = vehicle_for_trigger()
    except MesError as exc:
        return {
            **values,
            "vin": str(values.get("vin") or "MES unavailable"),
            "colour": "",
            "finish": str(values.get("finish") or ""),
            "mesError": str(exc),
            "mesApplied": True,
        }
    except Exception as exc:
        return {
            **values,
            "vin": str(values.get("vin") or "MES unavailable"),
            "colour": "",
            "finish": str(values.get("finish") or ""),
            "mesError": f"MES lookup failed: {exc}",
            "mesApplied": True,
        }
    return {
        **values,
        "vin": vehicle["vin"],
        "colour": vehicle["colour"],
        "finish": "",
        "traceId": vehicle.get("traceId") or "",
        "vsn": vehicle.get("vsn") or "",
        "mes": vehicle.get("mapped") or {},
        "mesJson": vehicle.get("json") or {},
        "mesXml": vehicle.get("xml") or "",
        "mesApplied": True,
        "mesError": "",
    }
