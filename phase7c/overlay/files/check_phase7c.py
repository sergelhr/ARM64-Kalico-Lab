#!/usr/bin/env python3
"""Native Kalico/Beacon software-only review. All hardware objects are fake."""
import argparse
import configparser
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace
from check_phase7b import FakePrinter, FakeConfig, require, expect_error

class Config(FakeConfig):
    def __init__(self, p, name, values=None, beacon=False):
        super().__init__(p,name)
        self.values=values or {}
        self.beacon=beacon
    def getfloat(self, name, default=None, **kw):
        return self.values.get(name, default)
    def get(self, name, default=None):
        return self.values.get(name, default)
    def has_section(self,name):
        return name=="beacon" and self.beacon

def review(repo, kalico):
    from klippy import compat
    compat.install()
    from klippy.gcode import GCodeDispatch, Coord
    from klippy.extras import probe, bed_mesh, beacon, ratos_homing, beacon_mesh, beacon_true_zero_correction as tzc, beacon_user_z_offset as user, ratos_beacon_compat as bc
    from klippy.extras import ratos, named_offsets
    source=repo/"configuration/klippy"
    for module in (ratos_homing, beacon_mesh, tzc, user, bc, ratos, named_offsets):
        name=module.__name__.split(".")[-1]
        require(Path(module.__file__).resolve()==(source/(name+".py")).resolve(),"Unexpected extension source "+name)
    require(Path(beacon.__file__).resolve()==(kalico.parent/"beacon_klipper/beacon.py").resolve(),"Unexpected Beacon source")
    p=FakePrinter(GCodeDispatch.error)
    g=GCodeDispatch(p)
    p.objects["gcode"]=g
    for module in (ratos_homing,beacon_mesh,tzc,user,bc,ratos,named_offsets):
        expect_error(ValueError,lambda m=module:m.load_config(Config(p,m.__name__)),"live loader")
    # Actual native ProbeList and command context, fake registered probes.
    registry=probe.ProbeList(p)
    p.objects["probe_list"]=registry
    sensor=SimpleNamespace(id=SimpleNamespace(name=None,is_unnamed=lambda:True))
    contact=SimpleNamespace(probe_name="beacon_contact",beacon=sensor)
    prox=SimpleNamespace(probe_name="beacon_proximity",beacon=sensor)
    sensor.registered_probe_contact=contact
    sensor.registered_probe_proximity=prox
    p.objects["beacon"]=sensor
    registry.probes={contact.probe_name:contact,prox.probe_name:prox}
    registry.default_probe=(prox.probe_name,prox)
    parent=g.create_gcode_command("REVIEW","REVIEW",{})
    h=beacon_mesh.CotemporalProbingHelper.__new__(beacon_mesh.CotemporalProbingHelper)
    h.printer=p
    h.beacon=sensor
    h._beacon_proximity_offsets=(0.,22.5,2.)
    for kind,expected,samples,drop in ((beacon_mesh.ProbeCommandKind.CONTACT_SINGLE,contact,"1","0"),
        (beacon_mesh.ProbeCommandKind.CONTACT_MULTI,contact,"3","1"),(beacon_mesh.ProbeCommandKind.PROXIMITY,prox,"1","0")):
        child=h._get_probe_command(parent,kind)
        require(registry.get_command_probe(child) is expected,"Wrong native Beacon probe")
        require(child._context is parent._context,"Lost command context")
        require(child.get("SAMPLES")==samples and child.get("SAMPLES_DROP")==drop,"Changed sample policy")
    wrong=g.create_gcode_command("REVIEW","REVIEW PROBE=beacon_proximity",{"PROBE":"beacon_proximity"})
    expect_error(g.error,lambda:h._get_probe_command(wrong,beacon_mesh.ProbeCommandKind.CONTACT_SINGLE),"conflicting explicit probe")
    wrong_sensor=g.create_gcode_command("REVIEW","REVIEW SENSOR=other",{"SENSOR":"other"})
    expect_error(g.error,lambda:h._get_probe_command(wrong_sensor,beacon_mesh.ProbeCommandKind.CONTACT_SINGLE),"unsupported sensor")
    del registry.probes["beacon_contact"]
    expect_error(g.error,lambda:h._get_probe_command(parent,beacon_mesh.ProbeCommandKind.CONTACT_SINGLE),"missing native contact probe")
    registry.probes["beacon_contact"]=contact
    # Native BeaconTracker multiplexes PROBE_METHOD and native PROBE=. Use the
    # actual registration/dispatch functions, not a sensor or actual probe.
    route=[]
    g.register_command("PROBE",lambda cmd:route.append(("native",cmd.get("PROBE"))))
    tracker=beacon.BeaconTracker.__new__(beacon.BeaconTracker)
    tracker.gcode=g
    tracker.gcodes={}
    tracker.printer=p
    tracker.register_gcode_command(None,"PROBE",lambda cmd:route.append(("beacon",cmd.get("PROBE_METHOD","default"))),"Fake probe route")
    p.send_event("klippy:ready")
    g.run_script("PROBE PROBE_METHOD=contact")
    g.run_script("PROBE PROBE=beacon_contact")
    g.run_script("PROBE")
    require(route==[("beacon","contact"),("native","beacon_contact"),("beacon","default")],"Beacon dispatcher route mismatch")
    # Homing wrapper: hardware-free native GCodeDispatch and template callback.
    status={"homed_axes":"xy"}
    hops=[]
    position=[100.,100.,1.,0.]
    tool=SimpleNamespace(get_kinematics=lambda:SimpleNamespace(get_status=lambda _:status),
          get_position=lambda:list(position),manual_move=lambda pos,speed:hops.append((pos,speed)),
          set_position=lambda *a,**k:(_ for _ in ()).throw(RuntimeError("Fabricated homing")))
    p.objects["toolhead"]=tool
    native=[]
    g.register_command("G28",lambda cmd:native.append(cmd.get_commandline()))
    contexts=[]
    template=SimpleNamespace(create_template_context=lambda:{},run_gcode=lambda cmd,ctx:(contexts.append(ctx),cmd.run_script("G28 Z")))
    p.load_object=lambda config,name:SimpleNamespace(load_template=lambda *_:template)
    home=ratos_homing.RatOSHoming(Config(p,"ratos_homing",{"z_hop":5.0,"axes":"XYZ"}))
    expect_error(g.error,lambda:g.run_script("G28"),"unknown Z hop")
    require(not hops and not native and not contexts and status["homed_axes"]=="xy","Unhomed Z advanced")
    status["homed_axes"]="xyz"
    g.run_script("G28 Z")
    require(hops==[([None,None,5.0],15.)] and native==["G28 Z"] and len(contexts)==1 and not home.in_script,"Known-Z hop/recursive homing dispatch failed")
    # No actual physical homing was attempted: both registered routes are fake.
    # Actual native ZMesh and profile manager, no actual BedMesh transform.
    writes=[]
    configfile=SimpleNamespace(set=lambda *args:writes.append(args))
    p.objects["configfile"]=configfile
    class MeshStore:
        def __init__(self):
            self.z_mesh=None
            self.bmc=SimpleNamespace(orig_config={"radius":None,"mesh_x_pps":0,"mesh_y_pps":0,"algo":"lagrange","tension":.2})
            self.pmgr=bed_mesh.ProfileManager.__new__(bed_mesh.ProfileManager)
            self.pmgr.name="bed_mesh"; self.pmgr.printer=p; self.pmgr.gcode=g
            self.pmgr.bedmesh=self; self.pmgr.profiles={}
        def get_mesh(self): return self.z_mesh
        def set_mesh(self,mesh): self.z_mesh=mesh
        def update_status(self): pass
    store=MeshStore()
    mesh=beacon_mesh.BeaconMesh.__new__(beacon_mesh.BeaconMesh)
    mesh.printer=p; mesh.bed_mesh=store; mesh.ratos=SimpleNamespace(debug_echo=lambda *_:None,console_echo=lambda *_:None)
    mesh.reactor=SimpleNamespace(monotonic=lambda:0.,pause=lambda t:t)
    meta={"ratos_mesh_version":1,"ratos_bed_temp":60.0,"ratos_mesh_kind":"measured","ratos_beacon_probe_method":"proximity"}
    cp=dict(meta,ratos_mesh_kind="compensation",ratos_beacon_probe_method="cotemporal_offset_aligned")
    points=[[0.,.1,.2],[0.,.1,.2],[0.,.1,.2]]
    mesh._install_and_save_new_mesh("measured",meta,(10.,10.),(30.,30.),points)
    initial=store.get_mesh()
    require(initial.get_mesh_params()["algo"]=="direct" and initial.get_probed_matrix()==points,"Native mesh construction failed")
    require(store.pmgr.get_profiles()["measured"]["mesh_params"]["ratos_mesh_kind"]=="measured","Native profile metadata failed")
    mesh._install_and_save_new_mesh("comp",cp,(0.,0.),(40.,40.),[[.1]*3 for _ in range(3)])
    store.set_mesh(initial)
    require(mesh.apply_scan_compensation("comp") is True,"Native mesh compensation failed")
    result=store.get_mesh()
    require(result.get_probed_matrix()==[[.1,.2,.3]]*3,"Incorrect simulated compensation")
    require(initial.get_probed_matrix()==points and initial.get_mesh_params()["ratos_mesh_kind"]=="measured","Original mesh was mutated")
    require(store.pmgr.get_profiles()["measured"]["mesh_params"]["ratos_mesh_kind"]=="compensated","New profile not saved")
    mesh._install_and_save_new_mesh("small",cp,(12.,12.),(28.,28.),[[0.]*3 for _ in range(3)])
    store.set_mesh(initial)
    require(mesh.apply_scan_compensation("small") is False and store.get_mesh() is initial,"Out-of-bounds compensation accepted")
    before=len(writes)
    expect_error(beacon_mesh.RatOSBeaconMeshError,lambda:mesh._install_and_save_new_mesh("bad",meta,(10.,10.),(30.,30.),[[0.,0.,0.],[0.,float("nan"),0.],[0.,0.,0.]]),"nonfinite mesh")
    require(len(writes)==before and store.get_mesh() is initial,"Invalid mesh changed state")
    restored=mesh._create_zmesh_from_profile("measured")
    require(restored.get_probed_matrix()==result.get_probed_matrix(),"Native profile rebuild failed")
    interp=bc.build_rectangular_mesh(store.bmc.orig_config,"interpolated",meta,(10.,10.),(30.,30.),points,(1,1),"lagrange")
    require(len(interp.get_mesh_matrix())==5 and len(interp.get_mesh_matrix()[0])==5,"Interpolation settings ignored")
    # True zero probe selection and paired end event semantics, no probing.
    true=tzc.BeaconTrueZeroCorrection.__new__(tzc.BeaconTrueZeroCorrection)
    true.printer=p
    true.use_error_corrected_probing=True
    child=true._prepare_probe_command(parent)
    require(registry.get_command_probe(child) is contact and child.get("SAMPLES_DROP")=="1","True-zero contact route failed")
    resets=[]
    true.named_offsets=SimpleNamespace(reset=lambda name:resets.append(name))
    for success in (False,True):
        true._handle_homing_move_end(SimpleNamespace(get_axes=lambda:[2],homing_successful=success),[])
    true._handle_homing_move_end(SimpleNamespace(get_axes=lambda:[0,1],homing_successful=True),[])
    require(resets==["true_zero_correction"]*2,"Stale Z correction invalidation failed")
    session=tzc.ProbingSession.__new__(tzc.ProbingSession)
    session.tzc=SimpleNamespace(name="preview",z_rejection_threshold=.075,low_z_rejection_threshold=-.15)
    session.gcmd=parent
    session._samples=[0.]
    session._take=4; session._keep=3
    expect_error(g.error,lambda:session._probe_finalize(None,[[0.,0.,float("nan")]]),"nonfinite true zero")
    require(session._samples==[0.],"Invalid true-zero sample mutated state")
    require(session._probe_finalize(None,[[0.,0.,.01],[0.,0.,.02],[0.,0.,.03]])=="done"
            and math.isclose(session._finalize_result,.01),"True-zero synthetic calculation failed")
    # Real gcode dispatch through a fake named-offset manager and configfile.
    offsets=[]; explicit=[]
    p.objects["ratos"]=SimpleNamespace()
    p.objects["named_offsets"]=SimpleNamespace(set=lambda name,**kwargs:offsets.append((name,kwargs)))
    p.objects["gcode_macro RatOS"]=SimpleNamespace(variables={"beacon_contact_start_print_true_zero":True})
    p.objects["gcode_move"]=SimpleNamespace(get_status=lambda:{"homing_origin":Coord(0,0,.02,0)})
    g.register_command("Z_OFFSET_APPLY_PROBE",lambda cmd:explicit.append(cmd.get("PROBE","native")))
    u=user.BeaconUserZOffsetManager(Config(p,"beacon_user_z_offset",{"z_offset":.1},beacon=True))
    u._handle_connect()
    require(offsets==[("user_probe_z_offset",{"z":.1})],"Configured user offset not applied")
    g.run_script("Z_OFFSET_APPLY_PROBE")
    require(writes[-1]==("beacon_user_z_offset","z_offset","0.12000"),"User offset save staging failed")
    n=len(writes)
    g.run_script("Z_OFFSET_APPLY_PROBE PROBE=beacon_proximity")
    require(explicit==["beacon_proximity"] and len(writes)==n,"Explicit native offset route overridden")
    g.run_script("Z_OFFSET_APPLY_PROBE CLEAR=1")
    require(writes[-1]==("beacon_user_z_offset","z_offset","0.0"),"User offset clear staging failed")
    # Check the patched included template without activating it. Keep the
    # pinned Beacon dispatch wrapper for existing RatOS PROBE_METHOD macros.
    template=repo/"configuration/z-probe/beacon.cfg"
    text=template.read_text()
    cfg=configparser.RawConfigParser()
    cfg.read_string("[beacon]"+text.split("[beacon]",1)[1].split("[beacon_user_z_offset]",1)[0])
    require(cfg.getboolean("beacon","register_as_probe") and cfg.get("beacon","default_probe_method")=="proximity"
            and not cfg.getboolean("beacon","prefixed_probe_commands"),"Beacon dispatch template policy changed")
    require(not p.shutdowns, "Unexpected fake shutdown")
    return {"native_probe_registry":"passed","native_beacon_command_dispatch":"passed",
            "contact_proximity_context_and_samples":"passed","unsafe_unhomed_z_hop_rejected":True,
            "known_z_hop_fake_only":len(hops),"native_mesh_and_profile_manager":"passed",
            "mesh_compensation_and_bounds":"passed","nonfinite_mesh_and_truezero_rejected":True,
            "true_zero_contact_and_offset_invalidation":"passed","user_offset_native_dispatch_and_staging":"passed",
            "live_loaders_rejected":True, "hardware_objects_created":False}

