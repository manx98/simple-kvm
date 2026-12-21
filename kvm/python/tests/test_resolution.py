import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

import video


class ResolutionTests(unittest.TestCase):
    def test_request_validation(self):
        file = Path(__file__).resolve().parents[1] / '__main__.py'
        spec = importlib.util.spec_from_file_location('kvm_entry', str(file))
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        self.assertEqual(app.parse_size('1920x1080'), (1920, 1080))
        for value in ('12x8', '99999x99999', '1920×1080', True, [], None):
            with self.assertRaises(ValueError):
                app.parse_size(value)

    def test_v4l2_does_not_silently_substitute_a_selected_resolution(self):
        def camera(fd, command, data):
            if command != 5:
                raise AssertionError('Should stop before allocating capture buffers')
            self.assertEqual(tuple(data.fmt.raw[:2]), (1920, 1080))
            data.fmt.raw[0], data.fmt.raw[1] = 1280, 720
            return data
        with patch.object(video,'open_node',return_value=99), \
             patch.object(video,'ioctl',side_effect=camera), \
             patch.object(video.os,'close') as close:
            with self.assertRaises(OSError):
                video.Feed.__new__(video.Feed).capture('/dev/video9',(1920,1080),20,True)
            close.assert_called_once_with(99)
