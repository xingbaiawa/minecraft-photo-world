"""Offline regression checks for the packaged skill."""
import json
from pathlib import Path
import tempfile
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import read,check
from build import build,compile_plan,walk
from calibrate import calibrate
from compare import compare,grade_report
from levels import estimate
from camera import render_camera
from measure import measure
from fuse import fuse,resolve
from inspect_world import logical
from bedrock import records
from io import BytesIO
from survey import survey,bind,candidate,for_fusion
from site_scale import layout, size_check

def test_fusion():
    face=dict(id="a",origin=[-10,70,4],axes=["+x","-y"],span=[20,12],
              corners=[[0,0],[400,0],[400,240],[0,240]],
              points={"mid":[200,120],"left":[40,60]},pixel_error=1)
    repeat=dict(face,id="crop",corners=[[5,3],[805,3],[805,483],[5,483]],
                points={"mid":[405,243],"left":[85,123]})
    side=dict(face,id="b",corners=[[0,0],[400,0],[300,240],[100,240]],
              points={"mid":[200,160],"left":[72,96]})
    wrong=dict(face,id="c",corners=[[0,0],[400,0],[360,240],[40,240]],
               points={"mid":[320,160]})
    sample={"planes":[face,repeat,side,wrong]}
    results=fuse(sample)
    check(results["mid"]["grid"]==[0,64,4] and results["mid"]["support"]==2
          and results["mid"]["independent"]==3,"Duplicate or outlier counted")
    check(results["left"]["grid"]==[-8,67,4],"Off-axis match")
    template={"parts":[{"pos":{"anchor":"mid","offset":[1,2,0]},"block":"stone"}]}
    check((1,66,4) in compile_plan(resolve(template,results)),"Binding")
    for pair,want in [([face,wrong],"conflict"),([face,repeat],"single"),
                      ([dict(face,points={"mid":[650,100]})],"unusable"),
                      ([dict(face,pixel_error=24)],"unusable")]:
        r=fuse({"planes":pair})
        check(r["mid"]["status"]==want,"Ambiguity handling")
        try:
            resolve(template,r)
        except ValueError:
            continue
        raise ValueError("Unverified geometry accepted")

def test_geometry():
    for kind in ("cone","dome"):
        roof=compile_plan({"parts":[dict(type=kind,center=[0,5,0],height=5,
                                         radius=19,hollow=True,block="stone")]})
        check((0,5,0) not in roof and (0,9,0) in roof,"Shell cavity")
        # All cells must belong to a single face-connected shell.
        todo=[(0,9,0)]
        visited=set(todo)
        while todo:
            x,y,z=todo.pop()
            for dx,dy,dz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)):
                p=(x+dx,y+dy,z+dz)
                if p in roof and p not in visited:
                    visited.add(p)
                    todo.append(p)
        check(len(visited)==len(roof),"Disconnected roof")
    stairs={"spawn":[0,1,6],"checkpoints":[[0,6,0]],"parts":[
        {"from":[-1,0,0],"to":[2,0,6],"block":"stone"},
        {"from":[-1,5,0],"to":[2,5,6],"block":"stone"},
        {"type":"staircase","from":[0,1,5],"to":[1,5,1],"axis":"z",
         "block":"oak_stairs","cut":True}]}
    b=compile_plan(stairs)
    check(dict(b[1,2,4][1])["weirdo_direction"]==3 and walk(b,stairs)==(0,1,6),"Stair access")
    arch=compile_plan({"parts":[{"type":"arch","from":[-3,0,0],"to":[3,6,1],"block":"stone"}]})
    check((0,6,1) in arch and (3,4,0) not in arch and (3,3,1) in arch,"Arch")

def test_levels():
    cam=dict(eye=[0,10,0],yaw=0,down=0,hfov=90,size=[200,120])
    reflected=dict(cam,alignment=dict(sign=[-1,1],offset=[0,1,0]),eye=[1,11,0])
    other=dict(cam,eye=[0,10,-10])
    example=dict(xz=[2,10],pixels=dict(a=[120,90],b=[110,75],c=[80,90],d=[120,90]),check_surface=7)
    data=dict(cameras=dict(a=cam,b=other,c=reflected,d=cam),pixel_error=.5,
              points=dict(one=example,bad=dict(xz=[2,10],pixels=dict(a=[150,90])),
                          clash=dict(xz=[2,10],pixels=dict(a=[120,90],b=[110,55]))))
    out=estimate(data)
    check(out["one"]["independent"]==3 and out["one"]["full_block_y"]==6
          and out["one"]["holdout_error"]==0,"Coordinate or duplicate in height estimate")
    check(out["bad"]["status"]=="unusable" and out["clash"]["status"]=="conflict","Ambiguous heights")
    group=dict(type="group",offset=[1,-2,5],parts=[dict(type="repeat",offset=[0,4,0],
               step=[2,0,0],count=2,part={"block":"oak_leaves","pos":[0,0,0]})])
    p=dict(parts=[group])
    blocks=compile_plan(p)
    check(set(blocks)=={(1,2,5),(3,2,5)} and compile_plan(calibrate(p,{}))==blocks,"Group offset")
    check(dict(blocks[1,2,5][1])["persistent_bit"],"Persistent leaves")
    res=grade_report(blocks,{(1,2,5):("stone",()),(3,3,5):("stone",())},
                     dict(default=2,patches=[[3,5,3,5,1]]))
    check(res["below"]["occupancy_iou"] is None and res["floor"]["matching_names"]==0 and
          res["above"]["extra"]==1 and res["above"]["missing"]==1,"Terrain split")

