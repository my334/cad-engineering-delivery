"""On-demand CAD launcher. Never installs packages into the calling interpreter."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv

SCRIPTS = Path(__file__).resolve().parent
ASSETS = SCRIPTS.parent / "assets" / "companion"
COMMANDS = {
    "check": ("companion.py",),
    "plan": ("draw_from_order.py", "--backend", "cadplan"),
    "dxf": ("draw_from_order.py", "--backend", "ezdxf"),
    "draft": ("draft.py",),
    "prepare": ("prepare_order.py",),
    "deliver": ("deliver.py",),
    "native": ("run_native_dwg.py",),
}
PROBE = """
from importlib.metadata import version
import sys
import ezdxf, pymupdf, fontTools, PIL, numpy, pyparsing, typing_extensions
if sys.argv[1] == "windows":
    import pythoncom, win32com.client, packaging
for spec in sys.argv[2:]:
    name, pinned = spec.split("==")
    if version(name) != pinned:
        sys.exit(1)
"""


def default_cache():
    base = os.getenv("LOCALAPPDATA" if os.name == "nt" else "XDG_CACHE_HOME")
    return Path(os.getenv("CAD_SKILL_CACHE") or (Path(base or Path.home()/".cache") / "cad-engineering-delivery"))


def locks(native):
    return [ASSETS / "core.lock"] + ([ASSETS / "windows.lock"] if native else [])


def compatible(python, native, *, exact=False):
    """Check imports as well as declared versions. Existing core installs may use other transitive pins."""
    specs = (SCRIPTS.parent / "requirements.txt").read_text().splitlines()
    for lock in locks(native):
        if exact or lock.name == "windows.lock":
            specs += [line.split()[0] for line in lock.read_text().splitlines() if "==" in line]
    try:
        cmd = [str(python), "-I", "-c", PROBE, "windows" if native else "core", *specs]
        return subprocess.run(cmd, capture_output=True, timeout=35).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def interpreter(root):
    return root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def setup(root, native, wheelhouse):
    """The private venv is only published for reuse after installation and import checks."""
    venv.EnvBuilder(with_pip=True, symlinks=os.name != "nt").create(root)
    python = interpreter(root)
    args = [str(python), "-I", "-m", "pip", "--isolated", "--disable-pip-version-check",
            "--no-input", "install", "--only-binary=:all:", "--require-hashes",
            "--timeout", "30", "--retries", "2"]
    if wheelhouse:
        args += ["--no-index", "--find-links", wheelhouse.resolve().as_uri()]
    else:
        args += ["--index-url", "https://pypi.org/simple"]
    for file in locks(native):
        args += ["-r", str(file)]
    env = {k: v for k, v in os.environ.items() if not k.startswith("PIP_")}
    env["PIP_CONFIG_FILE"] = os.devnull
    subprocess.run(args, env=env, check=True, timeout=480, stdout=sys.stderr)
    if not compatible(python, native, exact=True):
        raise ValueError("Private CAD environment failed its import or version check")
    (root / ".ready").write_text("ok\n")
    return python


def choose_python(args, native):
    if not args.managed and compatible(sys.executable, native):
        print("CAD dependencies: current environment (unchanged)", file=sys.stderr)
        return Path(sys.executable)
    key = hashlib.sha256(f"{sys.version}|{sys.platform}|{sys.base_prefix}".encode())
    for file in locks(native):
        key.update(file.read_bytes())
    cache = args.cache.expanduser().absolute() / key.hexdigest()[:16]
    for root in sorted(cache.glob("env-*")):
        if not root.is_symlink() and (root / ".ready").is_file():
            if compatible(interpreter(root), native, exact=True):
                print(f"CAD dependencies: reuse {root}", file=sys.stderr)
                return interpreter(root)
    if args.wheelhouse and not args.wheelhouse.is_dir():
        raise ValueError("Expected a local wheel directory for --wheelhouse")
    if args.offline and not args.wheelhouse:
        raise ValueError("Offline: CAD dependencies missing. Provide --wheelhouse DIR or prepare once online.")
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(dir=cache, prefix="env-"))
    print(f"CAD dependencies: preparing private environment {root}", file=sys.stderr)
    try:
        return setup(root, native, args.wheelhouse)
    except BaseException:
        # Only our newly-created, unpublished directory is eligible for removal.
        shutil.rmtree(root, ignore_errors=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--offline", action="store_true", help="No network for dependency setup")
    parser.add_argument("--wheelhouse", type=Path, help="Only install from this local wheel directory")
    parser.add_argument("--cache", type=Path, default=default_cache(), help="Private user cache directory")
    parser.add_argument("--managed", action="store_true", help="Use a dedicated venv even if current imports work")
    parser.add_argument("action", choices=COMMANDS)
    parser.add_argument("args", nargs=argparse.REMAINDER, help="Arguments of the selected script")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Python 3.11 or newer required")
    args.offline |= any(os.getenv(k, "").lower() in {"1", "yes", "true", "on"}
                        for k in ("CAD_SKILL_OFFLINE", "PIP_NO_INDEX"))
    script, *preset = COMMANDS[args.action]
    if preset and any(arg.startswith("--backend") for arg in args.args):
        parser.error("Select the backend with plan or dxf")
    native = args.action == "native" and sys.platform == "win32"
    env = {k: v for k, v in os.environ.items() if k not in
           ("PYTHONPATH", "PYTHONHOME", "PYTHONOPTIMIZE", "CAD_SKILL_NO_COM")}
    try:
        if args.action == "check":
            python = sys.executable
        else:
            try:
                python = choose_python(args, native)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                if not native or "--fallback-dxf" not in args.args:
                    raise
                print(f"Windows runtime unavailable: {exc}. Checking DXF only.", file=sys.stderr)
                env["CAD_SKILL_NO_COM"] = "1"
                python = choose_python(args, False)
        return subprocess.run([str(python), "-E", "-s", str(SCRIPTS/script), *preset, *args.args],
                              env=env).returncode
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"CAD setup blocked: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
