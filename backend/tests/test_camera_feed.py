"""The live grab must not wait on a capture conversion."""

import unittest
from unittest import mock

import numpy as np

from app.services.camera_feed import CameraFeedService


class _Image:
    def GetArray(self):
        return np.zeros((4, 4, 3), np.uint8)


class _Converter:
    def __init__(self, service: CameraFeedService):
        self.service = service
        self.saw_detached = False

    def Convert(self, _grab):
        self.saw_detached = self.service._result is None
        return _Image()


class _Grab:
    def __init__(self):
        self.released = False

    def Release(self):
        self.released = True


class CaptureFrameTests(unittest.TestCase):
    def test_convert_runs_after_the_grab_result_is_detached(self):
        service = CameraFeedService()
        grab = _Grab()
        service._result = grab
        service._result_id = 7
        converter = _Converter(service)
        with mock.patch("app.services.camera_feed._converter", return_value=converter):
            frame_id, frame = service.capture_frame()
        self.assertEqual(frame_id, 7)
        self.assertEqual(frame.shape, (4, 4, 3))
        self.assertTrue(converter.saw_detached)
        self.assertTrue(grab.released)
        self.assertIsNone(service._result)


if __name__ == "__main__":
    unittest.main()