def test_survey():
    def rejected(f,*args):
        try:
            f(*args)
        except ValueError:
            return
        raise ValueError("Accepted unresolved or invalid survey input")
    row=dict(view="a",at="lintel",block="stone_bricks",cues=["texture","joint"],
             confidence="high",note="Offset masonry joints",alternatives=["brick_block"])
    dup=dict(row,view="crop")
    other=dict(row,view="b",block="smooth_stone")
    same=dict(other,view="c")
    weak=dict(row,cues=["lighting","color"])
    guessed=dict(block="stone",reason="Temporary infill")
    def sample(*rows,**kwargs):
        return survey(dict(groups={"crop":"a"},surfaces=dict(m=dict(observations=rows,**kwargs))))
    def surface(*rows):
        return sample(*rows)["surfaces"]["m"]
    check(surface(row,dup)["status"]=="single","Duplicate crop")
    check(surface(row,other)["status"]=="conflict","Hidden disagreement")
    check(surface(row,dict(dup,block="stone"))["status"]=="conflict","Within-view conflict")
    check(surface(weak)["selected"] is None and surface(dict(row,confidence="medium"))["selected"] is None,
          "Overconfident identification")
    check(surface(dict(row,block="oak_stairs@west"))["identity"]["selected"]=="oak_stairs"
          and not surface(dict(row,block="oak_stairs@west"))["selected"],"Implicit stair half")
    for name in ("ladder","smooth_stone_slab","oak_log","lantern","trapdoor","lava","cobblestone_wall"):
        check(candidate(name)[1]=="missing_state","Implicit state "+name)
    rejected(candidate,"ladder@up")
    rejected(candidate,dict(name="ladder",states={"facing_direction":True}))
    rejected(candidate,dict(name="lantern",states={"hanging":1}))
    for spec,state,value in [("lantern@hanging","hanging",True),("ladder@west","facing_direction",4),
            ("oak_stairs@north:top","weirdo_direction",3),("lava@source","liquid_depth",0),
            ("oak_log@z","pillar_axis","z")]:
        check(candidate(spec)[0]["states"][state]==value,"State mismatch")
    template=dict(parts=[dict(type="group",parts=[dict(type="repeat",count=2,step=[1,0,0],
                  part=dict(pos=[0,1,0],mix={"$m":1}))])],blocks=[dict(pos=[0,2,0],block="$m")])
    rejected(bind,template,sample(row,other))
    early=bind(template,sample(weak,assume=guessed))
    late=bind(template,sample(row,dup,other,same,assume=guessed))
    check("palette" not in template and len(early["inference_notes"])==1 and
          "inference_notes" not in late and len(compile_plan(late))==3 and
          all(b[0]=="smooth_stone" for b in compile_plan(late).values()),"New view correction")
    wall=dict(block=dict(name="$m",states={"facing_direction":2}),pos=[0,1,0])
    bound=bind(dict(parts=[wall]),sample(dict(row,block="ladder")))
    check(compile_plan(bound)[0,1,0][0]=="ladder","Deferred orientation")

    horizontal={"axis":"x","surface":"m","from":[80,0],"to":[320,0],"unit":"grid",
                "count":12,"note":"Seams"}
    vertical={**horizontal,"axis":"y","from":[200,0],"to":[200,20],"count":1,"unit":"slab_height"}
    view=dict(view="a",id="v1",face="face",origin=[0,8,0],axes=["+x","-y"],pixel_error=.25,
              corners=[[0,0],[400,0],[400,320],[0,320]],points={"mid":[200,160]},
              runs=[horizontal,vertical])
    tile=dict(row,block="smooth_stone_slab",cues=["joint","shape"])
    data=dict(surfaces=dict(m=dict(observations=[tile,dict(tile,view="b")])),planes=[view])
    result=survey(data)
    geom=for_fusion(data,result)
    check(geom["planes"][0]["span"]==[20,8] and fuse(geom)["mid"]["grid"]==[10,4,0],
          "Grid or vertical half-block scale")
    second=dict(view,id="v2",view="b",runs=[dict(horizontal,count=15)])
    pair=dict(data,planes=[view,second])
    conflict=survey(pair)
    check(conflict["scales"]["face"]["x"]["status"]=="conflict","Conflicting spans")
    rejected(for_fusion,pair,conflict)
    for delta,reason in [({"to":[320,50]},"off_axis"),({"to":[81,0]},"too_short"),
                         ({"from":[-1,0]},"outside"),({"unit":"slab_height"},"unverified_slab_height")]:
        changed=dict(data,planes=[dict(view,runs=[{**horizontal,**delta}])])
        check(survey(changed)["scales"]["face"]["x"]["runs"][0]["reason"]==reason,"Bad grid")
    rejected(survey,dict(data,planes=[dict(view,runs=[dict(horizontal,count=0)])]))
    grid=dict(kind="grid",reference="wall",span=80,face="face",axis="x")
    design=dict(kind="design",reference="canopy",span=40,blocks=18,note="Estimated")
    floor=dict(kind="minimum",reference="aisle",span=8,blocks=4,note="Two lanes")
    site=dict(extent=[[10,5],[210,105]],references=[design,grid,floor])
    measured=survey(dict(data,site=site))["site"]
    check(measured["size"]==[50,25] and measured["basis"]=="grid"
          and measured["review"]==["aisle","canopy"],"A guess overrode the measured grid")
    rejected(survey,dict(pair,site=site))
    rejected(survey,dict(data,site=dict(site,references=[dict(grid,axis="y")])))
    specified=dict(kind="target",reference="width",span=200,blocks=80)
    top=survey(dict(data,site=dict(site,references=[design,grid,specified])))["site"]
    check(top["basis"]=="target" and top["size"]==[80,40],"Explicit scale lost")


