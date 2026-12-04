import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from play2evolve import runtime


class RuntimeEnvironmentTests(unittest.TestCase):
    def test_xdotool_probe_detects_broken_wrapper_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            wrapper = Path(tmp) / "xdotool"
            wrapper.write_text('#!/bin/sh\necho "libXtst.so.6: cannot open shared object file" >&2\nexit 127\n')
            wrapper.chmod(0o755)
            ok, detail = runtime.probe_xdotool(str(wrapper))
            self.assertFalse(ok)
            self.assertIn("libXtst.so.6", detail)

    def test_xdotool_probe_runs_version_without_display(self):
        with tempfile.TemporaryDirectory() as tmp:
            wrapper = Path(tmp) / "xdotool"
            wrapper.write_text('#!/bin/sh\n[ "$1" = "--version" ] || exit 2\necho "xdotool version test"\n')
            wrapper.chmod(0o755)
            with patch.dict(os.environ, {"DISPLAY": ""}):
                ok, detail = runtime.probe_xdotool(str(wrapper))
            self.assertTrue(ok)
            self.assertIn("version", detail)

    def test_prepare_environment_is_idempotent_and_keeps_explicit_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            explicit = Path(tmp) / "runtime"
            bench = Path(tmp) / "GameCraft-Bench"
            bench.mkdir()
            with patch.dict(os.environ, {
                "PATH": "/custom/bin",
                "PYTHONPATH": "/custom/python",
                "GAMECRAFT_BENCH_ROOT": str(bench),
                "PLAY2EVOLVE_RUNTIME_DIR": str(explicit),
                "SDL_AUDIODRIVER": "custom-audio",
                "PLAY2EVOLVE_RENDERER": "software",
            }, clear=False):
                first = runtime.prepare_environment()
                second = runtime.prepare_environment()
                self.assertEqual(first["source_root"], second["source_root"])
                self.assertEqual(os.environ["SDL_AUDIODRIVER"], "custom-audio")
                self.assertTrue(explicit.is_dir())
                self.assertEqual(os.stat(explicit).st_mode & 0o777, 0o700)
                pythonpath = os.environ["PYTHONPATH"].split(os.pathsep)
                self.assertIn("/custom/python", pythonpath)
                self.assertEqual(pythonpath.count(str(runtime.source_root() / "src")), 1)
                self.assertEqual(pythonpath.count(str(bench)), 1)
                self.assertEqual(second["renderer"], "software")

    def test_configured_visual_bin_is_added_only_when_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            visual = Path(tmp) / "visual" / "bin"
            visual.mkdir(parents=True)
            with patch.dict(os.environ, {"PATH": "/usr/bin",
                                         "GAMECRAFT_VISUAL_FOCAL_BIN": str(visual)},
                            clear=False):
                runtime.prepare_environment()
                self.assertEqual(os.environ["PATH"].split(os.pathsep)[0], str(visual))


if __name__ == "__main__":
    unittest.main()
