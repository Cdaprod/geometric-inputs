import copy
import math
import unittest
from tooling import geometry_ir as g

def e(id,type,**kw):return dict(id=id,type=type,source="a"*64,confidence=1,**kw)
def c(id,type,refs,value=None):
    d=dict(id=id,type=type,source="a"*64,confidence=1,refs=refs)
    if value is not None:d["value"]=value
    return d
def ref(id,port=None):return dict(entity=id,**({"port":port} if port else {}))
def sketch(es,cs):return dict(schema_version=1,units="mm",context_sha256="b"*64,entities=es,constraints=cs,unresolved=[])

class ExtendedConstraints(unittest.TestCase):
    def test_radius_angle(self):
        d=sketch([e("c","circle",center=[0,0],radius=4,layer="CUT"),e("a","line",start=[0,0],end=[10,0]),e("b","line",start=[0,0],end=[5,5])],
                 [c("r","radius",[ref("c")],7),c("theta","angle",[ref("a"),ref("b")],60)])
        result=g.validate(d);self.assertEqual(result.status,"verified",result.to_dict())
        self.assertFalse(g.verify(d,result.solved_geometry))
        bad=copy.deepcopy(result.solved_geometry);next(x for x in bad if x["id"]=="c")["radius"]=8
        self.assertTrue(g.verify(d,bad))
        bad=copy.deepcopy(result.solved_geometry);next(x for x in bad if x["id"]=="c")["layer"]="OTHER"
        self.assertTrue(g.verify(d,bad))
    def test_ellipse_spline_endpoints(self):
        d=sketch([e("ellipse","ellipse",center=[0,0],major_axis=[4,0],ratio=.5,start_param=0,sweep=math.pi),
                  e("spline","spline",degree=2,control_points=[[5,1],[7,3],[9,0]],knots=[0,0,0,1,1,1],weights=[1,1,1])],
                  [c("join","coincident",[ref("ellipse","start"),ref("spline","start")])])
        result=g.validate(d);self.assertEqual(result.status,"verified",result.to_dict())
        self.assertFalse(g.verify(d,result.solved_geometry))
        bad=copy.deepcopy(result.solved_geometry);next(x for x in bad if x["id"]=="spline")["weights"][0]=2
        self.assertTrue(g.verify(d,bad))
        bad=copy.deepcopy(result.solved_geometry);next(x for x in bad if x["id"]=="spline")["layer"]="UNEXPECTED"
        self.assertTrue(g.verify(d,bad))
    def test_invalid_radius(self):
        d=sketch([e("a","line",start=[0,0],end=[1,0])],[c("r","radius",[ref("a")],1)])
        self.assertEqual(g.validate(d).status,"invalid")

if __name__=="__main__":unittest.main()