def test_site_scale():
    def reject(fn,*args):
        try:
            fn(*args)
        except ValueError:
            return
        raise AssertionError("Invalid site accepted")

    base=dict(kind="design",reference="hall",span=8,blocks=12,note="Three bays")
    side=dict(base,span=4,blocks=6)
    extra=dict(base,reference="path",span=2,blocks=5,check=True)
    site=dict(bounds=[[-7,15,2],[12,28,11]],references=[side,base,base,extra],
              zones=dict(left=[[-7,2],[0,12]],right=[[0,2],[13,12]]),
              points=dict(entry=[-6.5,2.5],end=[12.5,11.5]),check_groups={"wing":"left"})
    result=layout(site,{})
    left,right=result["zones"].values()
    check(result["previous_size"]==[20,10] and result["size"]==[30,15]
          and result["area_ratio"]==2.25 and result["review"]==["path"]
          and result["status"]=="ready" and sum(r["fitted"] for r in result["references"])==1,
          "Site scale, deduplication or holdout error")
    check(left["to"][0]+1==right["from"][0] and left["size"]==[11,15]
          and result["points"]=={"entry":[-7,2],"end":[22,16]},"Incorrect edge quantization")
    flip=layout(dict(site,axes=["-z","+x"],origin=[0,0]),{})
    check(flip["size"]==[15,30] and flip["points"]["entry"]==[0,29]
          and flip["zones"]["right"]["to"][1]+1==flip["zones"]["left"]["from"][1],
          "Inverted axis or missing cell")
    bigger=layout(dict(site,references=[base,dict(extra,kind="minimum",check=False)]),{})
    check(bigger["size"]==[50,25] and bigger["status"]=="ready" and bigger["raised_to_minimum"],
          "Under-sized circulation")
    again=layout(dict(bounds=[[-7,0,2],[22,5,16]],references=[dict(base,span=12)]),{})
    check(again["size"]==[30,15] and again["scale"]==1,"Compounding an earlier revision")
    clash=layout(dict(site,references=[base,dict(extra,check=False)]),{})
    check(clash["status"]=="conflict","Conflicting design scales not caught")
    reject(bind,{},dict(site=clash))
    for changed in [dict(axes=["+x","-x"]),dict(extent=[[0,0],[1,1]]),
                    dict(references=[extra]),dict(references=[dict(base,span=0)]),
                    dict(points={"bad":[13,12]}),dict(zones={"bad":[[-8,2],[-1,5]]}),
                    dict(zones={"left":[[0,2],[.01,5]]}),dict(check_groups={"wing":"none"})]:
        reject(layout,dict(site,**changed),{})

    def floor(zone):
        return {"from":{"zone":zone,"y":63},"to":{"zone":zone,"y":63},"block":"stone"}
    template=dict(name="Site",parts=[dict(type="group",label="wing",parts=[floor("left")]),floor("right")],
                  spawn=dict(site_point="entry",y=64),checkpoints=[dict(site_point="end",y=64)])
    plan=bind(template,dict(site=result))
    groups={}
    blocks=compile_plan(plan,group_report=groups)
    check(plan["site_target"]==[30,15] and len(blocks)==450 and groups["wing"]["passed"]
          and walk(blocks,plan)==(-7,64,2) and plan["inference_notes"]==["Three bays"]
          and "site_target" not in template,"Zone binding or walkable surface gap")
    adjusted=calibrate(plan,{"z":[[2,3],[16,17]]})
    rechecked={}
    shifted=compile_plan(adjusted,group_report=rechecked)
    check(groups==rechecked and walk(shifted,adjusted)==(-7,64,3),"Site groups lost in calibration")
    reject(bind,dict(template,site_target=[20,10]),dict(site=result))
    reject(bind,template,{})
    reject(bind,dict(template,spawn=dict(site_point="absent",y=64)),dict(site=result))
    reject(compile_plan,dict(plan,parts=plan["parts"]*2),None,{})
    reject(compile_plan,dict(plan,blocks=[dict(plan["parts"][0]["parts"][0],block="air")]),None,{})
    check(not size_check([[-7,15,2],[12,28,11]],plan["site_target"])["passed"],"Old scale accepted")
    with tempfile.TemporaryDirectory() as folder:
        source=Path(folder)/"site.json"
        def write(value):
            source.write_text(json.dumps(value),encoding="utf8")
        write(plan)
        build(source,None,check_size=True)
        check(len(list(Path(folder).iterdir()))==1,"Size check created output")
        for block in ["air","oak_planks"]:
            cut={"from":[0,63,2],"to":[3,63,16],"block":block}
            write(dict(plan,blocks=[cut]))
            reject(build,source,folder)
        write(dict(plan,site_target=[20,10]))
        reject(build,source,folder)
        write(plan)
        world=build(source,folder)
        report=json.loads((Path(folder)/"Site.report.json").read_text(encoding="utf8"))
        check(read(world)[0]==blocks and report["site_size"]["actual"]==[30,15]
              and report["group_sizes"]["wing"]["actual"]==[11,15],"Site round trip")

    stairs={"type":"staircase","axis":"x","from":[0,1,0],"to":[1,2,0],"block":"stone","cut":True}
    above=dict(type="group",label="beam",parts=[{"pos":[0,2,0],"block":"stone"}])
    reject(compile_plan,dict(parts=[above,stairs],group_targets={"beam":[1,1]}),None,{})

