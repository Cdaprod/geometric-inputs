import unittest
from tooling.profile_topology import analyze

def line(id,a,b):return dict(id=id,type="line",start=a,end=b)
def circle(id,c,r):return dict(id=id,type="circle",center=c,radius=r)
class TopologyTests(unittest.TestCase):
    def test_rectangle_and_crossing(self):
        rect=[line("a",(0,0),(10,0)),line("b",(10,0),(10,10)),line("c",(10,10),(0,10)),line("d",(0,10),(0,0))]
        self.assertEqual(analyze(rect,"mm")["status"],"closed_nonintersecting")
        self.assertEqual(analyze(rect[:-1],"mm")["status"],"open_or_branched")
        self.assertEqual(analyze(rect+[line("x",(-1,5),(11,5))],"mm")["status"],"intersecting")
        self.assertEqual(analyze(rect+[line("x",(2,0),(8,0))],"mm")["status"],"intersecting")
    def test_circles_and_arcs(self):
        a=circle("a",(0,0),10)
        self.assertEqual(analyze([a,circle("b",(0,0),2)],"mm")["status"],"closed_nonintersecting")
        self.assertEqual(analyze([a,circle("b",(20,0),10)],"mm")["status"],"intersecting")
        arcs=[dict(id="a",type="arc",center=(0,0),start=(5,0),end=(-5,0)),dict(id="b",type="arc",center=(0,0),start=(-5,0),end=(5,0))]
        self.assertEqual(analyze(arcs,"mm")["status"],"closed_nonintersecting")
        self.assertEqual(analyze([arcs[0],{**arcs[0],"id":"b"}],"mm")["status"],"intersecting")
    def test_branch(self):
        self.assertEqual(analyze([line("a",(0,0),(1,0)),line("b",(0,0),(0,1)),line("c",(0,0),(-1,0))],"mm")["status"],"open_or_branched")
if __name__=="__main__":unittest.main()
