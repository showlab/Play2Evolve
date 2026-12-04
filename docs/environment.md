# Reproducible runtime environment

Play2Evolve has one environment contract for Initialization, Refinement,
Evolution, Showcase and evaluation.  The `play2evolve` launcher calls
`play2evolve.runtime.prepare_environment()` before dispatching to a stage.  The
source-checkout wrapper in `scripts/play2evolve` applies the same contract
before Python starts.

## Required host inputs

Set paths explicitly on each host instead of relying on shell startup files:

```bash
export GAMECRAFT_BENCH_ROOT=/opt/GameCraft-Bench
export GAMECRAFT_BENCH_GODOT_BIN=/opt/godot/godot
export GAMECRAFT_VISUAL_FOCAL_BIN=/opt/visual-focal/bin  # Xvfb/xdotool, optional
# Only needed when the bundle does not use system libraries:
export GAMECRAFT_LIBRARY_PATH=/opt/visual-focal/root/usr/lib/x86_64-linux-gnu
export GAMECRAFT_MESA_DRIVER_PATH=/opt/mesa/usr/lib/x86_64-linux-gnu/dri
export H3_URL=http://gpu-host:30010
```

Install the versions in `requirements.lock`, then run `play2evolve doctor
--strict`.  A successful gate is a prerequisite for a long job.  `doctor`
starts and stops a temporary Xvfb display; it does not leave a display server,
Codex process, H3 process or GPU allocation behind.

## Headless rendering

On a CPU-only or driver-incompatible host, opt into the isolated software
path:

```bash
export PLAY2EVOLVE_RENDERER=software
play2evolve doctor --strict
```

This sets llvmpipe and Godot compatibility-rendering variables for child
processes only.  GPU hosts should leave the variable unset.  If an Xvfb bundle
uses private shared libraries, point `GAMECRAFT_VISUAL_FOCAL_BIN` at its
launcher and set the explicit library variables above; do not copy those
libraries into the Python package.

## External services and credentials

H3 is an HTTP dependency, not part of this repository.  The client checks its
health endpoint but never starts it or stores model weights.  Codex uses the
user's locally authenticated CLI; credentials stay in `CODEX_HOME` or the
provider's own store and are never accepted in TOML configuration.  The
environment example intentionally contains URLs and paths only.

## Reproducibility record

For every published run, save the JSON output of `doctor --strict` together
with the repository commit, `requirements.lock`, benchmark revision, Godot
version, H3 URL/model/step configuration, and the selected provider/model.
This makes a failure attributable to a changed host rather than to an
unrecorded shell session.
