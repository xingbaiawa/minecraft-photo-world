"""Piecewise landmark calibration of axis-aligned design coordinates."""
import argparse
import json
from pathlib import Path
from bisect import bisect_right
from copy import deepcopy

def axis(knots):
    if not knots:
        return lambda x:x
    if len(knots)<2 or any(type(i) is not int for pair in knots for i in pair):
        raise ValueError("Need at least two integer pairs per calibrated axis")
    xs,ys=zip(*knots)
    if any(b<=a for t in (xs,ys) for a,b in zip(t,t[1:])):
        raise ValueError("Anchor pairs must increase strictly. Do not mirror directional blocks.")
    def project(x):
        i=max(0,min(len(xs)-2,bisect_right(xs,x)-1))
        return ys[i]+round((x-xs[i])*(ys[i+1]-ys[i])/(xs[i+1]-xs[i]))
    return project

def calibrate(plan,anchors):
    out=deepcopy(plan)
    maps=[axis(anchors.get(k)) for k in "xyz"]
    def point(p):
        return [fn(a) for fn,a in zip(maps,p)]
    def continuous(i,x):
        a=int(x//1)
        return maps[i](a)+(x-a)*(maps[i](a+1)-maps[i](a))
    def expand(part,offset=(0,0,0)):
        kind=part.get("type","box")
        if kind in ("repeat","group"):
            delta=part.get("offset",[0,0,0])
            if len(delta)!=3 or any(type(t) is not int for t in delta):
                raise ValueError("Invalid group offset")
            offset=[a+b for a,b in zip(offset,delta)]
            for i in range(part.get("count",1)):
                shift=[a+i*b for a,b in zip(offset,part.get("step",[0,0,0]))]
                for child in part.get("parts") or [part["part"]]:
                    yield from expand(child,shift)
            return
        if kind not in ("box","line","hip_roof","gable_roof","block","facade","ridge_roof","staircase",
                        "tree","custom_tree","grove","greenbelt","plant_clearance"):
            raise ValueError(f"Regenerate {kind} from measured dimensions before calibration")
        mapped=dict(part)
        for k in ("from","to","pos"):
            if k in part:
                mapped[k]=point([a+b for a,b in zip(part[k],offset)])
        if kind=="staircase":
            a,b=mapped["from"],mapped["to"]
            along=0 if part.get("axis","x")=="x" else 2
            if b[1]<=a[1] or b[1]-a[1]!=abs(a[along]-b[along]):
                raise ValueError("Redesign stairs to match calibrated rise and run")
        yield mapped
    for k in ("parts","blocks"):
        out[k]=[]
        for part in plan.get(k,[]):
            label=part.get("label")
            if part.get("type")=="group" and (label or "evidence" in part):
                # expand() has already applied offsets and repeat steps.
                group={key:value for key,value in part.items() if key not in ("part","step","count","offset")}
                out[k].append(dict(group,parts=list(expand(part))))
            else:
                out[k].extend(expand(part))
    if "spawn" in plan:
        out["spawn"]=point(plan["spawn"])
    out["checkpoints"]=[point(p) for p in plan.get("checkpoints",[])]
    out["cuts"]=sorted(set(map(maps[1],plan.get("cuts",[]))))
    spec=out.get("quality",{})
    def region(row):
        for key in ("from","to"):
            row[key]=point(row[key])
    for row in spec.get("passages",[]):
        region(row)
    for row in spec.get("routes",[]):
        if "start" in row:
            row["start"]=point(row["start"])
        row["goals"]=list(map(point,row["goals"]))
        for box in row.get("avoid",[]):
            region(box)
    for key in ("lights","landmarks"):
        for row in spec.get(key,[]):
            row["pos"]=point(row["pos"])
    for cam in out.get("previews",[]):
        cam["eye"]=[continuous(i,v) for i,v in enumerate(cam["eye"])]
        cam.pop("fit",None)
        cam.pop("calibrated",None)
    out.setdefault("calibration",[]).append(anchors)
    return out

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("plan",type=Path)
    p.add_argument("anchors",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    result=calibrate(*(json.loads(f.read_text(encoding="utf-8-sig")) for f in (a.plan,a.anchors)))
    with a.output.open("x",encoding="utf8") as f:
        json.dump(result,f,ensure_ascii=False)
