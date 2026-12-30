import importlib.util
from pathlib import Path
import tempfile
import unittest
from types import ModuleType, SimpleNamespace
import sys

FILES=Path(__file__).resolve().parents[1]/"overlay/files"
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
patch=load("patch_phase7c",FILES/"patch_phase7c.py")
package=ModuleType("phase7c_fixture")
package.__path__=[]
sys.modules[package.__name__]=package
bed=ModuleType("phase7c_fixture.bed_mesh")
bed.BedMeshError=ValueError
bed.verify_mesh_params=lambda params,error:None
class Mesh:
    def __init__(self,params,name): self.params=params; self.name=name
    def build_mesh(self,points): self.points=points
    def get_mesh_matrix(self): return self.points
bed.ZMesh=Mesh
sys.modules[bed.__name__]=bed
helper=load("phase7c_fixture.compat",FILES/"ratos_beacon_compat.py")

class Command:
    error=ValueError
    def __init__(self,params=None): self.params=params or {}
    def get(self,name,default=None): return self.params.get(name,default)
    def get_command(self): return "TEST"
    def create_subcommand(self,command,line,params): return Command(params)

class Policies(unittest.TestCase):
    def setUp(self):
        self.beacon=SimpleNamespace(id=SimpleNamespace(is_unnamed=lambda:True))
        self.target=SimpleNamespace(beacon=self.beacon,probe_name="beacon_contact")
        self.beacon.registered_probe_contact=self.target
        self.registry=SimpleNamespace(get_probe=lambda name:self.target if name=="beacon_contact" else None,
            get_command_probe=lambda command:self.target if command.get("PROBE")=="beacon_contact" else None)
        self.printer=SimpleNamespace(lookup_object=lambda *_:self.registry)
        self.params={"PROBE_METHOD":"contact","SAMPLES":"3","SAMPLES_DROP":"1"}
        self.mesh_params={"min_x":0.,"min_y":0.,"max_x":20.,"max_y":20.,"x_count":3,"y_count":3,"mesh_x_pps":0,"mesh_y_pps":0,"algo":"direct","tension":.2}

    def test_explicit_native_probe(self):
        child=helper.select_probe_command(self.printer,self.beacon,Command(),self.params)
        self.assertEqual(child.get("PROBE"),"beacon_contact")
        self.assertEqual(child.get("SAMPLES_DROP"),"1")
        self.assertEqual(child.get("METHOD"),"automatic")

    def test_no_default_probe_fallback(self):
        self.registry.get_probe=lambda _:None
        with self.assertRaises(ValueError):
            helper.select_probe_command(self.printer,self.beacon,Command(),self.params)

    def test_reject_conflicting_probe(self):
        with self.assertRaises(ValueError):
            helper.select_probe_command(self.printer,self.beacon,Command({"PROBE":"beacon_proximity"}),self.params)

    def test_reject_manual_and_named_sensor(self):
        for params in ({"METHOD":"manual"},{"SENSOR":"other"}):
            with self.assertRaises(ValueError):
                helper.select_probe_command(self.printer,self.beacon,Command(params),self.params)

    def test_mesh_copies_input(self):
        matrix=[[0.]*3 for _ in range(3)]
        mesh=helper.build_zmesh(self.mesh_params,"test",matrix)
        mesh.params["min_x"]=5
        mesh.points[0][0]=3
        self.assertEqual(matrix[0][0],0)
        self.assertEqual(self.mesh_params["min_x"],0)

    def test_reject_nonfinite_and_bad_dimensions(self):
        for matrix in ([[0.]],[[0.,0.,0.],[0.,float("nan"),0.],[0.,0.,0.]]):
            with self.assertRaises(ValueError):
                helper.build_zmesh(self.mesh_params,"bad",matrix)

    def test_reject_geometry_override_by_metadata(self):
        defaults={"radius":None,"mesh_x_pps":0,"mesh_y_pps":0,"algo":"lagrange","tension":.2}
        with self.assertRaises(ValueError):
            helper.build_rectangular_mesh(defaults,"bad",{"max_x":1},(0,0),(20,20),[[0.]*3 for _ in range(3)])

    def test_loader_block(self):
        class A:
            def config_error(self,msg): return ValueError(msg)
        with self.assertRaises(ValueError):
            helper.load_config(SimpleNamespace(get_printer=lambda:A()))

    def test_hash_rejection_no_writes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"configuration"
            for rel in patch.BEFORE:
                path=root/rel
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text("invalid")
            with self.assertRaises(RuntimeError):
                patch.patch(Path(d),FILES/"ratos_beacon_compat.py")
            self.assertTrue(all((root/rel).read_text()=="invalid" for rel in patch.BEFORE))
            self.assertFalse((root/"klippy/ratos_beacon_compat.py").exists())

if __name__=="__main__":
    unittest.main()
