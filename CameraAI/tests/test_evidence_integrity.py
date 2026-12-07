"""Regression checks without importing the application or touching operator data."""
import ast
import asyncio
import os
from urllib.parse import quote
from fastapi import HTTPException
import re
import json
import time
import math
from datetime import datetime, timedelta
from types import SimpleNamespace
import unittest
from pathlib import Path
from typing import *
from unittest.mock import Mock, AsyncMock

ROOT = Path(__file__).resolve().parents[1]

def load_function(file, name, **namespace):
    tree = ast.parse((ROOT / file).read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)
    node.decorator_list = []
    scope = dict(globals(), Request=object, **namespace)
    exec(compile(ast.Module(body=[node], type_ignores=[]), file, "exec"), scope)
    return scope[name]

class EvidenceIntegrityTests(unittest.TestCase):
    def test_live_stream_has_bounded_open_read_and_releases_on_disconnect(self):
        cap = Mock()
        cap.isOpened.return_value = True
        cv = SimpleNamespace(VideoCapture=Mock(return_value=cap), CAP_FFMPEG=1900,
                             CAP_PROP_OPEN_TIMEOUT_MSEC=53, CAP_PROP_READ_TIMEOUT_MSEC=54)
        cfg = SimpleNamespace(DEMO_MODE=False, NVR_USER='camera user', NVR_PASSWORD='pass@word:1',
                              NVR_HOST='nvr.example', RTSP_PORT=33554)
        request = SimpleNamespace(is_disconnected=AsyncMock(side_effect=[False, True]))
        stream = load_function('main.py', 'generate_frames', config=cfg, cv2=cv,
                               os=SimpleNamespace(environ={}))
        async def run():
            generator = stream(11, request)
            with self.assertRaises(StopAsyncIteration):
                await generator.__anext__()
            await generator.aclose()
        asyncio.run(run())
        args = cv.VideoCapture.call_args.args
        self.assertIn('camera%20user:pass%40word%3A1@', args[0])
        self.assertEqual(args[2], [53, 5000, 54, 5000])
        cap.release.assert_called_once()

    def test_missing_event_clip_never_uses_sample(self):
        find = load_function("vss_search_engine.py", "find_best_clip_for_event")
        self.assertIsNone(find(1, 1, None, allow_sample=True))

    def test_sample_and_other_channel_are_not_evidence(self):
        find = load_function("vss_search_engine.py", "find_best_clip_for_event")
        self.assertIsNone(find(1, 1, "sample_valid.mp4"))
        self.assertIsNone(find(1, 1, "cameras/cam-002/event.mp4"))
        self.assertEqual(find(1, 1, "cameras/cam-001/event.mp4"), "cameras/cam-001/event.mp4")

    def test_missing_clip_does_not_borrow_neighbour_or_write_database(self):
        conn = Mock()
        conn.cursor.return_value.fetchall.return_value = [("other.mp4",)]
        resolve = load_function("main.py", "_resolve_playable_clip_for_event", get_clip_channel=lambda _: 1,
                                resolve_clip_path=Mock(), synology_storage=Mock(), _find_local_fallback_clip=Mock(return_value="fake.mp4"))
        self.assertIsNone(resolve(conn, {"id": 1, "channel": 1}))
        conn.cursor.assert_not_called()

    def test_remote_reference_does_not_download_or_change(self):
        resolve = load_function("main.py", "_resolve_playable_clip_for_event", get_clip_channel=lambda _: 1)
        self.assertEqual(resolve(Mock(), {"channel": 1, "clip_filename": "cameras/cam-001/real.mp4"}), "cameras/cam-001/real.mp4")

    def test_audio_pending_is_not_peak_or_confirmed_and_has_no_fake_score(self):
        db = Mock()
        db.get_events.return_value = [{"id": 3, "channel": 1, "severity": "high", "event_type": "video_anomaly", "audio_level_db": None}]
        db.get_audio_analysis.return_value = {"status": "video_cooldown"}
        db.get_video_analysis.return_value = None
        fetch = load_function("main.py", "_fetch_enriched_events_sync", database=db,
                              _resolve_playable_clip_for_event=lambda *a, **k: None)
        event = fetch(None, None, False, 10, None)[0]
        self.assertNotIn("Audio peak", event["critic_result"]["criteria_met"])
        self.assertEqual(event["critic_result"]["result"], "unverified")
        self.assertIsNone(event["similarity"])
        self.assertEqual(event["clip_url"], "")

    def parse_record(self, payload):
        tree = ast.parse((ROOT / "dahua_client.py").read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "process_event_block")
        db = Mock()
        db.save_event.return_value = 42
        db.get_event_by_id.return_value = None
        cfg = SimpleNamespace(ACTIVE_CHANNELS=[1], CAMERA_ALERT_RULES={}, ABNORMAL_EVENT_CODES=[],
                              AUDIO_EVENT_CODES=["AudioMutation"], CRITICAL_ANOMALY_CODES=[], is_channel_anomaly=lambda ch, code: code == "AudioMutation")
        scope = dict(globals(), database=db, config=cfg)
        exec(compile(ast.Module(body=[method], type_ignores=[]), "dahua_client.py", "exec"), scope)
        listener = SimpleNamespace(_last_event_per_channel={}, _last_clip_queued={}, last_event_time=0,
                                   total_events_received=0, audio_job_callback=None, broadcast_callback=None)
        scope["process_event_block"](listener, payload)
        return db.save_event.call_args.kwargs

    def test_multiline_json_and_semicolons_are_preserved(self):
        payload = '{\n "name": "person;a=b",\n "count": 2\n}'
        event = self.parse_record("Code=HumanTrait;action=Start;index=0;data=" + payload)
        self.assertEqual(event["metadata_dict"]["data"], {"name": "person;a=b", "count": 2})
        self.assertEqual(event["metadata_dict"]["raw_data"], payload)

    def test_invalid_json_is_preserved_and_marked(self):
        event = self.parse_record("Code=HumanTrait;action=Start;index=0;data={")
        self.assertEqual(event["metadata_dict"]["raw_data"], "{")
        self.assertTrue(event["metadata_dict"]["data_parse_error"])

    def test_missing_audio_measurement_does_not_invent_85db(self):
        event = self.parse_record("Code=AudioMutation;action=Start;index=0")
        self.assertIsNone(event["audio_level_db"])
        self.assertNotIn("85", event["description"])


    def test_unknown_event_returns_404_instead_of_demo(self):
        db = Mock()
        db.get_event_by_id.return_value = None
        detail = load_function("main.py", "get_event_detail", database=db)
        with self.assertRaises(HTTPException) as caught:
            asyncio.run(detail(999, object()))
        self.assertEqual(caught.exception.status_code, 404)

    def test_failed_capture_never_generates_or_updates_evidence(self):
        db = Mock()
        db.get_event_by_id.return_value = {"id": 1, "channel": 1, "clip_filename": None}
        capture = load_function("main.py", "capture_clip_event_api", database=db,
                                get_current_user_allowed_channels=lambda _: None,
                                clip_capture_worker=None)
        with self.assertRaises(HTTPException) as caught:
            asyncio.run(capture(1, object()))
        self.assertEqual(caught.exception.status_code, 409)
        db.update_event_clip.assert_not_called()

    def test_capture_still_enforces_camera_permissions(self):
        db = Mock()
        db.get_event_by_id.return_value = {"id": 1, "channel": 2}
        capture = load_function("main.py", "capture_clip_event_api", database=db,
                                get_current_user_allowed_channels=lambda _: [1], clip_capture_worker=None)
        with self.assertRaises(HTTPException) as caught:
            asyncio.run(capture(1, object()))
        self.assertEqual(caught.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
