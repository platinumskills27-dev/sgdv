"""The visual diagnostic only uses a contemporaneous, detected aircraft box."""
from copy import deepcopy
import unittest

import numpy as np

from 算法.src.接口.服务.visual_case import associated_box, patch


class DiagnosticTests(unittest.TestCase):
    wh = [1280, 720]
    row = dict(status='PARTIAL', track_id='ac-001', t_ms=200,
               source=dict(video_frame_id=1, lidar_scan_id=1, video_ms=100,
                           image_wh_px=wh, pair_skew_ms=50),
               aircraft=dict(category='AIRCRAFT', bbox_2d_source='DETECTED',
                             bbox_2d_xyxy_px=[0, 0, 120, 70]))

    def test_crop_and_exclusions(self):
        box = associated_box(self.row, self.wh)
        self.assertEqual(patch(np.zeros((720, 1280, 3), np.uint8), box).shape, (224, 224, 3))
        for change in [dict(bbox_2d_source='PROJECTED'), dict(category='NOSE_WHEEL_GROUP'),
                       dict(bbox_2d_xyxy_px=None), dict(bbox_2d_xyxy_px=[-1, 0, 130, 70])]:
            r = deepcopy(self.row)
            r['aircraft'].update(change)
            self.assertIsNone(associated_box(r, self.wh))
        for change in [dict(status='NO_TARGET'), dict(track_id=None), dict(aircraft=None)]:
            self.assertIsNone(associated_box(self.row | change, self.wh))

    def test_stale_and_missing(self):
        r = deepcopy(self.row)
        r['source']['video_frame_id'] = None
        self.assertIsNone(associated_box(r, self.wh))
        with self.assertRaises(ValueError):
            associated_box(self.row | dict(t_ms=400), self.wh)
