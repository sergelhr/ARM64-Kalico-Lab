# SPDX-License-Identifier: GPL-3.0-or-later
"""Single-Beacon compatibility helpers for the pinned Kalico preview."""
import copy
import math
from . import bed_mesh as BedMesh

def select_probe_command(printer, beacon, parent, args):
    """Build a context-preserving command with an explicit native probe identity."""
    params = {str(k): str(v) for k, v in args.items()}
    method = params.get("PROBE_METHOD")
    if method not in ("contact", "proximity"):
        raise parent.error("Expected contact or proximity Beacon probe")
    if parent.get("SENSOR", "") or not beacon.id.is_unnamed():
        raise parent.error("Phase 7C supports one unnamed Beacon only")
    if parent.get("METHOD", "automatic").lower() == "manual":
        raise parent.error("Manual probe cannot substitute for Beacon")
    target = getattr(beacon, "registered_probe_" + method, None)
    if target is None or getattr(target, "beacon", None) is not beacon:
        raise parent.error("Requested native Beacon probe is not registered")
    name = getattr(target, "probe_name", None)
    if name != "beacon_" + method:
        raise parent.error("Unexpected Beacon probe name")
    if parent.get("PROBE", name) != name:
        raise parent.error("Conflicting PROBE selection")
    registry = printer.lookup_object("probe_list", None)
    if registry is None or registry.get_probe(name) is not target:
        raise parent.error("Beacon probe identity does not match Kalico registry")
    params["PROBE"] = name
    # Native ProbePointsHelper uses PROBE, not PROBE_METHOD. Do not select
    # manual or rapid_scan for a single point contact/proximity helper.
    params["METHOD"] = "automatic"
    if method == "proximity" and int(params.get("SAMPLES_DROP", "0")) != 0:
        raise parent.error("SAMPLES_DROP is not supported on native proximity probe")
    cmd = parent.get_command()
    child = parent.create_subcommand(cmd, cmd + "".join(f" {k}={v}" for k,v in params.items()), params)
    if registry.get_command_probe(child) is not target:
        raise parent.error("Native Beacon probe resolution failed")
    return child

def build_zmesh(params, name, matrix):
    """Validate with Kalico's native saved-mesh verifier and build on copies."""
    values = copy.deepcopy(dict(params))
    if any(type(values.get(k)) is not int for k in ("x_count", "y_count", "mesh_x_pps", "mesh_y_pps")):
        raise BedMesh.BedMeshError("Mesh counts and interpolation counts must be integers")
    # Cap preview allocations, not printer geometry.
    nx, ny = values["x_count"], values["y_count"]
    px, py = values["mesh_x_pps"], values["mesh_y_pps"]
    if min(nx, ny) < 2 or min(px, py) < 0 or ((nx-1)*(px+1)+1)*((ny-1)*(py+1)+1) > 250000:
        raise BedMesh.BedMeshError("Invalid or oversized mesh grid")
    for key in ("min_x","min_y","max_x","max_y","tension"):
        value = values.get(key)
        if isinstance(value, bool) or not isinstance(value, (int,float)) or not math.isfinite(value):
            raise BedMesh.BedMeshError(f"Invalid mesh parameter {key}")
    BedMesh.verify_mesh_params(values, BedMesh.BedMeshError)
    if len(matrix) != ny or any(len(row) != nx for row in matrix):
        raise BedMesh.BedMeshError("Mesh matrix does not match configured counts")
    points = [[float(v) for v in row] for row in matrix]
    if not all(math.isfinite(v) for row in points for v in row):
        raise BedMesh.BedMeshError("Nonfinite mesh point")
    mesh = BedMesh.ZMesh(values, name)
    mesh.build_mesh(points)
    if not all(math.isfinite(v) for row in mesh.get_mesh_matrix() for v in row):
        raise BedMesh.BedMeshError("Nonfinite interpolated mesh point")
    return mesh

def build_rectangular_mesh(defaults, name, extra, mesh_min, mesh_max, matrix, mesh_pps=None, algorithm=None):
    if defaults.get("radius") is not None:
        raise BedMesh.BedMeshError("Phase 7C only supports rectangular meshes")
    if not matrix or not matrix[0]:
        raise BedMesh.BedMeshError("Empty mesh")
    nx, ny = len(matrix[0]), len(matrix)
    if min(nx,ny)<2:
        raise BedMesh.BedMeshError("Mesh must have at least two points per axis")
    if (mesh_max[0]-mesh_min[0])/(nx-1)<1. or (mesh_max[1]-mesh_min[1])/(ny-1)<1.:
        raise BedMesh.BedMeshError("Mesh points too close together")
    params = {k: defaults[k] for k in ("mesh_x_pps","mesh_y_pps","algo","tension")}
    params.update(min_x=mesh_min[0], min_y=mesh_min[1], max_x=mesh_max[0], max_y=mesh_max[1], x_count=nx, y_count=ny)
    if mesh_pps is not None:
        params["mesh_x_pps"], params["mesh_y_pps"] = mesh_pps
    if algorithm is not None:
        params["algo"] = algorithm
    if set(extra) & set(params):
        raise BedMesh.BedMeshError("Extended mesh metadata cannot override native geometry")
    params.update(extra)
    return build_zmesh(params, name, matrix)

def load_config(config):
    raise config.get_printer().config_error("Phase 7C preview: internal compatibility module")
