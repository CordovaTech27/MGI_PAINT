"""End-to-end check of the colour hook with the real MongoDB and trigger service (no camera, no PLC).

    py -3.10 tests/integration_colour_flow.py [path-to-image]

A sample image stands in for the camera frame and the captures go to a temporary folder. It enrols a
master from the frame, fires triggers through `submit_trigger`, waits for the colour check, prints what
the inspection and the Home state contain, and removes everything it created.
"""

import shutil
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

import bson
import cv2

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.database import close_mongo, connect_mongo, get_db  # noqa: E402
from app.services import camera_feed, captures, triggers  # noqa: E402
from app.services.colour import analysis as colour_analysis  # noqa: E402
from app.services.colour import check, masters  # noqa: E402
from app.services.colour.settings import engine_settings, read_colour_settings  # noqa: E402

VIN = "ITEST123"
MASTER = "ITEST Colour"


def wait_for_result(inspection_id: str, timeout: float = 30.0) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        latest = triggers.trigger_state()["latest"]
        if latest and latest["id"] == inspection_id and latest["status"] != "pending":
            return latest
        time.sleep(0.05)
    raise SystemExit(f"no colour result for {inspection_id} within {timeout:.0f}s")


def main() -> None:
    default_image = next((BACKEND.parents[1] / "image").glob("*.bmp"), None)
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else default_image
    if path is None or not path.is_file():
        raise SystemExit("give a sample image")
    frame = cv2.imread(str(path), cv2.IMREAD_COLOR)
    tmp = Path(tempfile.mkdtemp(prefix="colour-flow-"))
    connect_mongo()
    masters.ensure_indexes()
    try:
        es = engine_settings(read_colour_settings(), "hood")
        reading = check.read_frame(frame, es, [])
        if not reading["ok"]:
            raise SystemExit(f"the hood circle cannot be read on this image: {reading['message']}")
        kind = reading["finish"].lower()  # only used to pick a "wrong finish" below; a master has no finish
        masters.create({"name": MASTER, "lab": reading["lab"]}, "itest")
        print(f"enrolled {MASTER} lab {reading['lab']} (measured finish {reading['finish']}, grain {reading['grain']})")

        # camera_feed leaves cv2 empty when pypylon is not installed; the JPEG encoding needs it
        with mock.patch.object(captures, "capture_frame", lambda: (1, frame)), \
                mock.patch.object(captures, "resolved_path", lambda _key: tmp), \
                mock.patch.object(camera_feed, "cv2", cv2):
            triggers.start_triggers()
            for label, finish in (("expected finish", reading["finish"]), ("wrong finish", "Candy" if kind == "pearl" else "Pearl")):
                started = time.perf_counter()
                record = triggers.submit_trigger({"vin": VIN, "colour": MASTER, "finish": finish, "position": "hood"}, "manual")
                answered = (time.perf_counter() - started) * 1000
                latest = wait_for_result(record["id"])
                result = latest["result"]
                print(f"[{label}] trigger answered in {answered:.0f} ms, status {record['status']!r} -> {latest['status']!r} "
                      f"after {(time.perf_counter() - started) * 1000:.0f} ms")
                print(f"    finish {result['finish']}, colour {result['colour']}, dE {result['deltaE']}, grain {result['grain']}, "
                      f"validity {result['validity']['status']}, reason {result['reason']!r}")
                analysis = Path(result.get("analysisImage") or "")
                print(f"    analysis picture: {analysis.name} exists={analysis.is_file()}")
                measured, delta = result.get("measured"), result.get("delta")
                print(f"    measured lab {measured and measured['lab']} lch {measured and measured['lch']} hex {measured and measured['hex']}")
                print(f"    delta vs {result['master'] and result['master']['name']}: {delta}")
                stored = colour_analysis.get(record["id"])
                if stored is None:
                    raise SystemExit("no analysis was stored in the inspection")
                whole = get_db().inspections.find_one({"_id": record["id"]})  # ONE document: trigger + result + analysis
                print(f"    inspection document keys: {sorted(whole)}")
                if "analysis" in (latest or {}):
                    raise SystemExit("the live state must not carry the long analysis")
                crop = Path((stored["images"] or {}).get("circleCrop") or "")
                print(f"    colour_analysis: {len(bson.encode(stored))} bytes, revision {stored['revision']}, "
                      f"camera {stored['frame']['camera']}, crop {crop.name} exists={crop.is_file()}")
                print(f"    ranking {[(r['name'], r['deltaE00']) for r in stored['match']['ranking']]}, "
                      f"grain {stored['texture']['grain']} vs {stored['texture']['threshold']} -> {stored['texture']['decision']}")
            captures._jobs.join()  # let the capture files finish before the folder is removed
    finally:
        removed = get_db().inspections.delete_many({"vin": VIN}).deleted_count
        for doc in get_db().colour_masters.find({"name": MASTER}):
            masters.delete(str(doc["_id"]))
        shutil.rmtree(tmp, ignore_errors=True)
        close_mongo()
        print(f"cleaned up: {removed} inspections, master {MASTER}")


if __name__ == "__main__":
    main()
