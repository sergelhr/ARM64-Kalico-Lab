#!/usr/bin/env python3
"""Port the exact Phase 7A homing/Beacon sources; live loaders remain blocked."""
import ast
import hashlib
from pathlib import Path
import sys

BEFORE = {
    "klippy/ratos_homing.py":"76551f5507fe0b00cc7ea14ad0b5a8a0199355fe9ad651443d3877176222b696",
    "klippy/beacon_mesh.py":"94722b90abd0ec62165e145b17851e65c213a19bf16d346e8175db9a9489cc1f",
    "klippy/beacon_true_zero_correction.py":"32551cac66b7ea191c8be9001e741e2a9d78ad507ed4dd8ef3cedfd7a49e34e9",
    "klippy/beacon_user_z_offset.py":"0b11c9486042809dcf235f1f3e7779d35e1745f629bc57cbc1c8c5938a1ac448",
    "z-probe/beacon.cfg":"7f29dab4fd802ebe0610e129bcf2ae179925483bdfa6e8166313ade734fbbe45",
}

def replace(s, old, new):
    if s.count(old)!=1:
        raise RuntimeError(f"Expected exactly one patch anchor: {old[:120]!r}")
    return s.replace(old,new,1)

def replace_method(s, name, body):
    lines=s.splitlines(keepends=True)
    matches=[n for n in ast.walk(ast.parse(s)) if isinstance(n,ast.FunctionDef) and n.name==name and n.col_offset==1]
    if len(matches)!=1:
        raise RuntimeError(f"Expected exactly one tab-indented method: {name}")
    m=matches[0]
    return "".join(lines[:m.lineno-1])+body+"\n"+"".join(lines[m.end_lineno:])

def block_loader(s, cls, indent="\t"):
    return replace(s, f"def load_config(config):\n{indent}return {cls}(config)",
        f'def load_config(config):\n{indent}raise config.get_printer().config_error("Phase 7C preview: {cls} live activation is not qualified")')

def patch_homing(s):
    s=replace(s,'self.z_hop = config.getfloat("z_hop", default=0.0)','self.z_hop = config.getfloat("z_hop", default=0.0, minval=0.)')
    old="""                    # Always perform the z_hop if the Z axis is not homed
                    pos[2] = 0
                    toolhead.set_position(pos, homing_axes=[2])
                    toolhead.manual_move([None, None, self.z_hop],
                                        self.z_hop_speed)
                    if hasattr(toolhead.get_kinematics(), "note_z_not_homed"):
                        toolhead.get_kinematics().note_z_not_homed()"""
    s=replace(s,old,"""                    # Never fabricate a Z coordinate or mark an unknown axis homed.
                    raise gcmd.error("RatOS refuses Z hop with unhomed Z; establish a safe initial homing procedure first")""")
    s=replace(s,"self.template.run_gcode_from_command(context)","self.template.run_gcode(gcmd, context)")
    s=replace(s,"context['params'] = gcmd.get_command_parameters()","context['params'] = gcmd.get_command_parameters()\n            context['rawparams'] = gcmd.get_raw_command_parameters()")
    return block_loader(s,"RatOSHoming","    ")

