"""Portable regression checks for local reconstruction and final-voxel review."""
import json
from pathlib import Path
import tempfile
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from build import build, compile_plan, walk
from calibrate import calibrate
from camera import tracer, render_camera
from evidence import changes
from quality import audit, enforce, traverse, light_at
from support import inspect
from survey import bind, survey


def box(a,b,m):
    return {"from":a,"to":b,"block":m}


def model(*parts):
    return compile_plan(dict(parts=list(parts)))


class DesignTests(unittest.TestCase):
    def test_steps(self):
        for dx,dz in ((1,0),(-1,0),(0,1),(0,-1)):
            treads={"type":"staircase","axis":"x" if dx else "z","from":[dx,1,dz],
                    "to":[2*dx,2,2*dz],"block":"oak_stairs","under":"oak_planks"}
            start,goal=(0,1,0),(3*dx,3,3*dz)
            landing=dict(pos=[3*dx,2,3*dz],block="stone")
            blocks=model(dict(pos=[0,0,0],block="stone"),treads,landing)
            self.assertFalse(inspect(blocks)["detached_blocks"])
            for a,b in ((start,goal),(goal,start)):
                self.assertFalse(traverse(blocks,a,[b],True))
            blocks[0,3,0]=("stone",())
            self.assertTrue(traverse(blocks,start,[goal],True))
            del blocks[0,3,0]
            name,states=blocks[dx,1,dz]
            for wrong in (dict(states,upside_down_bit=True),
                          dict(states,weirdo_direction=dict(states)["weirdo_direction"]^1)):
                blocks[dx,1,dz]=name,tuple(wrong.items())
                self.assertTrue(traverse(blocks,start,[goal],True))
                self.assertTrue(traverse(blocks,goal,[start],True))

    def test_jump_and_routes(self):
        plan=dict(name="Steps",spawn=[0,1,0],checkpoints=[[4,1,0]],
                  parts=[box([0,0,0],[4,0,0],"stone"),dict(pos=[2,1,0],block="stone")],
                  quality=dict(strict=True))
        blocks=compile_plan(plan)
        self.assertEqual(walk(blocks,plan),(0,1,0))
        report=audit(blocks,plan)
        self.assertEqual(report["no_jump"]["reached"],0)
        self.assertRaises(ValueError,enforce,plan,report)
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"steps.json"
            source.write_text(json.dumps(plan),encoding="utf8")
            self.assertRaises(ValueError,build,source,tmp)
            self.assertFalse(list(Path(tmp).glob("*.mcworld")))
        spec=plan["quality"]
        spec.update(passages=[{"id":"hall","from":[0,1,0],"to":[4,2,0]}],
                    routes=[dict(id="detour",goals=[[4,1,0]],avoid=[{"from":[2,1,0],"to":[2,3,0]}])])
        self.assertEqual(audit(blocks,plan)["failed"],["hall","detour"])
        del blocks[2,1,0]
        self.assertEqual(audit(blocks,plan)["failed"],["detour"])
        blocks.update(model(box([0,0,1],[4,0,1],"stone")))
        self.assertFalse(audit(blocks,plan)["failed"])
        del blocks[2,0,0]
        self.assertEqual(audit(blocks,plan)["failed"],["hall"])
        self.assertEqual(audit({(0,0,0):("water",())},{})["status"],"review")

    def test_light_and_state(self):
        plan=dict(spawn=[0,1,0],parts=[box([-1,0,-1],[3,0,1],"stone"),
                  dict(pos=[2,1,0],block="sea_lantern"),dict(pos=[1,1,0],block="glass"),
                  dict(pos=[2,1,1],block="oak_stairs@east:bottom")],
                  quality=dict(lights=[dict(id="light",pos=[0,1,0],minimum=13)],
                               landmarks=[dict(id="state",pos=[2,1,1],expect=["oak_stairs"],
                                               states=dict(upside_down_bit=False,weirdo_direction=0))]))
        blocks=compile_plan(plan)
        self.assertEqual(light_at(blocks,(0,1,0)),13)
        self.assertEqual(audit(blocks,plan)["status"],"partial")
        blocks[1,1,0]=("stone",())
        plan["quality"]["landmarks"][0]["states"]["weirdo_direction"]=False
        self.assertEqual(audit(blocks,plan)["failed"],["light","state"])

    def test_components_and_binding(self):
        row=dict(view="v1",block="stone_bricks",at="corner",confidence="high",
                 cues=["joint","texture"],note="Staggered seams")
        obs=dict(view="v1",value="three",note="Three bays")
        data=dict(groups={"zoom":"v1"},surfaces=dict(m=dict(observations=[row])),
                  components=dict(bays=dict(observations=[obs,dict(obs,view="zoom")]),
                                  back=dict(assume="flat",observations=[
                                      dict(view="v1",visible=False,note="Occluded")])))
        old=survey(data)
        self.assertEqual(old["components"]["bays"]["status"],"single")
        data["components"]["bays"]["observations"].append(dict(obs,view="v2"))
        data["components"]["back"]["observations"].append(dict(obs,view="v2"))
        new=survey(data)
        self.assertEqual(new["components"]["bays"]["status"],"confirmed")
        self.assertEqual(changes(old["components"],new["components"]),
                         {"back":"replace_inference","bays":"evidence_changed"})
        front={"type":"facade","front":"north","from":[0,1,0],"to":[12,10,0],
               "bays":3,"floors":2,"doors":[1],"wall":"$m","frame":"stone","glass":"glass",
               "mullion":"oak_planks","evidence":"bays","observed_value":"three"}
        template=dict(parts=[dict(type="group",label="front",offset=[4,2,1],parts=[front])])
        plan=bind(template,new)
        blocks=compile_plan(plan)
        self.assertEqual(blocks[5,3,1][0],"stone_bricks")
        self.assertEqual(blocks[6,4,1][0],"oak_planks")
        self.assertNotIn((10,3,1),blocks)
        self.assertEqual(blocks[10,7,-1][0],"stone")
        self.assertEqual(blocks[9,9,1][0],"glass")
        self.assertEqual(blocks[16,12,0][0],"stone")
        front["observed_value"]="four"
        self.assertRaises(ValueError,bind,template,new)
        del front["observed_value"]
        data["components"]["bays"]["observations"].append(dict(obs,view="v3",value="four"))
        self.assertRaises(ValueError,bind,template,survey(data))

    def test_roof_and_scale(self):
        for axis in "xz":
            for width in (6,7):
                roof={"type":"ridge_roof","from":[0,1,0],"to":[width,7,width],"ridge_axis":axis,
                      "overhang":1,"cover":"stone","ridge":"stone_bricks","gable":"oak_planks"}
                blocks=model(roof)
                self.assertEqual(inspect(blocks)["components"],1)
                self.assertEqual(blocks[width//2,8,width//2][0],"stone_bricks")
                self.assertNotIn((3,1,3),blocks)
                for y in range(1,8):
                    pos=(0,y,width//2) if axis=="x" else (width//2,y,0)
                    self.assertIn(pos,blocks)
        loc=[1,2,3]
        plan=dict(parts=[dict(type="group",label="a",parts=[roof])],
                  previews=[dict(eye=[1.5,2,3],calibrated=True)],
                  quality=dict(routes=[dict(start=loc,goals=[loc],avoid=[{"from":loc,"to":loc}])],
                               lights=[dict(pos=loc)],passages=[{"from":loc,"to":loc}]))
        adj=calibrate(plan,{"x":[[0,4],[8,12]]})
        self.assertEqual(adj["parts"][0]["label"],"a")
        self.assertEqual(adj["previews"][0],dict(eye=[5.5,2,3]))
        self.assertEqual(adj["quality"]["routes"][0]["avoid"][0]["from"],[5,2,3])
        self.assertEqual(adj["quality"]["lights"][0]["pos"],[5,2,3])
        self.assertEqual(plan["quality"]["lights"][0]["pos"],loc)

    def test_terrain_and_road(self):
        land=dict(type="terrain",origin=[0,0,0],step=8,heights=[[3,3],[5,5]],
                  surface="grass_block",rock="stone",bank="sand",water_y=3,relief=2,seed=7)
        blocks=model(land)
        self.assertEqual(blocks,model(land))
        self.assertNotEqual(blocks,model(dict(land,seed=8)))
        self.assertEqual(blocks[0,3,0][0],"sand")
        self.assertEqual(blocks[8,5,8][0],"grass_block")
        steep=model(dict(land,step=1,heights=[[1,4],[1,4]]))
        self.assertEqual(steep[0,1,0][0],"stone")
        self.assertEqual(steep[0,3,0],("water",(("liquid_depth",0),)))
        road=dict(type="road",points=[[1,4],[7,4]],y=3,width=4,surface="gray_concrete",
                  curb="stone_bricks",stripe="white_concrete",grade=dict(bottom=1,top=8,fill="stone"))
        built=model(land,road)
        self.assertEqual([built[3,3,z][0] for z in range(2,8)],
                         ["stone_bricks","gray_concrete","white_concrete","white_concrete",
                          "gray_concrete","stone_bricks"])
        self.assertFalse(any(x==3 and 2<=z<=7 and y>3 for x,y,z in built))
        diagonal=model(dict(road,points=[[0,0],[12,12],[12,20]]))
        self.assertTrue(all((x,3,x) in diagonal for x in range(13)))
        self.assertTrue(all((12,3,z) in diagonal for z in range(12,21)))

    def test_planting(self):
        slope=dict(type="terrain",origin=[0,0,0],step=18,heights=[[1,19],[1,19]],
                   surface="grass_block",rock="stone")
        grove={"type":"grove","from":[1,1,1],"to":[17,19,17],"density":1,
               "species":"oak","spacing":4,"seed":9}
        self.assertTrue(any(m=="oak_log" for m,_ in model(slope,grove).values()))
        self.assertFalse(any(m=="oak_log" for m,_ in model(slope,dict(grove,max_slope=0)).values()))
        plan=dict(parts=[box([0,0,0],[4,0,2],"grass_block"),
                         {"type":"greenbelt","from":[0,0,0],"to":[4,0,2],"style":"trimmed"}],
                  quality=dict(passages=[{"id":"walk","from":[1,1,0],"to":[2,2,2]}]))
        actual=compile_plan(plan)
        self.assertNotIn((1,1,1),actual)
        self.assertEqual(actual[3,1,1][0],"oak_leaves")

    def test_camera(self):
        cam=dict(eye=[.5,.5,0],yaw=0,down=0,hfov=24,size=[48,48],far=6)
        back=dict(pos=[0,0,3],block="red_concrete")
        for name in ("glass","water@source","oak_leaves"):
            front=dict(pos=[0,0,2],block=name)
            a,b=model(front,back),model(front)
            self.assertEqual(tracer(a,cam)(24,24)[0],name.split("@")[0])
            self.assertNotEqual(render_camera(a,cam,None),render_camera(b,cam,None))
            flat=dict(cam,textured=False)
            self.assertEqual(render_camera(a,flat,None),render_camera(b,flat,None))
        for name in ("iron_bars","glass_pane","oak_fence"):
            test=dict(cam,eye=[.15,.45,0])
            thin=dict(pos=[0,0,2],block=name)
            self.assertIsNone(tracer(model(thin),test)(24,24))
            connected=model(thin,dict(pos=[-1,0,2],block="stone"))
            self.assertEqual(tracer(connected,test)(24,24)[0],name)


def run():
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(DesignTests))
    if not result.wasSuccessful():
        raise ValueError("Quality regression")


if __name__=="__main__":
    run()
