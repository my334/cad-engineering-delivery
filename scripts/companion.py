"""Pinned best-cad-mcp runtime. Test without pip or validate a plan in an isolated interpreter."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

VERSION = "v1.8.0-rc.1"
COMMIT = "689f7bae111562e657c7cd2991863bd36f9eb0ff"
ARCHIVE = Path(__file__).resolve().parents[1] / "assets" / "companion" / "cadplan-runtime.zip"
SHA256 = "e8e095489dcf6b70b0ff6579e791c581ed820f037c33151d91894d7dd337b8db"


def check_archive():
    try:
        with ARCHIVE.open("rb") as stream:
            valid = hashlib.file_digest(stream, "sha256").hexdigest() == SHA256
    except OSError as exc:
        raise ImportError(f"Missing CADPlan runtime. Restore the Skill package: {exc}") from exc
    if not valid:
        raise ImportError("CADPlan runtime SHA-256 mismatch. Restore the trusted Skill package.")


def load_dsl():
    """Only for the validation worker, tests and the dedicated Windows native runner."""
    check_archive()
    for name, module in tuple(sys.modules.items()):
        if name == "src" or name.startswith("src."):
            loader = getattr(module, "__loader__", None)
            if getattr(loader, "archive", None) != str(ARCHIVE):
                raise ImportError("Conflicting src package already loaded. Use a fresh Python process.")
    if str(ARCHIVE) not in sys.path:
        sys.path.insert(0, str(ARCHIVE))
    from src.cad_understanding import plan
    if getattr(plan.__loader__, "archive", None) != str(ARCHIVE):
        raise ImportError("Unexpected CADPlan module origin")
    return plan


def smoke_plan():
    return dict(plan_id="cad-skill-self-test", steps=[
        dict(step_id="p", op="draw_polyline", save_as="$p",
             args=dict(points=[0, 0, 5, 0, 5, 5], closed=True)),
        dict(step_id="b", op="polyline_set_bulge", depends_on=["p"],
             args=dict(handle="$p", index=0, bulge=0.5)),
        dict(step_id="d", op="add_rotated_dimension",
             args=dict(x1=0, y1=0, x2=5, y2=0, text_x=2.5, text_y=2, rotation=30))
    ])


def check_plan(dsl, plan):
    for fn in (dsl.validate_cad_plan, dsl.dry_run_cad_plan):
        result = fn(plan)
        if not result["ok"]:
            raise ValueError(f"{fn.__name__}: {result['data'].get('errors', result['message'])}")
    if result["data"]["unresolved_by_step"]:
        raise ValueError("Unresolved CADPlan variables")
    if len(result["data"]["steps"]) != len(plan["steps"]):
        raise ValueError("Incomplete CADPlan dry-run")


def validate(plan=None):
    """No imports from site-packages, PYTHONPATH, user project folders or a system MCP server."""
    try:
        proc = subprocess.run([sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "--worker"],
                              input=json.dumps(plan, allow_nan=False).encode(), capture_output=True, timeout=60)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("CADPlan preflight timed out") from exc
    if proc.returncode:
        raise ValueError(proc.stderr.decode("utf-8", "replace")[-2000:].strip() or "CADPlan preflight failed")
    data = json.loads(proc.stdout)
    if data.get("sha256") != SHA256 or data.get("self_test") != "PASS":
        raise ValueError("Unexpected CADPlan preflight response")
    return data


def main():
    if sys.argv[1:] == ["--worker"] and sys.flags.isolated and sys.flags.no_site:
        dsl = load_dsl()
        check_plan(dsl, smoke_plan())
        plan = json.load(sys.stdin.buffer)
        if plan is not None:
            check_plan(dsl, plan)
        result = dict(component="best-cad-mcp", version=VERSION, commit=COMMIT, sha256=SHA256,
                      self_test="PASS", dry_run_steps=len(plan["steps"]) if plan is not None else 0,
                      autocad="NOT_TESTED")
    elif not sys.argv[1:]:
        result = validate()
    else:
        raise ValueError("Usage: python scripts/companion.py")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ImportError, ValueError, TypeError, KeyError) as exc:
        sys.stderr.buffer.write((str(exc) + "\n").encode("utf-8"))
        sys.exit(2)
