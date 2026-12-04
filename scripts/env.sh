#!/usr/bin/env bash
# Source this file before invoking stage commands from a source checkout.
# It is intentionally free of credentials and does not install or start any
# service.  The Python launcher repeats these settings for child processes.
set -euo pipefail

PLAY2EVOLVE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PLAY2EVOLVE_ROOT
export PYTHONPATH="$PLAY2EVOLVE_ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
export PATH="$PLAY2EVOLVE_ROOT/.venv/bin${PATH:+:$PATH}"
export SDL_AUDIODRIVER="${SDL_AUDIODRIVER:-dummy}"
export GODOT_SILENCE_ROOT_WARNING="${GODOT_SILENCE_ROOT_WARNING:-1}"
export PLAY2EVOLVE_RUNTIME_DIR="${PLAY2EVOLVE_RUNTIME_DIR:-${TMPDIR:-/tmp}/play2evolve-runtime}"

# Set PLAY2EVOLVE_RENDERER=software on headless hosts that do not provide a
# working GPU/OpenGL stack.  Leave it unset on GPU hosts to retain acceleration.
if [[ "${PLAY2EVOLVE_RENDERER:-}" == "software" ]]; then
  export LIBGL_ALWAYS_SOFTWARE="${LIBGL_ALWAYS_SOFTWARE:-1}"
  export MESA_LOADER_DRIVER_OVERRIDE="${MESA_LOADER_DRIVER_OVERRIDE:-llvmpipe}"
  export GODOT_RENDERING_METHOD="${GODOT_RENDERING_METHOD:-gl_compatibility}"
  export GODOT_RENDERING_DRIVER="${GODOT_RENDERING_DRIVER:-opengl3}"
  export WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-}"
fi
