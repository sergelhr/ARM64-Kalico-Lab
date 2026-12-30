#!/usr/bin/env python3
"""Port the two reviewed core modules, retaining a hard live-load guard.

Exact source hashes are those verified on the owner's Phase 7A CM5.
No configuration, services, MCU or printer objects are touched here.
"""
import ast
import hashlib
from pathlib import Path
import sys

BEFORE = {
    "ratos.py": "3b81faafe40e361a46c04d712d30613a70a4220fec393d5545c9be2e1978faf8",
    "named_offsets.py": "1f495e80414da7e962d660e4e162defad7e9a2010fa5300a73a4d45d81f27dbb",
}

def replace(s, before, after):
    if s.count(before) != 1:
        raise RuntimeError(f"Expected one patch anchor: {before[:120]!r}")
    return s.replace(before, after, 1)

def replace_method(s, name, body):
    # The pinned RatOS sources use tabs; locate exactly one class method via AST.
    lines = s.splitlines(keepends=True)
    matches = [n for n in ast.walk(ast.parse(s)) if isinstance(n, ast.FunctionDef)
               and n.name == name and n.col_offset == 1]
    if len(matches) != 1:
        raise RuntimeError(f"Expected exactly one method: {name}")
    m = matches[0]
    return "".join(lines[:m.lineno-1]) + body + "\n" + "".join(lines[m.end_lineno:])

def patch_ratos(s):
    s = replace(s, "\t\tself.register_handlers()\n\t\tself.load_settings()", "\t\tself.register_handlers()")
    s = replace(s, "\t\tself.v_sd = self.printer.lookup_object('virtual_sdcard', None)\n\t\tself.sdcard_dirname = self.v_sd.sdcard_dirname",
                "\t\tself.v_sd = self.printer.lookup_object('virtual_sdcard', None)\n"
                "\t\tif self.v_sd is None:\n"
                "\t\t\traise self.printer.config_error('RatOS requires [virtual_sdcard]')\n"
                "\t\tself.sdcard_dirname = self.v_sd.sdcard_dirname")
    # Kalico requires the G-code mutex even for legacy nested script callers.
    # Event handlers can run without it. Preserve debug information in the log
    # instead of taking a lock or injecting commands from an event callback.
    s = replace_method(s, "debug_echo", '''\tdef debug_echo(self, prefix, msg):
\t\tif self.gcode.is_printer_ready and self.gcode.get_mutex().test():
\t\t\tself.gcode.run_script_from_command("DEBUG_ECHO PREFIX='" + str(prefix) + "' MSG='" + str(msg).replace("'", "`").replace("\\n", "_N_") + "'")
\t\telse:
\t\t\tlogging.debug("%s: %s", prefix, msg)''')
    s = replace_method(s, "ratos_echo", '''\tdef ratos_echo(self, prefix, msg):
\t\tif self.gcode.is_printer_ready and self.gcode.get_mutex().test():
\t\t\tself.gcode.run_script_from_command("RATOS_ECHO PREFIX='" + str(prefix) + "' MSG='" + str(msg).replace("'", "`").replace("\\n", "_N_") + "'")
\t\telse:
\t\t\tlogging.info("%s: %s", prefix, msg)''')
    # Resolve case-insensitive matches to the actual absolute file. Refuse
    # ambiguous matches, traversal and symlinks escaping the virtual SD root.
    s = replace_method(s, "get_gcode_file_info", '''\tdef get_gcode_file_info(self, filename):
\t\ttry:
\t\t\tif not isinstance(filename, str) or not filename or "\\\\" in filename:
\t\t\t\traise ValueError("Invalid filename")
\t\t\trel = pathlib.PurePosixPath(filename)
\t\t\tif rel.is_absolute() or ".." in rel.parts or not rel.parts:
\t\t\t\traise ValueError("Path must be relative to virtual SD")
\t\t\tfiles = [entry[0] for entry in self.v_sd.get_file_list(True)]
\t\t\tif filename in files:
\t\t\t\tmatch = filename
\t\t\telse:
\t\t\t\tmatches = [name for name in files if name.casefold() == filename.casefold()]
\t\t\t\tif len(matches) != 1:
\t\t\t\t\traise ValueError("File missing or ambiguous")
\t\t\t\tmatch = matches[0]
\t\t\troot = pathlib.Path(self.sdcard_dirname).resolve(strict=True)
\t\t\tpath = (root / match).resolve(strict=True)
\t\t\tif not path.is_relative_to(root) or not path.is_file():
\t\t\t\traise ValueError("File outside virtual SD")
\t\t\treturn [str(path), path.stat().st_size]
\t\texcept (ValueError, OSError, TypeError) as exc:
\t\t\traise self.printer.command_error("Can not get path for file " + str(filename)) from exc''')
    s = replace(s, "\t\tcpa_done = bool(self.gm_calculate_printable_area.variables['calculated'])",
                "\t\tcpa_done = bool(self.gm_calculate_printable_area is not None and self.gm_ratos is not None\n"
                "\t\t\tand self.gm_calculate_printable_area.variables.get('calculated', False))")
    s = replace(s, '\t\t\t\tself.printer.invoke_shutdown(f"{self.name}: RatOS initialization has not completed in time (CALCULATE_PRINTABLE_AREA).")',
                '\t\t\t\tself.printer.invoke_shutdown(f"{self.name}: RatOS initialization has not completed in time (CALCULATE_PRINTABLE_AREA).")\n'
                '\t\t\traise self.printer.command_error("RatOS printable area not initialized")')
    # Until the operational postprocessor, macro and homing gates pass, do not
    # allow the actual firmware process to construct this object from config.
    s = replace(s, "def load_config(config):\n\treturn RatOS(config)",
                'def load_config(config):\n\traise config.get_printer().config_error("Phase 7B preview: RatOS live activation is not qualified")')
    return s

