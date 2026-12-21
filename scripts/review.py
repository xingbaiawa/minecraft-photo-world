"""Check model-authored image probes and compare bounded local revisions of one named group."""
import argparse
import json
import sys
from copy import deepcopy
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import compile_plan, walk
from camera import tracer, render_camera
from fuse import numeric, require
from pose import pixel
from preview import png
from support import inspect
from quality import audit, inside, region
from site_scale import size_check


def prepare(data, folder):
    views, ids, used = [], set(), set()
    for view in data["views"]:
        name = view["id"]
        require(name and name not in ids, "Use unique view ids")
        ids.add(name)
        cam = view["camera"]
        if isinstance(cam, str):
            cam = json.loads((folder / cam).read_text(encoding="utf-8-sig"))
        require("alignment" not in cam, "Use a camera in model coordinates for review")
        require(view["probes"], "Missing probes")
        key = tuple(cam["eye"]+[cam["down"],cam["yaw"],cam["hfov"]])
        for item in view["probes"]:
            u, v = pixel(item["uv"], cam["size"])
            w, h = cam["size"]
            pos = key+(round(u/w, 6), round(v/w, 6), round(w/h, 6))
            require(pos not in used, "Repeated test pixel")
            used.add(pos)
            require(0<=u<w and 0<=v<h, "Probe outside picture")
            allowed = item["expect"]
            require(isinstance(allowed, list) and allowed and all(isinstance(s,str) and s for s in allowed),
                    "expect must list block names, * for any block, or air for no hit")
            require(type(item.get("check",False)) is bool, "Invalid check flag")
            if "depth" in item:
                a, b = item["depth"]
                require(numeric([a,b],2) and 0 <= a <= b, "Invalid depth range")
        views.append((name, cam, view["probes"]))
    require(views, "Need at least one view")
    return views


def score(blocks, views, holdout):
    scores = {}
    for name, cam, probes in views:
        trace = tracer(blocks, cam)
        rows = []
        for item in probes:
            if item.get("check", False) != holdout:
                continue
            hit = trace(*item["uv"])
            material, depth, pos = hit[:3] if hit else ("air",None,None)
            allowed = item["expect"]
            good = material in allowed or ("*" in allowed and hit is not None)
            if "depth" in item:
                a,b = item["depth"]
                good = good and depth is not None and a <= depth <= b
            rows.append(dict(uv=item["uv"],expect=allowed,actual=material,hit=pos,passed=good,
                             depth=round(depth,3) if hit else None, check=holdout))
        scores[name] = dict(tests=rows, misses=sum(not r["passed"] for r in rows))
    return scores


def loss(scores):
    return sum(v["misses"] for v in scores.values())


def improved(before, after):
    return loss(after)<loss(before) and all(after[k]["misses"]<=v["misses"] for k,v in before.items())


def proposals(search):
    offsets=search.get("offsets",[])
    variants=search.get("variants",[])
    require(1<=len(offsets)+len(variants)<=32,"Try 1 to 32 local proposals")
    seen=set()
    for shift in offsets:
        require(numeric(shift,3) and all(type(n) is int for n in shift), "Integer shifts only")
        if any(shift) and tuple(shift) not in seen:
            seen.add(tuple(shift))
            yield shift,None
    for row in variants:
        key=row.get("id")
        parts=row.get("parts")
        require(isinstance(key,str) and key and key not in seen and isinstance(parts,list) and parts
                and all(isinstance(p,dict) for p in parts),"Use unique variant ids with parts")
        seen.add(key)
        yield key,parts


def protected(blocks,boxes):
    if not boxes:
        return {}
    return {p:m for p,m in blocks.items() if any(inside(p,b) for b in boxes)}


