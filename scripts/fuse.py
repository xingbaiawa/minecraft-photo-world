"""Rectify named points on known axis-aligned planes and merge independent views."""
import argparse
import json
import math
import sys
from copy import deepcopy
from collections import defaultdict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from measure import plane

def require(test,reason):
    if not test:
        raise ValueError(reason)

def numeric(v,n):
    return isinstance(v,(list,tuple)) and len(v)==n and all(
        type(q) in (float,int) and math.isfinite(q) for q in v)

def pixel(config):
    err=config.get("pixel_error",2)
    require(numeric([err],1) and err>=0,"Invalid pixel_error")
    return err

def observations(view):
    origin=view["origin"]
    axes=view["axes"]
    span=view["span"]
    corners=view["corners"]
    require(numeric(origin,3) and numeric(span,2) and min(span)>0,"Invalid origin or span")
    require(len(axes)==2 and all(a in ("+x","-x","+y","-y","+z","-z") for a in axes)
            and axes[0][1]!=axes[1][1],"Two distinct signed axes required")
    require(len(corners)==4 and all(numeric(q,2) for q in corners),"Invalid corners")
    transform=plane(corners,span)
    radius=pixel(view)
    # Sensitivity to moving one control corner by the picking tolerance.
    variants=[]
    stable=True
    for i in range(4):
        for dx,dy in [(radius,0),(-radius,0),(0,radius),(0,-radius)]:
            moved=list(corners)
            x,y=corners[i]
            moved[i]=[x+dx,y+dy]
            try:
                variants.append(plane(moved,span))
            except ValueError:
                stable=False
    for name,p in view["points"].items():
        require(numeric(p,2),"Invalid image point")
        uv=transform(p)
        xyz=list(origin)
        for a,t in zip(axes,uv):
            xyz["xyz".index(a[1])]+=t if a[0]=="+" else -t
        reason=None
        sensitivity=None
        if not stable:
            reason="unstable_corners"
        elif any(t< -1e-6 or t>extent+1e-6 for t,extent in zip(uv,span)):
            reason="outside"
        else:
            try:
                error=max(math.dist(uv,transform([p[0]+x,p[1]+y]))
                          for x in (-radius,radius) for y in (-radius,radius))
                error+=max(math.dist(uv,f(p)) for f in variants)
                sensitivity=round(error,4)
            except ValueError:
                reason="near_horizon"
        yield name,dict(view=view["id"],group=view.get("group",view["id"]),
                        xyz=[round(v,5) for v in xyz],sensitivity=sensitivity,reason=reason)

def merge(rows,tolerance):
    by_group=defaultdict(list)
    for row in rows:
        if row["reason"]:
            continue
        by_group[row["group"]].append(row)
    selected=[]
    for members in by_group.values():
        if any(math.dist(a["xyz"],b["xyz"])>tolerance for a in members for b in members):
            for r in members:
                r["reason"]="group_conflict"
            continue
        selected.append(min(members,key=lambda r:r["sensitivity"]))
    result={"observations":rows,"independent":len(selected),"status":"unusable",
            "support":0,"grid":None,"xyz":None}
    if not selected:
        return result
    candidates=[]
    for item in selected:
        close=[r for r in selected if math.dist(item["xyz"],r["xyz"])<=tolerance]
        if all(math.dist(a["xyz"],b["xyz"])<=tolerance for a in close for b in close):
            candidates.append(close)
    best=max(candidates,key=len,default=[])
    tied=any(len(c)==len(best) and c!=best for c in candidates)
    if tied or len(best)*2<=len(selected):
        result["status"]="conflict"
        return result
    for r in selected:
        if r not in best:
            r["reason"]="outlier"
    weights=[1/max(.25,r["sensitivity"])**2 for r in best]
    xyz=[sum(r["xyz"][k]*w for r,w in zip(best,weights))/sum(weights) for k in range(3)]
    result.update(support=len(best),sources=[r["view"] for r in best],
                  xyz=[round(v,4) for v in xyz],grid=[round(v) for v in xyz],
                  status="single" if len(best)==1 else "consensus",
                  spread=round(max(math.dist(r["xyz"],xyz) for r in best),4))
    return result

def fuse(data):
    tolerance=data.get("tolerance",1.25)
    require(numeric([tolerance],1) and tolerance>0,"Invalid tolerance")
    groups=defaultdict(list)
    projections={}
    ids=set()
    for view in data["planes"]:
        view=dict(view)
        ident=view["id"]
        require(isinstance(ident,str) and ident and ident not in ids,"Duplicate plane id")
        ids.add(ident)
        group=view.get("group",ident)
        require(isinstance(group,str) and group,"Invalid group")
        # A crop or uniform rescale of the same four corners adds no baseline.
        corners=view["corners"]
        require(len(corners)==4 and all(numeric(q,2) for q in corners),"Invalid corners")
        scale=math.dist(corners[0],corners[1])
        require(scale>0,"Coincident corners")
        shape=[round((v-corners[0][j])/scale,6) for p in corners for j,v in enumerate(p)]
        signature=json.dumps([view["origin"],view["axes"],view["span"],shape])
        view["group"]=projections.setdefault(signature,group)
        for key,row in observations(view):
            if row["sensitivity"] is not None and row["sensitivity"]>tolerance:
                row["reason"]="low_resolution"
            groups[key].append(row)
    require(groups,"No observations")
    return {k:merge(rows,tolerance) for k,rows in groups.items()}

def resolve(plan,results,accepted=()):
    out=deepcopy(plan)
    def visit(part):
        for key in ("pos","from","to","center","origin"):
            ref=part.get(key)
            if isinstance(ref,dict) and "anchor" in ref:
                name=ref["anchor"]
                rec=results[name]
                require(rec["status"]=="consensus" or
                        (rec["status"]=="single" and name in accepted),
                        f"Unresolved anchor {name}: {rec['status']}")
                d=ref.get("offset",[0,0,0])
                require(numeric(d,3) and all(type(x) is int for x in d),"Integer offset required")
                part[key]=[x+y for x,y in zip(rec["grid"],d)]
        for child in part.get("parts",[]):
            visit(child)
        if "part" in part:
            visit(part["part"])
    for part in out.get("parts",[])+out.get("blocks",[]):
        visit(part)
    return out

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("input",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--template",type=Path)
    parser.add_argument("--plan",type=Path)
    args=parser.parse_args()
    require(bool(args.template)==bool(args.plan),"Use --template with --plan")
    data=json.loads(args.input.read_text(encoding="utf-8-sig"))
    result=fuse(data)
    with args.output.open("x",encoding="utf8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    if args.template:
        template=json.loads(args.template.read_text(encoding="utf-8-sig"))
        ready=resolve(template,result,data.get("accept_single",[]))
        with args.plan.open("x",encoding="utf8") as f:
            json.dump(ready,f,ensure_ascii=False,indent=2)
