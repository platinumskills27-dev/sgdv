"""Input isolation, time indexing and single-case publication checks. No models loaded."""
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from 算法.src.接口.服务.infer_case import read_case, samples, output, manual_preview, MANUAL_ID, MANUAL_SHA


class DispatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        for name in ['angles.csv', 'fire.csv', 'rgb.mp4', 'OT128.pcap']:
            (self.folder / name).write_bytes(b'test')
        self.case = dict(airport='TEST', batch='fixture', id='01', stand='009')
        (self.folder / 'case.json').write_text(json.dumps(self.case))
        ref = dict(line_id='TEST:009', line_version='v', origin_stop_id=1,
                   origin='FIRST_STOP_CENTERLINE_INTERSECTION', x_axis='OUTBOUND',
                   y_axis='LEFT_FACING_OUTBOUND', z_axis='UP')
        matrix = np.eye(4).tolist()
        self.cal = dict(schema='vdgs.calibration.v1', status='estimated', translation_unit='m',
                        airport='TEST', stand='009', T_stand_from_lidar=matrix,
                        T_stand_from_camera=matrix, T_camera_from_lidar=matrix,
                        camera=dict(K=np.eye(3).tolist(), image_size=[32, 16], distortion=[0]*5),
                        stand_line=dict(frame_id='S', frame_ref=ref, stops=['unused']))
        self.cal_path = self.folder / 'calibration.json'

    def test_binding(self):
        with self.assertRaises(ValueError):
            read_case(self.folder)
        for change in [dict(stand='9'), dict(status='failed'), dict(airport='OTHER'),
                       dict(T_camera_from_lidar=np.diag([-1, -1, 1, 1]).tolist())]:
            self.cal_path.write_text(json.dumps(self.cal | change))
            with self.assertRaises(ValueError):
                read_case(self.folder)
        self.cal_path.write_text(json.dumps(self.cal))
        header, transforms, camera = read_case(self.folder)
        self.assertEqual(header['stand_id'], '009')
        self.assertEqual(set(transforms), {'T_stand_from_camera','T_stand_from_lidar','T_camera_from_lidar'})
        self.assertEqual(set(camera), {'K', 'distortion', 'image_size'})

    def test_manual_binding(self):
        case = dict(zip(('airport', 'batch', 'id', 'stand'), MANUAL_ID))
        cal = dict(mode='manual', status='manual_review', approved=False, stand_line=dict(approved=False))
        for changed in (dict(approved=True), dict(status='estimated'), dict(stand_line=dict(approved=True))):
            with self.assertRaisesRegex(ValueError, 'unrecognized manual'):
                manual_preview(self.folder, case, cal | changed, MANUAL_SHA)
        with self.assertRaisesRegex(ValueError, 'unrecognized manual'):
            manual_preview(self.folder, case, cal, '0'*64)
        with self.assertRaisesRegex(ValueError, 'restricted'):
            manual_preview(self.folder, case | dict(id='02'), cal, MANUAL_SHA)
        with self.assertRaisesRegex(ValueError, 'input mismatch'):
            manual_preview(self.folder, case, cal, MANUAL_SHA)

    def test_publication(self):
        path = self.folder / 'results.jsonl'
        with self.assertRaises(RuntimeError):
            with output(self.folder) as f:
                f.write('partial')
                self.assertFalse(path.exists())
                raise RuntimeError()
        self.assertFalse(path.exists())
        with output(self.folder) as f:
            f.write('complete')
        with self.assertRaises(FileExistsError):
            with output(self.folder) as f:
                f.write('other')
        self.assertEqual(path.read_text(), 'complete')

    def test_causal_pairing(self):
        class Reader:
            count = 900
            def scan(self, i):
                return i

        class Video:
            pos = -1
            def get(self, k):
                return {cv2.CAP_PROP_FRAME_WIDTH:32, cv2.CAP_PROP_FRAME_HEIGHT:16,
                        cv2.CAP_PROP_POS_MSEC:self.pos * 100, cv2.CAP_PROP_FPS:10,
                        cv2.CAP_PROP_FRAME_COUNT:900}[k]
            def grab(self):
                self.pos += 1
                return True
            def isOpened(self):
                return True
            def retrieve(self):
                return True, self.pos

        rows = list(samples(Reader(), Video(), [32, 16]))
        self.assertEqual(len(rows), 450)
        for i, (_, seq, ms, scan, image, src) in enumerate(rows):
            k = 2*i - 1 if i else None
            self.assertEqual((seq, ms, scan, image), (i, 200*i, k, k))
            self.assertEqual((src['lidar_scan_id'], src['video_frame_id']), (k, k))
            self.assertEqual(src['pair_skew_ms'], 50 if i else None)