def patch_named(s):
    # Resolve dependencies before command overrides (no partial registration
    # when RatOS or the move transform is missing).
    s = replace(s, "\tdef _handle_connect(self):\n", "\tdef _handle_connect(self):\n"
                "\t\tself.ratos = self.printer.lookup_object('ratos')\n"
                "\t\tself.gcode_move = self.printer.lookup_object('gcode_move')\n")
    s = replace(s, "\t\tself.ratos = self.printer.lookup_object('ratos')\n\n\t\tself.gcode_move = self.printer.lookup_object('gcode_move')\n", "")
    # Validate the named state first. MOVE=1 is intentionally rejected until
    # native+named restore ordering is commissioned (upstream can move twice).
    s = replace_method(s, "cmd_RESTORE_GCODE_STATE", '''\tdef cmd_RESTORE_GCODE_STATE(self, gcmd):
\t\tstate_name = gcmd.get('NAME', 'default')
\t\tsaved_offsets = self.saved_states.get(state_name, None)
\t\tif saved_offsets is None:
\t\t\traise gcmd.error(f"Unknown named offsets state '{state_name}'")
\t\tif gcmd.get_int('MOVE', 0) != 0:
\t\t\traise gcmd.error("Phase 7B preview: RESTORE_GCODE_STATE MOVE is not qualified")
\t\tself._original_restore_gcode_state_cmd(gcmd)
\t\tself.offsets = dict(saved_offsets)
\t\tself._offset_changed(False, None)''')
    s = replace(s, "def load_config(config):\n\treturn NamedOffsetManager(config)",
                'def load_config(config):\n\traise config.get_printer().config_error("Phase 7B preview: named offsets live activation is not qualified")')
    return s

def patch(root):
    root = Path(root) / "configuration/klippy"
    pending = {}
    for name, fn in (("ratos.py", patch_ratos), ("named_offsets.py", patch_named)):
        path = root / name
        raw = path.read_bytes()
        if path.is_symlink() or hashlib.sha256(raw).hexdigest() != BEFORE[name]:
            raise RuntimeError(f"Unexpected Phase 7A source: {name}")
        updated = fn(raw.decode("utf-8"))
        ast.parse(updated, filename=str(path))
        pending[path] = updated
    for p, updated in pending.items():
        p.write_text(updated, encoding="utf-8")
        print("Patched Phase 7B core:", p.name)

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_phase7b.py CONFIGURATOR_CHECKOUT")
    patch(sys.argv[1])