def verify_generated_candidate(repo, kalico, path):
    # Reparse the actual Phase 5 synthetic bundle against the patched template
    # tree. The native parser is used; no config is placed in the live directory.
    import check_phase5
    payload=json.loads(path.read_text())
    require(payload["operational"] is False and payload["hardwareTested"] is False,
            "Expected synthetic config bundle")
    require(len(payload["results"])==1 and payload["results"][0]["label"]=="ratrig-vcore32h-400-review",
            "Unexpected hardware review bundle")
    original=check_phase5.audit
    def audit(cfg, seen, klipper):
        require(cfg.getboolean("beacon","register_as_probe")
                and cfg.get("beacon","default_probe_method")=="proximity"
                and not cfg.getboolean("beacon","prefixed_probe_commands"),
                "Generated config overrides the single-Beacon policy")
        return original(cfg,seen,klipper)
    check_phase5.audit=audit
    try:
        result=check_phase5.parse(repo,kalico,payload["results"][0])
    finally:
        check_phase5.audit=original
    require(set(result["non_native_section_prefixes"])=={"beacon_adaptive_heat_soak","resonance_generator"},
            "Unexpected remaining unresolved sections")
    return {"native_parser":True,"profile":payload["results"][0]["label"],
            "unresolved":result["non_native_section_prefixes"],"operational":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo",type=Path); parser.add_argument("kalico",type=Path); parser.add_argument("output",type=Path); parser.add_argument("--candidate",type=Path)
    a=parser.parse_args()
    lifecycle=review(a.repo.resolve(),a.kalico.resolve())
    source=a.repo/"configuration/klippy"
    report={"stage":"phase7c-beacon-homing-review","hardware_tested":False,"operational":False,
            "printer_config_activated":False,"lifecycle":lifecycle,
            "linked_load_blocked":["ratos_homing","beacon_mesh","beacon_true_zero_correction","beacon_user_z_offset","ratos_beacon_compat"],
            "unlinked":["beacon_adaptive_heat_soak","resonance_generator"],
            "sha256":{n:hashlib.sha256((source/(n+".py")).read_bytes()).hexdigest() for n in
                ("ratos_homing","beacon_mesh","beacon_true_zero_correction","beacon_user_z_offset","ratos_beacon_compat")}}
    if a.candidate:
        report["generated_configuration"]=verify_generated_candidate(a.repo.resolve(),a.kalico.resolve(),a.candidate)
    a.output.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps(report,indent=2,sort_keys=True))

if __name__=="__main__":
    main()