def test_reconstruction():
    from copy import deepcopy
    from pose import fit, project
    from review import review, compare as compare_views, prepare
    from support import inspect
    from camera import tracer
    from math import dist
    camera = dict(size=[1600,900], yaw=30, down=18, hfov=74, eye=[-2,6,-10])
    def uv(*p):
        return [round(x,3) for x in project(camera, p)]
    lines = dict(x=[[uv(-1,0,z),uv(12,0,z)] for z in (2,9,16)],
                 z=[[uv(x,0,2),uv(x,0,16)] for x in (0,6,10)])
    lines["x"].append([[20,20],[500,600]])
    controls = [dict(id=str(i),xyz=p,uv=uv(*p)) for i,p in
                enumerate(([0,0,3],[11,0,3],[5,4,8],[6,3,10]))]
    data = dict(size=camera["size"], lines=lines,controls=controls[:3],checks=controls[3:],
                queries={"base":dict(uv=uv(3,0,5),plane=["y",0])})
    result = fit(data)
    check(result["fit"]["status"]=="passed" and result["fit"]["vanishing"]["x"]["inliers"]==3
          and dist(result["eye"],camera["eye"])<.005 and
          dist(result["queries"]["base"]["xyz"],[3,0,5])<.005,"Camera recovery")
    invalid=deepcopy(data)
    invalid["checks"][0]["uv"][1]+=30
    check(fit(invalid)["fit"]["status"]=="failed","Wrong camera accepted")
    check(fit(dict(data,checks=[]))["fit"]["status"]=="unchecked","Unverified camera")
    for bad in [dict(data,checks=controls[:1]),dict(data,lines=dict(lines,x=[[[2,3],[52,3]],[[2,4],[52,4]]])),
                dict(data,lines=dict(lines,x=[lines["x"][0]]*3))]:
        try:
            fit(bad)
        except ValueError:
            continue
        raise ValueError("Degenerate pose evidence")
    block=dict(view="f",at="tiles",block="cyan_wool",cues=["joint","texture"],
               confidence="high",note="woven")
    h={"axis":"x","surface":"tiles","from":[0,30],"to":[160,30],"unit":"grid",
       "note":"four seams","count":4,"reference":"left"}
    v={**h,"axis":"y","from":[0,0],"to":[0,240],"count":6,"reference":"vertical"}
    other={**h,"from":[200,40],"to":[360,40],"reference":"right","check":True}
    face=dict(view="f",id="v1",face="front",axes=["+x","-y"],origin=[0,6,0],
              corners=[[0,0],[400,0],[400,240],[0,240]],pixel_error=.5,points={"base":[0,240]})
    def scale(extra):
        config=dict(surfaces=dict(tiles=dict(observations=[block])),
                    planes=[dict(face,runs=[h,v,extra])])
        report=survey(config)
        check(report["surfaces"]["tiles"]["visual_checks"],"Missing material cues")
        return config,report,report["scales"]["front"]["x"]
    check(scale(other)[2]["verification"]=="passed","Independent intervals")
    for dup in [dict(other,reference="left"),dict(other,**{"from":[0,30],"to":[160,30]}),
                dict(other,**{"from":[0,40],"to":[400,40],"count":10})]:
        check(scale(dup)[2]["verification"]=="unchecked","Circular measurement accepted")
    config,report,row=scale(dict(other,count=5))
    check(row["span"]==10 and row["verification"]=="failed","Check leaked into fit")
    try:
        for_fusion(config,report)
    except ValueError:
        pass
    else:
        raise ValueError("Scale conflict propagated to fusion")

    fixture={"name":"Facade","spawn":[-1,1,5],"checkpoints":[[4,1,6]],"parts":[
        {"from":[-3,0,4],"to":[6,0,12],"block":"stone"},
        {"type":"group","label":"tower","parts":[{"from":[2,1,10],"to":[3,3,10],"block":"iron_block"}]}]}
    view=dict(size=[200,120],eye=[0,2,0],yaw=0,down=0,hfov=90,far=20,calibrated=True)
    probes=[dict(uv=[105,55],expect=["iron_block"],depth=[9.9,10.1]),
            dict(uv=[135,55],expect=["air"]),
            dict(uv=[115,45],expect=["iron_block"],check=True),
            dict(uv=[125,45],expect=["air"],check=True)]
    search=dict(label="tower",offsets=[[-1,0,0],[-2,0,0],[1,0,0]])
    request=dict(views=[dict(camera=view,id="a",probes=probes)],search=search)
    with tempfile.TemporaryDirectory() as tmp:
        dest=Path(tmp)/"review"
        r=review(fixture,request,Path(tmp),dest,200)
        check(r["status"]=="accepted" and r["proposed"]==[-2,0,0] and
              r["after"]["a"]["misses"]==r["checks_after"]["a"]["misses"]==0 and
              (dest/"view-01.png").read_bytes()!=(dest/"candidate/view-01.png").read_bytes(),
              "Misaligned facade correction")
        from archive import read
        candidate=dest/"candidate.json"
        archive=build(candidate,dest)
        blocks,_=read(archive)
        check((0,2,10) in blocks and (2,2,10) not in blocks and "offset" not in fixture["parts"][1],
              "Correction export or source mutation")
        render_camera(blocks,dict(view,size=[40,24],far=16,samples=2),dest/"aa.png")
    variant=dict(label="tower",variants=[dict(id="closer",parts=[
        {"from":[0,1,10],"to":[1,3,10],"block":"iron_block"}])])
    adjusted,model=compare_views(fixture,prepare(request,Path(".")),variant)
    check(adjusted["status"]=="accepted" and (0,3,10) in compile_plan(model),"Local rebuild")
    guard=dict(variant,protect=[{"from":[0,1,10],"to":[0,3,10]}])
    rejected,unchanged=compare_views(fixture,prepare(request,Path(".")),guard)
    check(rejected["status"]=="no_improvement" and unchanged==fixture,"Overwrote protected air")
    def attempt(data):
        return compare_views(fixture,prepare(data,Path(".")),data["search"])[0]["status"]
    disagree=deepcopy(request)
    for item in disagree["views"][0]["probes"][2:]:
        item["expect"]=["air"] if item["expect"]==["iron_block"] else ["iron_block"]
    check(attempt(disagree)=="not_confirmed","Independent checks ignored")
    # A second camera sees the tower in its initial location. A better
    # aggregate result must not be allowed to hide a loss in this view.
    second=dict(camera=dict(view,eye=[1,2,0]),id="b",probes=[
        dict(uv=[115,55],expect=["iron_block"]),dict(uv=[115,45],expect=["iron_block"],check=True)])
    both=deepcopy(request)
    both["views"].append(second)
    # At x=2.5 the old and one-step positions overlap. This excludes the
    # two-step move but still permits the one-step improvement.
    compromise, _=compare_views(fixture,prepare(both,Path(".")),search)
    check(compromise["status"]=="accepted" and compromise["proposed"]==[-1,0,0]
          and compromise["after"]["b"]["misses"]==compromise["checks_after"]["b"]["misses"]==0,
          "A valid multi-view improvement was lost")
    # At x=3.5, both leftward movements sacrifice the second view.
    for item in second["probes"]:
        item["uv"][0]=125
    conflict, kept=compare_views(fixture,prepare(both,Path(".")),search)
    check(conflict["status"]=="no_improvement" and kept==fixture,"A conflicting view was ignored")
    # The corrected wall would cover a previously reachable landing.
    blocked=deepcopy(fixture)
    blocked["checkpoints"].append([0,1,10])
    trial=dict(search,offsets=[[-2,0,0]])
    refusal, kept=compare_views(blocked,prepare(request,Path(".")),trial)
    check(refusal["status"]=="no_improvement" and kept==blocked and
          "Unreachable" in refusal["trials"][0].get("rejected",""),"Blocked landing accepted")
    floating=deepcopy(request)
    floating["search"]["offsets"]=[[-2,1,0]]
    refusal, kept=compare_views(fixture,prepare(floating,Path(".")),floating["search"])
    check(refusal["status"]=="no_improvement" and kept==fixture and
          refusal["trials"][0].get("rejected")=="support_regression","Floating tower accepted")
    uncalibrated=deepcopy(request)
    uncalibrated["views"][0]["camera"]["calibrated"]=False
    check(attempt(uncalibrated)=="camera_needs_check","Unverified alignment")
    detached={"parts":[{"pos":[0,0,0],"block":"stone"},{"pos":[0,1,0],"block":"ladder@north"},
                       {"pos":[3,2,0],"block":"lantern@hanging"}]}
    h=inspect(compile_plan(detached))
    check(h["components"]==2 and h["detached_blocks"]==1 and h["missing_supports"]==2,
          "Detached block inspection")
    check(tracer(compile_plan({"parts":[{"pos":[0,2,10],"block":"smooth_stone_slab@bottom"}]}),
                 view)(105,53) is None,"Slab gap occlusion")

