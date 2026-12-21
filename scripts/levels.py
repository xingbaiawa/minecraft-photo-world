"""Estimate surface Y at known horizontal positions using calibrated upright cameras."""
import argparse
import json
import math
from pathlib import Path
from statistics import median

def require(ok,msg):
    if not ok:
        raise ValueError(msg)

def camera(cfg,x,z):
    w,h=cfg["size"]
    require(w>0 and h>0 and 1<cfg["hfov"]<178,"Bad image size or FOV")
    X,Y,Z=cfg["eye"]
    transform=cfg.get("alignment",{})
    sx,sz=transform.get("sign",[1,1])
    dx,dy,dz=transform.get("offset",[0,0,0])
    require(sx in (-1,1) and sz in (-1,1),"Bad reflection")
    swap=transform.get("swap_xz",False)
    # camera.py transforms integer block indices. Reflect continuous edges about 0.5.
    if cfg.get("inverse",False):
        x,z=(x-dx-.5)*sx+.5,(z-dz-.5)*sz+.5
        if swap:
            x,z=z,x
        Y+=dy
    else:
        if swap:
            x,z=z,x
        x,z=(x-.5)*sx+.5+dx,(z-.5)*sz+.5+dz
        Y-=dy
    yaw=math.radians(cfg["yaw"])
    pitch=math.radians(cfg["down"])
    along=(x-X)*math.sin(yaw)+(z-Z)*math.cos(yaw)
    cross=(x-X)*math.cos(yaw)-(z-Z)*math.sin(yaw)
    return w,h,Y,along,cross,math.sin(pitch),math.cos(pitch),w*.5/math.tan(math.radians(cfg["hfov"])/2)

def observation(cfg,xz,uv,error,plan_error):
    x,z=xz
    u,v=uv
    w,h,eye,b,a,s,c,f=camera(cfg,x,z)
    if not (0<=u<=w and 0<=v<=h):
        return dict(reason="outside")
    if b<=1e-6:
        return dict(reason="near_vertical_or_behind")
    u-=w/2
    v-=h/2
    # Orthogonally project the mark onto the image of the vertical through XZ.
    k=a*s/b
    dist=(u+k*v-a*f*c/b)/(1+k*k)
    residual=abs(dist)*math.hypot(1,k)
    v-=dist*k
    def height(t,depth):
        return eye-depth*(t*c+f*s)/(f*c-t*s)
    if f*c-v*s<=error*abs(s)+1e-6 or b<=plan_error:
        return dict(reason="unstable")
    y=height(v,b)
    sensitivity=max(abs(height(v+de,b+db)-y)
                    for de in (-error,error) for db in (-plan_error,plan_error))
    # Allow the perpendicular shift from bounded plan-position uncertainty.
    limit=error+plan_error*math.hypot(a,b)*(f*c-v*s)/(b*(b-plan_error)*math.hypot(1,k))
    return dict(surface=round(y,5),sensitivity=round(sensitivity,5),residual_px=round(residual,3),
                reason="off_axis" if residual>limit else None)

def estimate(data):
    cameras=data["cameras"]
    tol=data.get("tolerance",1.25)
    pe=data.get("pixel_error",2)
    he=data.get("plan_error",0)
    require(tol>0 and pe>0 and he>=0,"Invalid tolerance")
    results={}
    for name,point in data["points"].items():
        obs={}
        groups={}
        for view,uv in point["pixels"].items():
            cfg=cameras[view]
            err=cfg.get("pixel_error",pe)
            radius=point.get("plan_error",he)
            require(err>0 and radius>=0,"Invalid uncertainty")
            one=observation(cfg,point["xz"],uv,err,radius)
            obs[view]=one
            if one["reason"]:
                continue
            if one["sensitivity"]>tol:
                one["reason"]="uncertain"
                continue
            # Identical cameras and rescaled copies have the same normalized signature.
            key=cfg.get("group",json.dumps([cfg[x] for x in ("eye","yaw","down","hfov")]+
                    [cfg.get("alignment"),cfg.get("inverse",False)],sort_keys=True))
            old=groups.get(key)
            if old is None or obs[old]["sensitivity"]>one["sensitivity"]:
                if old is not None:
                    obs[old]["reason"]="duplicate"
                groups[key]=view
            else:
                one["reason"]="duplicate"
        rows=sorted((obs[v]["surface"],v) for v in groups.values())
        entry=results[name]=dict(status="unusable",observations=obs,independent=len(rows))
        if not rows:
            continue
        clusters={tuple(v for y,v in rows if base<=y<=base+tol) for base,_ in rows}
        best=max(map(len,clusters))
        winners=[q for q in clusters if len(q)==best]
        if len(winners)!=1 or 2*best<=len(rows):
            entry["status"]="conflict"
            continue
        chosen=winners[0]
        for _,view in rows:
            if view not in chosen:
                obs[view]["reason"]="outlier"
        y=median(obs[v]["surface"] for v in chosen)
        entry.update(status="consensus" if best>=2 else "single",sources=chosen,
                     surface=round(y,4),full_block_y=round(y)-1,
                     spread=round(max(obs[v]["surface"] for v in chosen)-min(obs[v]["surface"] for v in chosen),4))
        if "check_surface" in point:
            entry["holdout_error"]=round(abs(y-point["check_surface"]),4)
    return results

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("input",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    result=estimate(json.loads(args.input.read_text(encoding="utf-8-sig")))
    with args.output.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
