"""Thin public launcher; optimization decisions remain in the copied pipeline."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import runpy
import select
import shutil
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request

from .runtime import (benchmark_root, configure_benchmark, godot_binary,
                      prepare_environment, probe_xdotool)

COMMANDS = {
    "initialization": ("game_initialization.agentic", []),
    "refinement": ("gamecraft_training.package", ["--profile", "initialization"]),
    "evolution": ("gamecraft_training.package", ["--profile", "rsi"]),
    "showcase": ("gamecraft_evaluation", ["rsi-showcase"]),
    "evaluate": ("gamecraft_evaluation", []),
    "package": ("game_initialization", []),
    "asg": ("play2evolve.asg", []),
}

# Preserve the preparation copy's commands without changing their meaning.
ALIASES = {"bootstrap": "initialization", "initialize": "refinement", "rsi": "evolution"}


def load_config(path: Path) -> None:
    """Config fills unset environment values; explicit environment wins."""
    config = tomllib.loads(path.read_text())
    if set(config) - {"environment"}:
        raise ValueError("Only the [environment] table is supported")
    for key, value in config.get("environment", {}).items():
        if not isinstance(value, str):
            raise ValueError(f"Config environment value {key} must be a string")
        if key.endswith(("API_KEY", "TOKEN", "PASSWORD")) or key in {"HOME", "CODEX_HOME"}:
            raise ValueError(f"Set {key} in your shell, not in a configuration file")
        os.environ.setdefault(key, value)


def _ldd_missing(binary: str | None) -> list[str]:
    """Return unresolved shared libraries for an ELF executable, if possible."""
    if not binary or not Path(binary).is_file() or not shutil.which("ldd"):
        return []
    try:
        result = subprocess.run(["ldd", binary], capture_output=True, text=True,
                                timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line.strip() for line in result.stdout.splitlines() if "not found" in line]


def _probe_xvfb(binary: str | None) -> tuple[bool, str]:
    """Start an ephemeral Xvfb display and tear it down immediately."""
    if not binary:
        return False, "Xvfb is not installed"
    process = None
    try:
        process = subprocess.Popen(
            [binary, "-displayfd", "1", "-screen", "0", "64x64x24",
             "-nolisten", "tcp"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True)
        assert process.stdout is not None
        ready, _, _ = select.select([process.stdout], [], [], 3.0)
        display = process.stdout.readline().strip() if ready else ""
        if not display:
            process.terminate()
            try:
                _, stderr = process.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                _, stderr = process.communicate()
            return False, (stderr or "").strip() or "Xvfb did not report a display"
        return True, f":{display}"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    finally:
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()


def _probe_http(url: str, timeout: float = 5.0) -> tuple[bool, str]:
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/health", timeout=timeout) as response:
            body = response.read(256).decode("utf-8", "replace")
            return 200 <= response.status < 300, f"HTTP {response.status}: {body[:120]}"
    except (OSError, urllib.error.URLError, TimeoutError) as exc:
        return False, str(exc)


def doctor(*, strict: bool = False) -> int:
    applied = prepare_environment()
    godot = shutil.which(godot_binary())
    tools = {name: shutil.which(binary) for name, binary in {
        "godot": godot_binary(), "ffmpeg": "ffmpeg", "ffprobe": "ffprobe",
        "Xvfb": "Xvfb", "xdotool": "xdotool", "codex": os.getenv("CODEX_BIN", "codex"),
    }.items()}
    modules = {name: importlib.util.find_spec(name) is not None
               for name in ("openai", "httpx", "numpy", "PIL", "cv2", "imageio")}
    bench = benchmark_root(required=False)
    valid_bench = (bench / "gamecraft_bench/verifier/replay.py").is_file()
    # Import the benchmark from the configured checkout, rather than whatever
    # happens to be installed in a shared Python environment.
    benchmark_import = False
    benchmark_error = "not configured"
    if valid_bench:
        try:
            configure_benchmark(bench)
            benchmark_import = importlib.util.find_spec("gamecraft_bench") is not None
            benchmark_error = ""
        except (ImportError, RuntimeError) as exc:
            benchmark_error = str(exc)
    xvfb_ok, xvfb_detail = _probe_xvfb(tools["Xvfb"])
    xdotool_ok, xdotool_detail = probe_xdotool(tools["xdotool"])
    h3_url = os.environ.get("H3_URL")
    h3 = {"configured": bool(h3_url), "ok": None, "detail": "not configured"}
    if h3_url:
        h3["ok"], h3["detail"] = _probe_http(h3_url)
    missing_libs = _ldd_missing(godot)
    checks = {
        "tools": all(tools.values()),
        "python_modules": all(modules.values()),
        "benchmark": valid_bench and benchmark_import,
        "xvfb_probe": xvfb_ok,
        "xdotool_probe": xdotool_ok,
        "godot_shared_libraries": not missing_libs,
        "h3": h3["ok"] if h3["configured"] else (not strict),
    }
    errors = []
    if not checks["tools"]:
        errors.append("install missing executables or set their explicit *_BIN variables")
    if not checks["python_modules"]:
        errors.append("install the package with: python -m pip install -e '.[dev]'")
    if strict and not checks["benchmark"]:
        errors.append("set GAMECRAFT_BENCH_ROOT to a compatible GameCraft-Bench checkout")
    if not checks["xvfb_probe"]:
        errors.append("Xvfb could not start; install X11 runtime libraries and verify PATH")
    if not xdotool_ok:
        errors.append("xdotool could not run: " + xdotool_detail)
    if missing_libs:
        errors.append("Godot has unresolved shared libraries")
    if strict and not checks["h3"]:
        errors.append("H3_URL is missing or its /health endpoint is unreachable")
    report = {
        "ok": not errors,
        "strict": strict,
        "python": sys.version.split()[0],
        "source": str(Path(__file__).resolve().parent),
        "environment": applied,
        "tools": tools,
        "modules": modules,
        "benchmark": str(bench),
        "benchmark_available": valid_bench,
        "benchmark_importable": benchmark_import,
        "benchmark_error": benchmark_error,
        "xvfb": {"ok": xvfb_ok, "detail": xvfb_detail},
        "xdotool": {"ok": xdotool_ok, "detail": xdotool_detail},
        "godot_unresolved_libraries": missing_libs,
        "h3": h3,
        "checks": checks,
        "errors": errors,
        "note": "No model requests, account changes, package installation, or service restarts were performed.",
    }
    print(json.dumps(report, indent=2))
    return 0 if not errors else 1


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="play2evolve",
        description="Play2Evolve — Game Initialization → Game Refinement → Game Evolution",
        epilog="Compatibility aliases: bootstrap → initialization; initialize → refinement; rsi → evolution.")
    parser.add_argument("--config", type=Path, help="Optional TOML environment configuration")
    parser.add_argument("command", choices=[*COMMANDS, "doctor", *ALIASES])
    parser.add_argument("args", nargs=argparse.REMAINDER, help="Arguments forwarded to the existing stage")
    args = parser.parse_args(argv)
    if args.config:
        load_config(args.config)
    if args.command == "doctor":
        strict = "--strict" in args.args
        raise SystemExit(doctor(strict=strict))
    # All stages inherit the same environment contract.  Explicit environment
    # variables still win, so cluster-specific paths remain user-controlled.
    prepare_environment()
    # The public entry defaults to account-based Codex; explicit backend choices win.
    os.environ.setdefault("LLM_BACKEND", "codex")
    os.environ.setdefault("OPTIMIZER_BACKEND", os.environ["LLM_BACKEND"])
    if args.command != "asg" and os.environ.get("GAMECRAFT_BENCH_ROOT"):
        configure_benchmark()
    command = ALIASES.get(args.command, args.command)
    if args.command in ALIASES:
        print(f"Compatibility alias: use 'play2evolve {command}' for this stage.", file=sys.stderr)
    module, prefix = COMMANDS[command]
    if command in ("refinement", "evolution") and any(
            v == "--profile" or v.startswith("--profile=") for v in args.args):
        parser.error("The refinement/evolution command selects its profile; omit --profile")
    sys.argv = ["play2evolve " + command, *prefix, *args.args]
    runpy.run_module(module, run_name="__main__")