def test_vegetation():
    from itertools import combinations
    from vegetation import HEIGHT, tree_shape
    from materials import FLOWERS
    from camera import tracer
    from support import inspect

    def rejected(plan):
        try:
            compile_plan(plan)
        except ValueError:
            return
        raise ValueError("Invalid vegetation accepted")

    for species in HEIGHT:
        wood = "oak" if species=="fancy_oak" else species
        shapes = set()
        for seed in range(12):
            t=tree_shape((0,1,0),species,seed)
            check(t[0,1,0][0]==wood+"_log" and min(y for x,y,z in t)==1,"Root level")
            check(inspect(t)["components"]==1,"Disconnected tree")
            check({m for m,_ in t.values()}=={wood+"_log",wood+"_leaves"},"Mixed tree")
            check(all(dict(v)=={"persistent_bit":True,"update_bit":False}
                      for m,v in t.values() if m.endswith("_leaves")),"Decay risk")
            trunks=[pos for pos,(m,_) in t.items() if m.endswith("_log")]
            check(inspect({pos:t[pos] for pos in trunks})["components"]==1,"Broken branch")
            check(sum(y==1 for x,y,z in trunks)==(4 if species=="dark_oak" else 1),"Base width")
            if species=="fancy_oak":
                check({dict(t[pos][1])["pillar_axis"] for pos in trunks}==set("xyz"),"Branch axes")
            if species=="spruce":
                top=max(y for x,y,z in t)
                check(sum(y==top for x,y,z in t)==1,"Spruce tip")
            shapes.add(frozenset(t))
        check(len(shapes)>1,"Identical trees")

    pad={"from":[-8,0,-8],"to":[36,0,18],"block":"grass_block"}
    tree=dict(type="tree",pos=[0,1,0],species="oak",height=5)
    clear={"type":"plant_clearance","from":[11,1,-8],"to":[13,12,18]}
    grove={"type":"grove","from":[28,0,7],"to":[-2,0,-6],"seed":21,
           "spacing":4,"species":{"birch":1,"oak":3},"density":1}
    bed={"type":"greenbelt","from":[-2,0,10],"to":[30,0,13],"seed":5,
         "flowers":["poppy","dandelion"],"front":"south"}
    slope={"from":[-2,1,12],"to":[5,1,13],"block":"grass_block"}
    wall={"from":[19,1,-5],"to":[19,10,12],"block":"glass"}
    plan={"spawn":[12,1,-7],"checkpoints":[[12,1,17],[23,1,10]],
          "parts":[dict(bed,to=[30,1,13]),grove,tree,clear,pad,slope,wall]}
    report=[]
    blocks=compile_plan(plan,report)
    check(blocks==compile_plan(plan) and blocks==compile_plan(calibrate(plan,{})),"Unstable layout")
    check(all((x,y,z) not in blocks for x in range(11,14) for y in range(1,13)
              for z in range(-8,19)),"Obstructed path")
    check(all(blocks[q]==v for q,v in compile_plan({"parts":[pad,slope,wall]}).items()),
          "Overwritten terrain or facade")
    check((23,1,10) not in blocks and walk(blocks,plan)==(12,1,-7),"Blocked checkpoint")
    check(any((x,2,12) in blocks for x in range(6)),"Missed raised bed")
    roots=[(x,z) for (x,y,z),(m,_) in blocks.items() if y==1 and m.endswith("_log")]
    check(len(roots)==1+report[1]["trees"]>3 and all(
          (x-a)**2+(z-b)**2>=16 for (x,z),(a,b) in combinations(roots,2)),"Grove spacing")
    check(report[2]["flowers"] and all(blocks[x,y-1,z][0]=="grass_block"
          for (x,y,z),(m,_) in blocks.items() if m in FLOWERS),"Flower support")
    check(inspect(blocks)["components"]==1 and inspect(blocks)["missing_supports"]==0,
          "Floating landscape")
    trimmed=compile_plan({"parts":[pad,dict(bed,style="trimmed",height=2)]})
    check(sum(m=="oak_leaves" for m,_ in trimmed.values())==33*4*2,"Trimmed hedge")
    natural=compile_plan({"parts":[pad,dict(bed,style="natural",front="north")]})
    check(0<sum(y==1 for x,y,z in natural)<33*4,"Missing glades")
    for part in [dict(tree,species="unknown"),dict(tree,height=99),dict(tree,leaves="birch_leaves"),
                 dict(tree,pos=[0,2,0]),dict(tree,pos=[11,1,1]),dict(grove,spacing=1),
                 dict(bed,flowers=["stone"]),dict(bed,block="grass_block")]:
        rejected({"parts":[pad,clear,part]})
    rejected({"parts":[pad,tree,{"pos":[0,4,0],"block":"glass"}]})
    rejected({"parts":[{"pos":[0,0,0],"block":"grass_block"},dict(tree,species="dark_oak",height=7)]})
    aliases={"surfaces":{"b":{"selected":"birch_log@y"},"l":{"selected":"birch_leaves"}}}
    bound=bind({"parts":[pad,dict(type="group",offset=[3,0,2],parts=[
        dict(type="tree",pos=[1,1,0],trunk="$b",leaves="$l")]),dict(bed,accent="$l")]},aliases)
    check(compile_plan(bound)[4,1,2][0]=="birch_log","Lost survey or group offsets")
    f={(0,1,2):("poppy",())}
    cam=dict(eye=[.5,1.65,0],yaw=0,down=0,hfov=75,size=[100,100])
    ray=tracer(f,cam)
    check(ray(50,50) and not ray(60,50),"Flower geometry")
    with tempfile.TemporaryDirectory() as tmp:
        src=Path(tmp)/"garden.json"
        src.write_text(json.dumps(dict(plan,name="Garden")),encoding="utf8")
        check(read(build(src,tmp))[0]==blocks,"Lost plant states on readback")
        saved=json.loads((Path(tmp)/"Garden.report.json").read_text(encoding="utf8"))
        check(saved["vegetation"][1]["trees"]==len(roots)-1 and not saved["unlisted_blocks"],
              "Planting report")

