"""Rectify coplanar image landmarks with a four-point homography."""
import argparse
import json
from pathlib import Path
import math

def solve(rows):
    for col in range(8):
        pivot=max(range(col,8),key=lambda j:abs(rows[j][col]))
        rows[col],rows[pivot]=rows[pivot],rows[col]
        d=rows[col][col]
        if abs(d)<1e-10:
            raise ValueError("Degenerate plane. Choose four distinct non-collinear corners.")
        rows[col]=[v/d for v in rows[col]]
        for j in range(8):
            if j!=col:
                f=rows[j][col]
                rows[j]=[x-f*y for x,y in zip(rows[j],rows[col])]
    return [row[-1] for row in rows]

def plane(corners,span):
    if len(corners)!=4 or len(span)!=2 or min(span)<=0:
        raise ValueError("Need four corners and two positive spans")
    w,h=span
    turns=[]
    for i,(x,y) in enumerate(corners):
        a,b=corners[i-1]
        c,d=corners[(i+1)%4]
        turns.append((x-a)*(d-y)-(c-x)*(y-b))
    if min(turns)<=0<=max(turns):
        raise ValueError("Order convex corners around the perimeter")
    x0,y0=corners[0]
    rows=[]
    for (x,y),(u,v) in zip(corners,[(0,0),(w,0),(w,h),(0,h)]):
        x-=x0
        y-=y0
        rows.extend([[x,y,1,0,0,0,-u*x,-u*y,u],[0,0,0,x,y,1,-v*x,-v*y,v]])
    a,b,c,d,e,f,g,h0=solve(rows)
    def project(p):
        x,y=p[0]-x0,p[1]-y0
        den=g*x+h0*y+1
        if den<=1e-8:
            raise ValueError("Point on or beyond plane horizon")
        return ((a*x+b*y+c)/den,(d*x+e*y+f)/den)
    return project

def measure(config):
    project=plane(config["corners"],config["span"])
    w,h=config["span"]
    radius=config.get("pixel_error",2)
    if radius<0:
        raise ValueError("pixel_error must be non-negative")
    result={}
    for name,p in config["points"].items():
        u,v=project(p)
        estimates=[project((p[0]+x,p[1]+y)) for x in (-radius,radius) for y in (-radius,radius)]
        record=dict(uv=[round(u,3),round(v,3)],grid=[round(u),round(v)],
                    outside=not (-1e-6<=u<=w+1e-6 and -1e-6<=v<=h+1e-6),
                    sensitivity=round(max(math.dist((u,v),q) for q in estimates),3))
        if name in config.get("check",{}):
            record["holdout_error"]=round(math.dist((u,v),config["check"][name]),3)
        result[name]=record
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("input",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    measured=measure(json.loads(args.input.read_text(encoding="utf-8-sig")))
    with args.output.open("x",encoding="utf8") as f:
        json.dump(measured,f,ensure_ascii=False,indent=2)