def compare(plan, views, search=None):
    base = compile_plan(plan)
    start = walk(base, plan)
    baseline = score(base, views, False)
    checks = score(base, views, True)
    health = inspect(base)
    report = dict(before=baseline, checks=checks, structure=health, status="diagnostic", trials=[])
    if not search:
        return report, plan
    if any(cam.get("fit", {}).get("status") != "passed" and
           ("fit" in cam or cam.get("calibrated") is not True) for _,cam,_ in views):
        report["status"]="camera_needs_check"
        return report, plan
    if not all(v["tests"] for v in (*baseline.values(), *checks.values())):
        report["status"]="missing_probes"
        return report, plan
    groups = [i for i,g in enumerate(plan["parts"]) if g.get("type")=="group"
              and g.get("label") and g["label"]==search["label"]]
    require(len(groups)==1, "Choose a unique top-level group label")
    index = groups[0]
    origin = plan["parts"][index].get("offset",[0,0,0])
    boxes=[region(r) for r in search.get("protect",[])]
    frozen=protected(base,boxes)
    prev=audit(base,plan,start,health)
    report["quality_before"]=prev
    winner, lowest, tied = None, loss(baseline), False
    del base
    for shift,parts in proposals(search):
        candidate = deepcopy(plan)
        group=candidate["parts"][index]
        if parts is None:
            group["offset"]=[x+d for x,d in zip(origin,shift)]
            trial=dict(shift=shift)
        else:
            group.pop("part",None)
            group["parts"]=deepcopy(parts)
            trial=dict(variant=shift)
        report["trials"].append(trial)
        try:
            groups={}
            blocks=compile_plan(candidate,group_report=groups)
            require(all(row["passed"] for row in groups.values()),"Group dimensions changed")
            if "site_target" in candidate:
                bounds=[tuple(fn(p[i] for p in blocks) for i in range(3)) for fn in (min,max)]
                require(size_check(bounds,candidate["site_target"])["passed"],"Site dimensions changed")
            require(protected(blocks,boxes)==frozen,"Protected voxels changed")
            result = score(blocks, views, False)
            trial["misses"] = loss(result)
            if not improved(baseline, result) or loss(result)>lowest:
                continue
            if walk(blocks,candidate)!=start:
                trial["rejected"]="spawn_changed"
                continue
            support = inspect(blocks)
            if any(support[k]>health[k] for k in ("components","missing_supports","detached_blocks")):
                trial["rejected"]="support_regression"
                continue
            current=audit(blocks,candidate,start,support)
            require(not (set(current["no_jump"]["missed"])-set(prev["no_jump"]["missed"]))
                    and not (set(current["failed"])-set(prev["failed"]))
                    and (current["strict_spawn"] or not prev["strict_spawn"]),"Quality regression")
            if loss(result)==lowest:
                tied=True
            else:
                lowest, tied = loss(result), False
                winner = candidate, shift, result, support, current
        except (ValueError,KeyError,TypeError) as exc:
            trial["rejected"] = str(exc)
        finally:
            blocks = None
    if not winner or tied:
        report["status"] = "ambiguous" if tied else "no_improvement"
        return report, plan
    candidate, shift, result, support, current = winner
    # Evaluate exactly one train-selected solution on the untouched check set.
    after = score(compile_plan(candidate), views, True)
    report.update(proposed=shift, after=result, checks_after=after, structure_after=support,quality_after=current)
    if not improved(checks, after):
        report["status"]="not_confirmed"
        return report, plan
    report["status"]="accepted"
    return report, candidate


def overlay(blocks, views, dest, plan, scores, checks, width):
    for i,(name, cam, _) in enumerate(views):
        w,h=cam["size"]
        height=max(1,round(width*h/w))
        config=dict(cam,size=[width,height],samples=1,textured=False)
        pixels=render_camera(blocks,config,None,plan.get("colors"))
        for item in scores[name]["tests"]+checks[name]["tests"]:
            u,v=item["uv"]
            x,y=int(u*width/w),int(v*height/h)
            color=bytes.fromhex("24d599" if item["passed"] else "ff4253")
            for a in range(-5,6):
                for b in range(-5,6):
                    d=max(abs(a),abs(b)) if item["check"] else abs(a)+abs(b)
                    if d in (4,5) and 0<=x+a<width and 0<=y+b<height:
                        k=(y+b)*(width*3+1)+1+3*(x+a)
                        pixels[k:k+3]=color
        png(dest/("view-%02d.png"%(i+1)),width,height,pixels)


def review(plan, data, folder, output, width):
    views=prepare(data,folder)
    report, chosen=compare(plan,views,data.get("search"))
    output.mkdir(parents=True,exist_ok=False)
    def save(filename, obj):
        (output/filename).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf8")
    save("report.json",report)
    if width:
        overlay(compile_plan(plan),views,output,plan,report["before"],report["checks"],width)
    if report["status"]=="accepted":
        save("candidate.json",chosen)
        if width:
            (output/"candidate").mkdir()
            overlay(compile_plan(chosen),views,output/"candidate",chosen,report["after"],report["checks_after"],width)
    return report


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan",type=Path)
    parser.add_argument("probes",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--width",type=int,default=640)
    args=parser.parse_args()
    require(0<=args.width<=2400,"Set width to 0 to skip image generation or up to 2400")
    data=json.loads(args.probes.read_text(encoding="utf-8-sig"))
    plan=json.loads(args.plan.read_text(encoding="utf-8-sig"))
    print(review(plan,data,args.probes.parent,args.output,args.width)["status"])
