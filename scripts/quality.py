"""Offline route, clearance, landmark, and lighting checks on the final voxels."""
import argparse
from collections import Counter, deque
from itertools import product
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fuse import require
from materials import FLOWERS
from support import inspect
from preview import COLORS
from site_scale import size_check

DIR = ((1, 0), (-1, 0), (0, 1), (0, -1))
NO_FLOOR = set(FLOWERS) | {"water", "flowing_water", "lava", "flowing_lava",
                           "lantern", "soul_lantern", "ladder", "iron_bars"}
LAMPS = {"sea_lantern":15, "glowstone":15, "lantern":15, "shroomlight":15,
         "torch":14, "soul_lantern":10, "soul_torch":10}


def point(p):
    require(isinstance(p, (list, tuple)) and len(p)==3 and all(type(n) is int for n in p),
            "Expected integer coordinates")
    return tuple(p)


def region(spec):
    a,b=map(point,(spec["from"],spec["to"]))
    require(all(x<=y for x,y in zip(a,b)), "Order region corners smallest first")
    return a,b


def inside(pos, box):
    return all(a<=x<=b for a,x,b in zip(box[0],pos,box[1]))


def solid(blocks, pos):
    return pos in blocks and blocks[pos][0] not in FLOWERS


def footing(blocks, pos):
    name=blocks.get(pos, ("air",))[0]
    return name not in NO_FLOOR and name not in ("air","torch","soul_torch","structure_void") and not (
        name.endswith(("_fence","_wall","_pane","_door","_trapdoor","_carpet","_fence_gate"))
        or name.startswith("light_block"))


def clear(blocks, pos, strict=True):
    x,y,z=pos
    return (y<=318 and not solid(blocks,pos) and not solid(blocks,(x,y+1,z))
            and (footing if strict else solid)(blocks,(x,y-1,z)))


def traverse(blocks, start, goals, strict, avoid=()):
    """Return unvisited goals. Elevation changes use the upper cell's stair."""
    pending=set(goals)
    if not clear(blocks,start,strict) or any(inside(start,r) for r in avoid):
        return pending
    queue=deque([start])
    seen={start}
    while pending and queue:
        x,y,z=queue.popleft()
        pending.discard((x,y,z))
        for direction,(dx,dz) in enumerate(DIR):
            a,c=x+dx,z+dz
            for dy in (0,1,-1):
                pos=(a,y+dy,c)
                if pos in seen or not clear(blocks,pos,strict) or any(inside(pos,r) for r in avoid):
                    continue
                if dy:
                    if solid(blocks,(x,y+2,z) if dy>0 else (a,y+1,c)):
                        continue
                    if strict:
                        upper=(a,y,c) if dy>0 else (x,y-1,z)
                        name,states=blocks[upper]
                        if not name.endswith("_stairs"):
                            continue
                        state=dict(states)
                        if state.get("upside_down_bit") or state.get("weirdo_direction")!=(direction if dy>0 else direction^1):
                            continue
                seen.add(pos)
                queue.append(pos)
    return pending


def spawn_at(blocks,plan):
    if "spawn" in plan:
        start=point(plan["spawn"])
    else:
        start=next(((x,y+1,z) for x,y,z in blocks if clear(blocks,(x,y+1,z))),None)
        if start is None:
            start=next(((x,y+1,z) for x,y,z in blocks if clear(blocks,(x,y+1,z),False)),None)
    require(start and clear(blocks,start,False),f"Unsafe spawn {start}")
    return start


def light_at(blocks,start):
    """Approximate artificial light at a sample using face-connected free cells."""
    todo=deque([(start,0)])
    seen={start}
    best=0
    while todo:
        (x,y,z),d=todo.popleft()
        if 15-d<=best:
            break
        name=blocks.get((x,y,z),("air",))[0]
        best=max(best,LAMPS.get(name,0)-d)
        if name not in FLOWERS and name!="air" and "glass" not in name and name!="iron_bars":
            continue
        for pos in ((x+1,y,z),(x-1,y,z),(x,y+1,z),(x,y-1,z),(x,y,z+1),(x,y,z-1)):
            if pos not in seen:
                seen.add(pos)
                todo.append((pos,d+1))
    return best


