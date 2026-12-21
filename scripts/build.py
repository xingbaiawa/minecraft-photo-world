"""Compile a declarative building to an independent Bedrock archive."""
import argparse
import json
import re
import sys
import tempfile
from math import isqrt, sqrt
from collections import Counter
from pathlib import Path
from itertools import product

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bedrock import write
from inspect_world import verify
from preview import render, COLORS
from materials import mixer, preset
from quality import audit, enforce, spawn_at, traverse
from features import KINDS, expand_feature
from vegetation import plant
from site_scale import group_sizes, size_check

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def xyz(v):
    require(len(v)==3 and all(type(i) is int for i in v), f"Expected integer xyz: {v}")
    return tuple(v)

def plus(a,b):
    return tuple(i+j for i,j in zip(a,b))

def material(key, palette):
    v = palette.get(key,key) if isinstance(key,str) else key
    v = preset(v) if isinstance(v,str) else v
    name = v["name"].removeprefix("minecraft:")
    states = v.get("states",{})
    require(re.fullmatch("[a-z0-9_]+",name) and isinstance(states,dict)
            and all(type(x) in (bool,int,str) for x in states.values()), f"Bad material {key}")
    require(name in COLORS or (isinstance(key,str) and key in palette),
            f"Unknown {name}. Check Bedrock name and explicitly declare in palette.")
    return name,tuple(sorted(states.items()))