def test_tree_forms():
    from support import inspect
    from copy import deepcopy

    def rejected(fn, *args):
        try:
            fn(*args)
        except ValueError:
            return
        raise ValueError("Invalid tree evidence or geometry accepted")

    obs = dict(view="a", at="canopy", note="Pruned fans along a bent leader",
               confidence="high", form="decorative")
    natural = dict(obs, view="b", form="vanilla", note="Straight trunk with a compact crown")
    weak = dict(obs, confidence="medium")
    bark = dict(view="a", at="trunk", note="Vertical grain", cues=["texture", "orientation"],
                confidence="high", block="spruce_log@y")
    tips = dict(bark, block="spruce_leaves", at="outer crown", note="Needle texture")
    data = dict(groups={"zoom":"a"}, surfaces=dict(bark=dict(observations=[bark]),
                tips=dict(observations=[tips])), trees={
        "feature":dict(observations=[obs]), "row":dict(observations=[natural]),
        "blur":dict(observations=[weak,dict(weak,view="zoom")]),
        "clash":dict(observations=[obs,natural]),
        "distant":dict(observations=[dict(weak,form="uncertain")],
                       assume=dict(form="vanilla",reason="Matches adjacent row"))})
    report = survey(data)
    check(set(report["tree_review"])=={"blur","clash","distant"} and
          report["trees"]["clash"]["selected"] is None, "View disagreement")
    check(report["trees"]["blur"]["selected"] is None, "Crop counted twice")
    data["trees"]["blur"]["observations"].append(dict(weak,view="b"))
    check(survey(data)["trees"]["blur"]["selected"]=="decorative","Independent tree views")
    ordinary = dict(type="tree",pos=[12,1,0],species="birch")
    for ident in ("feature", "clash", "blur", "absent", None):
        rejected(bind, dict(parts=[dict(ordinary, tree_id=ident)]), report)
    rejected(bind, dict(parts=[dict(type="grove",tree_id="feature")]), report)

    design = dict(type="custom_tree",tree_id="feature",pos=[0,1,0],seed=9,
                  trunk="$bark",leaves="oak_leaves",base_radius=1,
                  branches=[[[0,0,0],[0,3,0],[1,6,2],[3,8,2]],[[0,3,0],[-4,6,0]]],
                  crowns=[dict(at=[3,8,2],radii=[3,2,2],drop=4),
                          dict(at=[-4,6,0],radii=[2,1,2],leaves="$tips")])
    pad = {"from":[-10,0,-8],"to":[26,0,12],"block":"grass_block"}
    plan = bind(dict(parts=[pad,design,dict(ordinary,tree_id="row"),
                            dict(ordinary,pos=[20,1,0],tree_id="distant")],
                     spawn=[0,1,10],checkpoints=[[24,1,10]]),report)
    check(len(plan["inference_notes"])==1, "Missing provisional choice")
    blocks = compile_plan(plan)
    check(blocks==compile_plan(plan) and not inspect(blocks)["detached_blocks"],"Tree support")
    wood = {q:b for q,b in blocks.items() if b[0]=="spruce_log"}
    check(inspect(wood)["components"]==1 and (3,9,2) in wood and (-4,7,0) in wood,
          "Detached branch or missing anchor")
    check({dict(v)["pillar_axis"] for m,v in wood.values()}==set("xyz"),"Branch log axes")
    shifted = dict(parts=[pad,dict(type="group",offset=[2,0,1],parts=[design])],palette=plan["palette"])
    check({(x+2,y,z+1):v for (x,y,z),v in blocks.items() if y and x<9}==
          {q:v for q,v in compile_plan(shifted).items() if q[1]}, "Moved tree changed silhouette")
    check(any(m=="spruce_leaves" for m,v in blocks.values()) and
          all(dict(v)["persistent_bit"] for m,v in blocks.values() if m.endswith("_leaves")),
          "Crown material binding or decay")
    short = deepcopy(plan)
    short["parts"][1]["crowns"][0]["drop"]=0
    check(len(compile_plan(short)) < len(blocks), "Pendant foliage")
    for bad in [dict(branches=[[[3,3,3],[0,4,0]]]),dict(crowns=[dict(at=[8,4,0],radii=[3,2,1])]),
                dict(base_radius=4),dict(trunk="stone"),dict(pos=[0,318,0])]:
        rejected(compile_plan,dict(parts=[pad,dict(design,**bad)],palette=plan["palette"]))
    for obstacle in [{"pos":[0,3,0],"block":"stone"},{"pos":[1,0,0],"block":"water@source"},
                     {"type":"plant_clearance","from":[3,8,2],"to":[3,10,2]}]:
        rejected(compile_plan,dict(plan,parts=plan["parts"]+[obstacle]))
    with tempfile.TemporaryDirectory() as folder:
        source=Path(folder)/"plan.json"
        source.write_text(json.dumps(dict(plan,name="Arbor")),encoding="utf8")
        check(read(build(source,folder))[0]==blocks,"Custom tree readback")