def patch_mesh(s):
    s=replace(s,"from . import probe\n","from . import probe\nfrom .ratos_beacon_compat import select_probe_command, build_zmesh, build_rectangular_mesh\n")
    s=replace(s,'zmesh = BedMesh.ZMesh(profiles[profile]["mesh_params"], profile, self.reactor)\n\t\t\tzmesh.build_mesh(profiles[profile]["points"])',
                 'zmesh = build_zmesh(profiles[profile]["mesh_params"], profile, profiles[profile]["points"])')
    # Avoid mutating an active mesh while calculating a replacement; never
    # allow native calc_z's clamping to silently extrapolate compensation.
    s=replace(s,'\t\t\tmeasured_points = self.bed_mesh.pmgr.get_profiles()[measured_mesh_name]["points"]',
        '''\t\t\tif not (compensation_mesh_params["min_x"] <= measured_mesh_params["min_x"] <= measured_mesh_params["max_x"] <= compensation_mesh_params["max_x"]
\t\t\t\tand compensation_mesh_params["min_y"] <= measured_mesh_params["min_y"] <= measured_mesh_params["max_y"] <= compensation_mesh_params["max_y"]):
\t\t\t\traise BedMesh.BedMeshError("Measured mesh is outside compensation mesh bounds")
\t\t\tmeasured_points = measured_zmesh.get_probed_matrix()''')
    s=replace(s,'''\t\t\tmeasured_zmesh.build_mesh(new_points)
\t\t\t# NB: build_mesh does not replace or mutate its params, so no need to reassign measured_mesh_params.
\t\t\tmeasured_mesh_params[RATOS_MESH_KIND_PARAMETER] = RATOS_MESH_KIND_COMPENSATED
\t\t\tself.bed_mesh.save_profile(measured_mesh_name)
\t\t\tself.bed_mesh.set_mesh(measured_zmesh)''',
        '''\t\t\tnew_params = dict(measured_mesh_params)
\t\t\tnew_params[RATOS_MESH_KIND_PARAMETER] = RATOS_MESH_KIND_COMPENSATED
\t\t\treplacement = build_zmesh(new_params, measured_mesh_name, new_points)
\t\t\tself.bed_mesh.set_mesh(replacement)
\t\t\ttry:
\t\t\t\tself.bed_mesh.pmgr.save_profile(measured_mesh_name)
\t\t\texcept Exception:
\t\t\t\tself.bed_mesh.set_mesh(measured_zmesh)
\t\t\t\traise''')
    # Build from native defaults without calling the live calibration path or
    # relying on its ignored MESH_PPS parameter.
    s=replace_method(s,"_install_and_save_new_mesh",'''\tdef _install_and_save_new_mesh(self, profile_name, extra_params, mesh_min, mesh_max,
\t\t\tprobed_points, *, mesh_pps=None, algorithm=None):
\t\ttry:
\t\t\tz_mesh = build_rectangular_mesh(self.bed_mesh.bmc.orig_config, profile_name,
\t\t\t\textra_params, mesh_min, mesh_max, probed_points, mesh_pps, algorithm)
\t\texcept BedMesh.BedMeshError as e:
\t\t\traise RatOSBeaconMeshError(str(e)) from e
\t\tprevious = self.bed_mesh.get_mesh()
\t\tself.bed_mesh.set_mesh(z_mesh)
\t\ttry:
\t\t\tself.bed_mesh.pmgr.save_profile(profile_name)
\t\texcept Exception:
\t\t\tself.bed_mesh.set_mesh(previous)
\t\t\traise''')
    old='''\t\tsensor = gcmd.get('SENSOR', None)
\t\tif sensor:
\t\t\tprobe_args['SENSOR'] = sensor

\t\treturn self.gcode.create_gcode_command(
\t\t\tgcmd.get_command(),
\t\t\tgcmd.get_command()
\t\t\t\t+ "".join(" " + k + "=" + v for k, v in probe_args.items()),
\t\t\tprobe_args
\t\t)'''
    s=replace(s,old,"\t\treturn select_probe_command(self.printer, self.beacon, gcmd, probe_args)")
    return block_loader(s,"BeaconMesh")

