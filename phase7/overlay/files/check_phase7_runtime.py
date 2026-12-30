#!/usr/bin/env python3
"""Phase 7A: inventory and import RatOS extensions without creating a printer.

Only fastconfig may be linked persistently. Optional import results are evidence,
not a promise that a module can be configured or safely used with hardware.
"""
import argparse
import ast
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

BLOCKERS = {
    "fastconfig": [],
    "named_offsets": ["requires the RatOS object and macro lifecycle; transform not commissioned"],
    "ratos": ["macro lifecycle, virtual SD/postprocessor integration and command safety"],
    "ratos_homing": ["legacy homing_axes numeric argument; no bypass of real Z homing permitted"],
    "resonance_generator": ["manual movement and resonance sequencing must be qualified"],
    "beacon_mesh": ["legacy mesh constructor and Beacon/probe API differences"],
    "beacon_adaptive_heat_soak": ["pygam dependency not pinned; heater/probe integration unqualified"],
    "beacon_true_zero_correction": ["contact homing, offsets and Z-motion safety"],
    "beacon_user_z_offset": ["requires RatOS, named_offsets and persistent offset lifecycle"],
}
ALLOWED = frozenset({"fastconfig"})
IMPORT_EXCLUDED = {"beacon_adaptive_heat_soak"}
NAMES = frozenset(BLOCKERS)

def present(path):
    return path.exists() or path.is_symlink()

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

def inspect_sources(repo, kalico, audit):
    expected = NAMES | {"beacon"}
    require(set(audit["non_native_section_prefixes"]) == expected,
            "Phase 5 unresolved extension inventory changed")
    require(audit["operational"] is False and audit["hardware_tested"] is False,
            "Phase 5 report is not an offline review")
    source = repo / "configuration/klippy"
    extras = kalico / "klippy/extras"
    records = {}
    for name in sorted(NAMES):
        path = source / (name + ".py")
        require(path.is_file() and not path.is_symlink(), f"Missing or redirected source: {name}")
        require(not present(extras / (name + ".py")), f"Existing Kalico extension: {name}")
        require(not present(extras / name), f"Existing Kalico extension package: {name}")
        raw = path.read_bytes()
        tree = ast.parse(raw, filename=str(path))
        require(any(isinstance(n, ast.FunctionDef) and n.name == "load_config"
                    for n in tree.body), f"Missing load_config: {name}")
        deps = sorted({ast.unparse(n) for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))})
        records[name] = {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "top_level_imports": deps,
            "disposition": "link-cache-only" if name in ALLOWED else "isolated-candidate",
            "blockers": BLOCKERS[name],
        }
    # Fail on a lost inherited compatibility patch.
    named = ast.parse((source / "named_offsets.py").read_text())
    handlers = [n for n in ast.walk(named) if isinstance(n, ast.FunctionDef)
                and n.name == "_handle_motor_off"]
    require(len(handlers) == 1 and ast.unparse(handlers[0].args) == "self",
            "Phase 4 motor-off callback patch missing")
    require("from klippy.toolhead import ToolHead" in
            records["resonance_generator"]["top_level_imports"],
            "Phase 3 canonical ToolHead import missing")
    require("BedMesh.ZMesh(org_mesh.get_mesh_params(), org_mesh.get_profile_name())"
            in (source / "ratos.py").read_text(), "Phase 3 mesh patch missing")
    return records

def import_one(name, source, isolated):
    require(name in NAMES, "unexpected import")
    from klippy import compat
    compat.install()
    from klippy import extras
    if isolated:
        # Only the explicitly selected candidates are in this temporary path.
        # It is appended, so native Kalico modules retain priority.
        extras.__path__.append(str(isolated))
    module = importlib.import_module("klippy.extras." + name)
    require(Path(module.__file__).resolve() == (source / (name + ".py")).resolve(),
            "Imported unexpected module")
    require(callable(getattr(module, "load_config", None)), "No callable load_config")
    print("Canonical import passed:", name)

def probe_import(name, source, isolated, kalico):
    env = dict(os.environ, PYTHONPATH=str(kalico), PYTHONDONTWRITEBYTECODE="1")
    cmd = [sys.executable, "-B", str(Path(__file__).resolve()), "--import-one",
           name, str(source), str(isolated)]
    try:
        p = subprocess.run(cmd, env=env, cwd=kalico, capture_output=True,
                           text=True, errors="replace", timeout=60, check=False)
    except subprocess.TimeoutExpired:
        return {"result": "timeout"}
    if p.returncode:
        # Keep a bounded diagnostic instead of treating optional failures as passes.
        return {"result": "failed", "error": (p.stderr or p.stdout)[-4000:]}
    return {"result": "passed"}

def review(repo, kalico, audit_path, out):
    source = repo / "configuration/klippy"
    records = inspect_sources(repo, kalico, json.loads(audit_path.read_text()))
    # Existing Phase 4 tests use mock objects and verify Kalico's actual event
    # dispatch. No real printer, MCU or motion object is instantiated.
    from check_generated import check_extensions
    lifecycle = check_extensions(repo, kalico)
    with tempfile.TemporaryDirectory(prefix="ratos-phase7-import-") as tmp:
        staged = Path(tmp)
        for name in NAMES - IMPORT_EXCLUDED:
            (staged / (name + ".py")).symlink_to(source / (name + ".py"))
        for name, rec in records.items():
            if name in IMPORT_EXCLUDED:
                rec["import"] = {"result": "not-attempted", "reason": "unpinned pygam"}
            else:
                rec["import"] = probe_import(name, source, staged, kalico)
    require(records["fastconfig"]["import"]["result"] == "passed",
            "fastconfig canonical import failed")
    payload = {
        "stage": "phase7a-runtime-review",
        "operational": False, "hardware_tested": False, "printer_config_activated": False,
        "linked_after_review": sorted(ALLOWED),
        "candidate_only": sorted(NAMES - ALLOWED),
        "native_beacon": "installed in phase6b; not commissioned",
        "mock_lifecycle": lifecycle,
        "extensions": records,
        "release_blocked": ["RatOS runtime and macro lifecycle", "live configuration",
                            "firmware protocol matching", "electrical/mechanical commissioning"],
    }
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    for name, rec in records.items():
        print(f"{name}: {rec['import']['result']} ({rec['disposition']})")

def verify_installed(repo, kalico):
    extras = kalico / "klippy/extras"
    source = repo / "configuration/klippy"
    path = extras / "fastconfig.py"
    require(path.is_symlink() and path.resolve() == (source / "fastconfig.py").resolve(),
            "fastconfig link is wrong")
    for name in NAMES - ALLOWED:
        require(not present(extras / (name + ".py")) and not present(extras / name),
                f"Unexpected live candidate: {name}")
    import_one("fastconfig", source, None)

if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--import-one":
        import_one(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
    elif len(sys.argv) == 4 and sys.argv[1] == "--verify-installed":
        verify_installed(*[Path(p).resolve() for p in sys.argv[2:]])
    else:
        ap = argparse.ArgumentParser(description=__doc__)
        ap.add_argument("repo", type=Path)
        ap.add_argument("kalico", type=Path)
        ap.add_argument("audit", type=Path)
        ap.add_argument("out", type=Path)
        a = ap.parse_args()
        review(*(p.resolve() for p in (a.repo, a.kalico, a.audit, a.out)))