def main():
    from test_quality import run
    run()
    test_site_scale()
    test_tree_forms()
    test_vegetation()
    test_reconstruction()
    test_survey()
    test_levels()
    test_geometry()
    test_fusion()
    measured=measure({"corners":[[0,0],[100,0],[75,100],[25,100]],"span":[20,30],
                      "points":{"center":[50,200/3]},"check":{"center":[10,15]}})
    check(measured["center"]["holdout_error"]==0,"Perspective correction")
    p={"name":"Test","spawn":[0,1,0],"checkpoints":[[12,1,8]],"parts":[
        {"from":[-17,0,-18],"to":[20,0,20],"mix":{"snow":2,"blue_ice":3},"seed":53},
        {"type":"repeat","step":[2,0,0],"count":3,"part":{"pos":[2,1,3],"block":"normal_stone_stairs@west:top"}},
        {"pos":[5,1,4],"block":"smooth_stone_slab@bottom"},
        {"pos":[-1,-64,-1],"block":"bone_block@x"},{"pos":[-1,319,-1],"block":"smooth_quartz"}]}
    b=compile_plan(p)
    check(b==compile_plan(p),"Instability in blend")
    check(set(v[0] for v in b.values())>={"snow","blue_ice"},"Missing blend material")
    check(dict(b[4,1,3][1])=={"weirdo_direction":1,"upside_down_bit":True},"Wrong facing")
    check(dict(b[5,1,4][1])=={"minecraft:vertical_half":"bottom"},"Wrong half")
    check(walk(b,p)==(0,1,0),"Spawn")
    adj=calibrate(p,{"x":[[-17,-17],[0,0],[6,9],[20,23]]})
    check(compile_plan(adj)[9,1,3]==b[6,1,3] and adj["checkpoints"]==[[15,1,8]],"Anchor")
    payloads=[bytes([x%256])*x for x in (32754,32761,65536,17,16384)]
    check(list(logical(BytesIO(b"".join(records(payloads)))))==payloads,"Journal fragmentation")
    with tempfile.TemporaryDirectory() as d:
        d=Path(d)
        source=d/"plan.json"
        source.write_text(json.dumps(dict(p,views=["SENTINEL_A"],inference_notes=["SENTINEL_B"],
                                          calibration=[{"x":"SENTINEL_C"}])),encoding="utf8")
        archive=build(source,d)
        check("SENTINEL" not in (d/"Test.report.json").read_text(encoding="utf8"),"Metadata leak")
        decoded,sel=read(archive)
        check(sel==[[-17,-64,-18],[20,319,20]] and decoded==b,"Round trip")
        metrics=compare(archive,archive,{},d)["metrics"]
        check(metrics["occupancy_iou"]==1 and metrics["mean_height_error"]==0 and
              metrics["matching_names"]==len(b),"Self comparison")
        render_camera(decoded,{"eye":[1,6,-6],"yaw":10,"down":30,"hfov":65,
                               "size":[80,60],"far":45},d/"cam.png")
        check((d/"cam.png").stat().st_size>150,"Camera")
        demo=build(Path(__file__).resolve().parents[1]/"references"/"library.json",d)
        example,_=read(demo)
        check(example[6,65,-1][0]=="oak_stairs" and len(example)==2087,"Library stairs")
        report=json.loads((d/"Library.report.json").read_text(encoding="utf8"))
        q=report["quality"]
        check(q["status"]=="checked" and q["archive"]["decoded"] and len(q["checks"])==5
              and not q["structure"]["detached_blocks"],"Incomplete quality report")
        check((d/"Library.view-01.png").stat().st_size>1000,"Missing camera preview")
    print("All checks passed.")

if __name__=="__main__":
    main()