def patch_truezero(s):
    s=replace(s,"from . import probe\n","from . import probe\nfrom .ratos_beacon_compat import select_probe_command\n")
    # Both the diagnostics and normal path must bind the contact probe.
    s=replace(s,'''\t\t\tsensor = gcmd.get('SENSOR', None)
\t\t\tif sensor:
\t\t\t\tprobe_args['SENSOR'] = sensor

\t\t\tprobe_gcmd = self.gcode.create_gcode_command(
\t\t\t\tgcmd.get_command(),
\t\t\t\tgcmd.get_command()
\t\t\t\t\t+ "".join(" " + k + "=" + v for k, v in probe_args.items()),
\t\t\t\tprobe_args
\t\t\t)''',
    "\t\t\tprobe_gcmd = select_probe_command(self.printer, self.printer.lookup_object('beacon'), gcmd, probe_args)")
    s=replace(s,'''\t\tsensor = gcmd.get('SENSOR', None)
\t\tif sensor:
\t\t\tprobe_args['SENSOR'] = sensor

\t\treturn self.gcode.create_gcode_command(
\t\t\tgcmd.get_command(),
\t\t\tgcmd.get_command()
\t\t\t\t+ "".join(" " + k + "=" + v for k, v in probe_args.items()),
\t\t\tprobe_args
\t\t)''',
    "\t\treturn select_probe_command(self.printer, self.printer.lookup_object('beacon'), gcmd, probe_args)")
    s=replace(s,"\t\tif 2 in homing_state.get_axes():","\t\t# Kalico emits the paired end event on success AND failure. Invalidate stale Z correction in either case.\n\t\tif self.named_offsets is not None and 2 in homing_state.get_axes():")
    s=replace(s,"\t\tzvals = [p[2] for p in positions]","\t\tzvals = [p[2] for p in positions]\n\t\tif not zvals or not all(math.isfinite(z) for z in zvals):\n\t\t\traise self.gcmd.error('Missing or nonfinite true-zero sample')")
    s=replace(s,"\t\telif isinstance(self._finalize_result, float):","\t\telif isinstance(self._finalize_result, float) and math.isfinite(self._finalize_result):")
    return block_loader(s,"BeaconTrueZeroCorrection")

def patch_zoffset(s):
    s=replace(s,"import logging\n","import logging\nimport math\n")
    s=replace(s,"\t\tself.configured_z_offset = config.getfloat('z_offset', 0.0)",
        "\t\tself.configured_z_offset = config.getfloat('z_offset', 0.0)\n\t\tif not math.isfinite(self.configured_z_offset):\n\t\t\traise self.printer.config_error('Nonfinite Beacon user offset')")
    s=replace(s,"\tdef cmd_Z_OFFSET_APPLY_PROBE(self, gcmd):\n\t\tconfigfile",
        "\tdef cmd_Z_OFFSET_APPLY_PROBE(self, gcmd):\n"
        "\t\t# Explicit probe/method/sensor selections belong to the native/Beacon dispatcher.\n"
        "\t\tif any(gcmd.get(key, None) is not None for key in ('PROBE','PROBE_METHOD','SENSOR')):\n"
        "\t\t\treturn self._original_z_offset_apply_probe_cmd(gcmd)\n"
        "\t\tconfigfile")
    s=replace(s,"\t\toffset += self.configured_z_offset","\t\toffset += self.configured_z_offset\n\t\tif not math.isfinite(offset):\n\t\t\traise gcmd.error('Nonfinite Beacon user offset')")
    return block_loader(s,"BeaconUserZOffsetManager")

def patch_template(s):
    # These are the pinned Beacon defaults. Keep its compatibility dispatcher
    # for direct RatOS commands such as PROBE PROBE_METHOD=contact.
    return replace(s,"[beacon]\nserial:", "[beacon]\n# Phase 7C: explicit single-Beacon native dispatch policy (preview only)\nregister_as_probe: True\ndefault_probe_method: proximity\nprefixed_probe_commands: False\nserial:")

def patch(repo, helper):
    root=Path(repo)/"configuration"
    functions=(patch_homing,patch_mesh,patch_truezero,patch_zoffset,patch_template)
    pending={}
    for (rel,sha),fn in zip(BEFORE.items(),functions):
        path=root/rel
        data=path.read_bytes()
        if path.is_symlink() or hashlib.sha256(data).hexdigest()!=sha:
            raise RuntimeError(f"Unexpected Phase 7A source: {rel}")
        result=fn(data.decode("utf-8"))
        if path.suffix==".py":
            ast.parse(result,filename=str(path))
        pending[path]=result
    path=root/"klippy/ratos_beacon_compat.py"
    if path.exists() or path.is_symlink():
        raise RuntimeError("Compatibility helper already exists")
    helper=Path(helper).read_text()
    ast.parse(helper,filename=str(path))
    pending[path]=helper
    for target,result in pending.items():
        target.write_text(result,encoding="utf-8")
        print("Patched Phase 7C:",target.relative_to(root))

if __name__=="__main__":
    if len(sys.argv)!=3:
        raise SystemExit("usage: patch_phase7c.py CONFIGURATOR_CHECKOUT COMPAT_HELPER")
    patch(sys.argv[1],sys.argv[2])
