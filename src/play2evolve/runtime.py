"""Runtime discovery and environment setup for the public launcher.

The research workspace happened to provide a number of environment variables
through shell startup files.  That is too fragile for a release: a fresh host
must receive the same Python import path, headless-display defaults and media
runtime settings from one place.  This module deliberately only configures
the current process and its children; it never installs packages or changes a
user's shell configuration.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys


def probe_xdotool(binary: str | None = None) -> tuple[bool, str]:
    """Check the actual executable (including wrapper/library setup) without X."""
    binary = binary or shutil.which("xdotool")
    if not binary:
        return False, "xdotool is not installed"
    try:
        result = subprocess.run([binary, "--version"], capture_output=True,
                                text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    detail = (result.stderr or result.stdout).strip()
    return result.returncode == 0, detail or f"exit code {result.returncode}"


def source_root() -> Path:
    """Return the checkout root when running from a source tree."""
    # ``src/play2evolve/runtime.py`` -> checkout/play2evolve.
    return Path(__file__).resolve().parents[2]


def _prepend_env_path(name: str, entries: list[Path]) -> None:
    current = [item for item in os.environ.get(name, "").split(os.pathsep) if item]
    values: list[str] = []
    for entry in entries:
        value = str(entry.expanduser().resolve())
        if entry.is_dir() and value not in values:
            values.append(value)
    for item in current:
        if item not in values:
            values.append(item)
    if values:
        os.environ[name] = os.pathsep.join(values)


def prepare_environment(*, software_rendering: bool | None = None) -> dict[str, str]:
    """Prepare deterministic child-process defaults and return applied values.

    Paths that are machine-specific remain explicit environment variables.  We
    only add the source tree and a visual-focal checkout when they are present,
    so an installed wheel works without the research workspace.  Software
    rendering is opt-in through ``PLAY2EVOLVE_RENDERER=software``; GPU hosts
    therefore keep their normal renderer unless a headless host requests it.
    """
    root = source_root()
    src = root / "src"
    visual_bin = os.environ.get("GAMECRAFT_VISUAL_FOCAL_BIN")
    candidates = [Path(visual_bin)] if visual_bin else []
    # This is the layout used by the extracted research workspace.  It is a
    # convenience only; a release installation can set the explicit variable.
    candidates.append(root.parent / "tools" / "visual-focal" / "bin")
    _prepend_env_path("PATH", candidates)
    library_path = os.environ.get("GAMECRAFT_LIBRARY_PATH")
    if library_path:
        _prepend_env_path("LD_LIBRARY_PATH", [Path(item) for item in library_path.split(os.pathsep)])
    mesa_driver_path = os.environ.get("GAMECRAFT_MESA_DRIVER_PATH")
    if mesa_driver_path:
        _prepend_env_path("LIBGL_DRIVERS_PATH", [Path(item) for item in mesa_driver_path.split(os.pathsep)])
    python_entries = [src]
    # ``configure_benchmark`` updates this process's ``sys.path``.  Child
    # Godot/replay helpers do not see that mutation, so propagate an explicit
    # checkout through PYTHONPATH as well.  This prevents the intermittent
    # ``ModuleNotFoundError: gamecraft_bench`` seen only on fresh hosts.
    configured_bench = os.environ.get("GAMECRAFT_BENCH_ROOT")
    if configured_bench:
        python_entries.append(Path(configured_bench).expanduser().resolve())
    _prepend_env_path("PYTHONPATH", python_entries)

    configured_runtime_dir = os.environ.get("PLAY2EVOLVE_RUNTIME_DIR")
    if configured_runtime_dir:
        runtime_dir = Path(configured_runtime_dir)
    else:
        inherited = os.environ.get("XDG_RUNTIME_DIR")
        runtime_dir = Path(inherited) if inherited else Path(os.environ.get("TMPDIR", "/tmp")) / "play2evolve-runtime"
    try:
        runtime_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(runtime_dir, 0o700)
        os.environ.setdefault("XDG_RUNTIME_DIR", str(runtime_dir))
    except OSError:
        # Some restricted containers expose a read-only /tmp.  Godot can still
        # run without XDG_RUNTIME_DIR, so do not make an unrelated warning a
        # hard failure here; ``doctor --strict`` reports it explicitly.
        pass

    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    os.environ.setdefault("GODOT_SILENCE_ROOT_WARNING", "1")
    if software_rendering is None:
        software_rendering = os.environ.get("PLAY2EVOLVE_RENDERER", "").lower() in {
            "software", "llvmpipe", "cpu"
        }
    if software_rendering:
        os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
        os.environ.setdefault("MESA_LOADER_DRIVER_OVERRIDE", "llvmpipe")
        os.environ.setdefault("GODOT_RENDERING_METHOD", "gl_compatibility")
        os.environ.setdefault("GODOT_RENDERING_DRIVER", "opengl3")
        os.environ.setdefault("WAYLAND_DISPLAY", "")
    return {
        "source_root": str(root),
        "pythonpath": os.environ.get("PYTHONPATH", ""),
        "path": os.environ.get("PATH", ""),
        "library_path": os.environ.get("LD_LIBRARY_PATH", ""),
        "mesa_driver_path": os.environ.get("LIBGL_DRIVERS_PATH", ""),
        "xdg_runtime_dir": os.environ.get("XDG_RUNTIME_DIR", ""),
        "renderer": "software" if software_rendering else "default",
    }


def benchmark_root(*, required: bool = True) -> Path:
    configured = os.environ.get("GAMECRAFT_BENCH_ROOT")
    if configured:
        root = Path(configured).expanduser().resolve()
    else:
        spec = importlib.util.find_spec("gamecraft_bench")
        root = (Path(spec.origin).resolve().parent.parent if spec and spec.origin
                else (Path.cwd() / "GameCraft-Bench").resolve())
    if required and not (root / "gamecraft_bench/verifier/replay.py").is_file():
        raise RuntimeError("Set GAMECRAFT_BENCH_ROOT to your GameCraft-Bench checkout "
                           "(must contain gamecraft_bench/verifier/replay.py).")
    return root


def configure_benchmark(path: str | Path | None = None) -> Path:
    root = Path(path).expanduser().resolve() if path is not None else benchmark_root()
    if not (root / "gamecraft_bench/verifier/replay.py").is_file():
        raise RuntimeError(f"Invalid GameCraft-Bench checkout: {root}")
    loaded = sys.modules.get("gamecraft_bench")
    if loaded and getattr(loaded, "__file__", None):
        actual = Path(loaded.__file__).resolve().parent.parent
        if actual != root:
            raise RuntimeError(f"GameCraft-Bench already imported from {actual}; requested {root}")
    os.environ["GAMECRAFT_BENCH_ROOT"] = str(root)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return root


def godot_binary() -> str:
    return os.environ.get("GAMECRAFT_BENCH_GODOT_BIN") or shutil.which("godot") or "godot"


def asset_python() -> str:
    return os.environ.get("GAMECRAFT_ASSET_PYTHON") or sys.executable