def compile_plan(plan, vegetation_report=None, group_report=None):
    blocks = {}
    planting = []
    palette = plan.get("palette",{})
    targets = plan.get("group_targets", {}) if group_report is not None else {}
    owners = {}
    tracked = set()
    def expand(p,offset=(0,0,0)):
        kind = p.get("type","box")
        def point(key):
            return plus(xyz(p[key]),offset)
        if kind in KINDS:
            for child in expand_feature(p):
                expand(child,offset)
            return
        if kind in ("repeat","group"):
            offset = plus(offset,xyz(p.get("offset",[0,0,0])))
            count = p.get("count",1)
            step = xyz(p.get("step",[0,0,0]))
            require(type(count) is int and 1<=count<=10000,"Invalid repeat count")
            children = p.get("parts") or [p["part"]]
            for i in range(count):
                for child in children:
                    expand(child,plus(offset,tuple(i*t for t in step)))
            return
        if kind in ("tree", "custom_tree", "grove", "greenbelt", "plant_clearance"):
            require("mix" not in p and ("block" not in p or kind=="greenbelt"),
                    "Use species for trees and block for hedges")
            if kind in ("tree", "custom_tree"):
                a=c=point("pos")
            else:
                a,c=point("from"),point("to")
            planting.append((p,tuple(map(min,a,c)),tuple(map(max,a,c))))
            return
        if "mix" in p and "block" in p:
            raise ValueError("Choose mix or block, not both")
        blend=mixer(p["mix"],p.get("seed",0),lambda k: material(k,palette)) if "mix" in p else None
        single=None if blend else material(p["block"],palette)
        def put(pos):
            b=blend(pos) if blend else single
            x,y,z = pos
            require(-64<=y<=319 and max(abs(x),abs(z))<30000000,f"Outside Overworld {pos}")
            if b[0]=="air":
                blocks.pop(pos,None)
            else:
                blocks[pos]=b
            if targets:
                if label in targets and b[0]!="air":
                    owners[pos]=label
                else:
                    owners.pop(pos,None)
            require(len(blocks)<=8000000,"Over 8 million blocks. Reduce scale.")
        if "pos" in p:
            put(point("pos"))
            return
        if kind in ("tower","cylinder","cone","dome"):
            x,y,z = point("center")
            r,h = p["radius"],p["height"]
            require(type(r) is int and type(h) is int and 0<=r<=1024 and 1<=h<=384,
                    "Invalid dimensions")
            def at(j):
                t = j/max(h-1,1)
                return round(r*(sqrt(1-t*t) if kind=="dome" else 1-t if kind=="cone" else 1))
            for j in range(h):
                radius=at(j)
                inner=at(min(j+1,h-1)) if p.get("hollow") else 0
                # Span to the next ring so a steep change of radius leaves no gap.
                for a in range(-radius,radius+1):
                    edge=isqrt(radius*radius-a*a)
                    start=min(isqrt(max(0,inner*inner-a*a)),
                              isqrt(max(0,radius*radius-(abs(a)+1)**2)))
                    for c in range(start,edge+1):
                        put((x+a,y+j,z+c))
                        if c:
                            put((x+a,y+j,z-c))
            return
        a,c = point("from"),point("to")
        lo = tuple(map(min,a,c))
        hi = tuple(map(max,a,c))
        sizes = [hi[i]-lo[i]+1 for i in range(3)]
        require(-64<=lo[1]<=hi[1]<=319 and max(sizes)<=100000,"Invalid extents")
        if kind=="line":
            n = max(sizes)-1
            for j in range(n+1):
                put(tuple(round(u+(v-u)*j/max(1,n)) for u,v in zip(a,c)))
            return
        require(sizes[0]*sizes[1]*sizes[2]<=64000000,"Split large regions into smaller parts")
        xs,ys,zs = [range(i,j+1) for i,j in zip(lo,hi)]
        if kind=="staircase":
            # First and last tread locations, including transverse width.
            axis=p.get("axis","x")
            require(axis in ("x","z") and a[1]<c[1],"Ascending staircase required")
            along=0 if axis=="x" else 2
            across=2-along
            require(sizes[along]==sizes[1],"One tread per level required")
            direction=1 if c[along]>a[along] else -1
            facing=along+int(direction<0)
            for j,y in enumerate(ys):
                for k in range(lo[across],hi[across]+1):
                    u=a[along]+direction*j
                    x,z=(u,k) if along==0 else (k,u)
                    if "under" in p and (x,y-1,z) not in blocks:
                        expand(dict(pos=[x,y-1,z],block=p["under"]))
                    put((x,y,z))
                    placed=blocks.get((x,y,z))
                    require(placed is not None,"A tread cannot be air")
                    if placed[0].endswith("_stairs"):
                        states=dict(placed[1])
                        states.update(weirdo_direction=facing,upside_down_bit=False)
                        blocks[x,y,z]=(placed[0],tuple(sorted(states.items())))
                    if p.get("cut",False):
                        for level in range(y+1,y+4):
                            blocks.pop((x,level,z),None)
                            if targets:
                                owners.pop((x,level,z),None)
        elif kind=="arch":
            axis=p.get("axis","x")
            require(axis in ("x","z"),"Invalid arch width axis")
            width=len(xs) if axis=="x" else len(zs)
            rise=p.get("rise",width//2)
            require(width>=3 and type(rise) is int and 1<=rise<len(ys),"Invalid arch span/rise")
            for x,z in product(xs,zs):
                i=x-xs.start if axis=="x" else z-zs.start
                u=2*i/(width-1)-1
                top=ys[-1]-rise+round(rise*sqrt(max(0,1-u*u)))
                for y in range(ys.start,top+1):
                    put((x,y,z))
        elif kind in ("gable_roof","hip_roof"):
            axis = p.get("ridge_axis","x")
            require(axis in ("x","z"),"Invalid roof axis")
            def dist(x,z):
                dx,dz = min(x-xs.start,xs[-1]-x),min(z-zs.start,zs[-1]-z)
                return min(dx,dz) if kind=="hip_roof" else dz if axis=="x" else dx
            span = dist(xs[len(xs)//2],zs[len(zs)//2])
            require(span>0,"Roof too narrow")
            def rise(d):
                return round(d*(len(ys)-1)/span)
            for x,z in product(xs,zs):
                d = dist(x,z)
                bottom = 0
                if d and not p.get("solid"):
                    bottom = min(rise(d), rise(d-1) + (0 if p.get("backed") else 1))
                for j in range(bottom,rise(d)+1):
                    put((x,ys[j],z))
        elif kind=="box":
            for pos in product(xs,ys,zs):
                if not p.get("hollow") or any(v in (lo[i],hi[i]) for i,v in enumerate(pos)):
                    put(pos)
        else:
            raise ValueError(f"Unknown geometry {kind}")
    for part in plan.get("parts",[])+plan.get("blocks",[]):
        label=part.get("label") if part.get("type")=="group" else None
        if targets and label in targets:
            require(label not in tracked,f"Duplicate site group {label}")
            tracked.add(label)
        expand(part)
    if targets:
        group_report.update(group_sizes(owners,targets))
        owners.clear()
    if planting:
        stops=list(plan.get("checkpoints",[]))
        if "spawn" in plan:
            stops.append(plan["spawn"])
        for route in plan.get("quality",{}).get("routes",[]):
            stops.extend(route["goals"])
            if "start" in route:
                stops.append(route["start"])
        for row in plan.get("quality",{}).get("passages",[]):
            planting.append(({"type":"plant_clearance"},xyz(row["from"]),xyz(row["to"])))
        protected={(x,y+j,z) for x,y,z in map(xyz,stops) for j in range(-1,3)}
        plant(blocks,planting,protected,lambda key:material(key,palette),vegetation_report)
    require(blocks,"No non-air blocks")
    return blocks

def walk(blocks,plan):
    start=spawn_at(blocks,plan)
    missed=traverse(blocks,start,map(xyz,plan.get("checkpoints",[])),False)
    require(not missed,f"Unreachable room checkpoints {missed}")
    return start

def build(source,folder,force=False,check_size=False):
    plan=json.loads(Path(source).read_text(encoding="utf-8-sig"))
    planting=[]
    groups={}
    blocks=compile_plan(plan,planting,groups)
    bounds=[tuple(fn(p[i] for p in blocks) for i in range(3)) for fn in (min,max)]
    size=None
    if "site_target" in plan:
        size=size_check(bounds,plan["site_target"])
    checks=[("site",size)] if size else []
    checks.extend(groups.items())
    errors=[f"{key} occupied XZ {r['actual']}, target {r['target']}" for key,r in checks if not r["passed"]]
    require(not errors,"Review layout, missing zones or stray blocks. "+" / ".join(errors))
    if check_size:
        print("Bounds:",bounds,"XYZ:",[b-a+1 for a,b in zip(*bounds)],"blocks:",len(blocks))
        for key,result in checks:
            print(key,result)
        return
    spawn=walk(blocks,plan)
    quality=audit(blocks,plan,spawn)
    enforce(plan,quality)
    name=re.sub(r'[\x00-\x1f<>:"/\\|?*@~]',"_",plan["name"]).strip(" .")[:54]
    require(name,"Missing name")
    title=name+"@"+"~".join("["+ ",".join(map(str,p))+"]" for p in bounds)
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    out=folder/(title+".mcworld")
    report=dict(name=title,bounds=bounds,spawn=spawn,blocks=len(blocks),quality=quality,
                materials=Counter(b[0] for b in blocks.values()),
                preview_count=len(plan.get("previews",[])),
                assumption_count=len(plan.get("inference_notes") or []),
                view_count=len(plan.get("views") or []),
                calibration_count=len(plan.get("calibration") or []),
                checkpoints=plan.get("checkpoints",[]),
                block_types=quality["block_types"],state_count=len(set(blocks.values())),
                unlisted_blocks=quality["unlisted_blocks"])
    if planting:
        report["vegetation"]=planting
    if size:
        report["site_size"]=size
    if groups:
        report["group_sizes"]=groups
    with tempfile.TemporaryDirectory(dir=folder) as d:
        temp=Path(d)/out.name
        write(temp,title,spawn,blocks)
        _,records=verify(temp,blocks)
        quality["archive"]=dict(verified_batches=records,decoded=len(blocks)<=1000000)
        render(Path(d),name,blocks,bounds,plan)
        if plan.get("previews"):
            from camera import render_camera
            for i,cam in enumerate(plan["previews"],1):
                require("alignment" not in cam,"Use model coordinates in previews")
                render_camera(blocks,cam,Path(d)/(name+f".view-{i:02d}.png"),plan.get("colors"))
        (Path(d)/(name+".report.json")).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        files=list(Path(d).iterdir())
        for f in files:
            require(force or not (folder/f.name).exists(),f"File exists: {f.name}. Use a fresh folder or --force.")
        for f in files:
            f.replace(folder/f.name)
    print(out, len(blocks), "blocks verified. Quality:",quality["status"],
          "No-jump misses:",len(quality["no_jump"]["missed"]))
    return out

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("folder",nargs="?")
    ap.add_argument("--check-size",action="store_true",help="Compile and check bounds without exporting")
    ap.add_argument("--force",action="store_true")
    args=ap.parse_args()
    if args.check_size == bool(args.folder):
        ap.error("Supply either an output folder or --check-size")
    build(args.plan,args.folder,args.force,args.check_size)