def check_spaces(blocks, spec, start):
    results=[]
    for row in spec.get("passages",[]):
        lo,hi=region(row)
        size=[y-x+1 for x,y in zip(lo,hi)]
        require(size[0]*size[1]*size[2]<=1000000 and size[1]>=2, "Check 2+ blocks of headroom")
        faults=[]
        count=0
        for x,z in product(range(lo[0],hi[0]+1),range(lo[2],hi[2]+1)):
            for y in range(lo[1]-1,hi[1]+1):
                p=(x,y,z)
                if (not footing(blocks,p) if y<lo[1] else solid(blocks,p)):
                    count+=1
                    if len(faults)<8:
                        faults.append(dict(pos=p,block=blocks.get(p,("air",))[0]))
        results.append(dict(kind="passage",id=row["id"],passed=not count,issues=count,examples=faults))
    for row in spec.get("routes",[]):
        source=point(row.get("start",start))
        goals=list(map(point,row["goals"]))
        require(goals,"Route requires destinations")
        missed=traverse(blocks,source,goals,True,[region(r) for r in row.get("avoid",[])])
        results.append(dict(kind="route",id=row["id"],passed=not missed,missed=sorted(missed)))
    for row in spec.get("lights",[]):
        limit=row.get("minimum",1)
        require(type(limit) is int and 1<=limit<=15, "Light threshold must be 1..15")
        pos=point(row["pos"])
        value=light_at(blocks,pos)
        results.append(dict(kind="light",id=row["id"],pos=pos,level=value,minimum=limit,passed=value>=limit))
    for row in spec.get("landmarks",[]):
        p=point(row["pos"])
        name,props=blocks.get(p,("air",()))
        require(isinstance(row["expect"],list) and row["expect"] and
                all(isinstance(n,str) for n in row["expect"]),"Expected block name list")
        ok=name in row["expect"] and all(k in dict(props) and type(dict(props)[k]) is type(v)
                and dict(props)[k]==v for k,v in row.get("states",{}).items())
        results.append(dict(kind="landmark",id=row["id"],pos=p,actual=name,states=dict(props),
                            expect=row["expect"],expected_states=row.get("states",{}),passed=ok))
    ids=[r["id"] for r in results]
    require(all(isinstance(k,str) and k for k in ids) and len(set(ids))==len(ids),"Use unique quality check ids")
    return results


def audit(blocks,plan,start=None,structure=None):
    start=start or spawn_at(blocks,plan)
    spec=plan.get("quality",{})
    keys={"passages","routes","lights","landmarks","strict"}
    require(isinstance(spec,dict) and set(spec)<=keys and type(spec.get("strict",False)) is bool,
            "Unknown or invalid quality settings")
    goals=set(map(point,plan.get("checkpoints",[])))
    missed=traverse(blocks,start,goals,True)
    checks=check_spaces(blocks,spec,start)
    health=inspect(blocks) if structure is None else structure
    issues=[r["id"] for r in checks if not r["passed"]]
    good=clear(blocks,start)
    evidence=plan.get("evidence_summary",{})
    survey=plan.get("survey_summary",{})
    names=Counter(m for m,states in blocks.values())
    foliage=sum(n for key,n in names.items() if key.endswith("_leaves"))
    unknown=sorted(names.keys()-COLORS.keys())
    warnings=[]
    for flag,value in (("unsafe_spawn",not good),("no_jump",missed),("failed_checks",issues),
                       ("attachments",health["missing_supports"]),("detached",health["detached_blocks"]),
                       ("material_review",survey.get("review")),("tree_review",survey.get("tree_review")),
                       ("component_conflict",evidence.get("conflict")),("unlisted",unknown)):
        if value:
            warnings.append(flag)
    untested=[key for key in sorted(keys-{"strict"}) if not spec.get(key)]
    if not goals:
        untested.append("checkpoints")
    return dict(status="review" if warnings else "partial" if untested else "checked",
                warnings=warnings,untested=untested,spawn=start,strict_spawn=good,structure=health,
                no_jump=dict(tested=len(goals),reached=len(goals)-len(missed),missed=sorted(missed)),
                checks=checks,failed=issues,evidence=evidence,survey=survey,
                blocks=len(blocks),block_types=len(names),leaf_blocks=foliage,unlisted_blocks=unknown,
                assumptions=len(plan.get("inference_notes",[])))


def enforce(plan,report):
    if plan.get("quality",{}).get("strict"):
        require(report["strict_spawn"] and not report["no_jump"]["missed"] and not report["failed"]
                and not report["structure"]["missing_supports"],
                f"Quality check failed. No-jump misses {report['no_jump']['missed'][:10]}, "
                f"failed checks {report['failed']}. Run quality.py for details.")


if __name__=="__main__":
    from build import compile_plan
    from archive import read
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("plan",type=Path)
    cli.add_argument("report",type=Path)
    cli.add_argument("--world",type=Path)
    args=cli.parse_args()
    plan=json.loads(args.plan.read_text("utf-8-sig"))
    groups={}
    blocks=compile_plan(plan,group_report=groups)
    planned_start=spawn_at(blocks,plan)
    if args.world:
        decoded,_=read(args.world)
        require(decoded==blocks,"World selection differs from plan")
        blocks=decoded
        del decoded
    result=audit(blocks,plan,planned_start)
    result["world_matches_plan"]=True if args.world else None
    bounds=[tuple(fn(p[i] for p in blocks) for i in range(3)) for fn in (min,max)]
    result["bounds"]=bounds
    dimensions=[*groups.values()]
    if groups:
        result["group_sizes"]=groups
    if "site_target" in plan:
        result["site_size"]=size_check(bounds,plan["site_target"])
        dimensions.append(result["site_size"])
    if any(not item["passed"] for item in dimensions):
        result["warnings"].append("dimensions")
        result["status"]="review"
    with args.report.open("x",encoding="utf8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    print(result["status"],result["no_jump"],result["failed"])
    require("dimensions" not in result["warnings"],"Check site and group dimensions")
    enforce(plan,result)
