"""Compare two journal-only mcworld selections in reference coordinates."""
import argparse
import json
from collections import Counter
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import read,check
from preview import png

def bounds(blocks):
    return [[fn(p[i] for p in blocks) for i in range(3)] for fn in (min,max)]

def partial(m):
    return m.endswith(("_slab","_stairs","_wall","_trapdoor","_pane","_carpet")) and not m.endswith("_double_slab")

def overview(blocks,selection):
    c=Counter(v[0] for v in blocks.values())
    variants=Counter(blocks.values())
    samples={}
    for (name,props),count in variants.most_common():
        if props and name not in samples:
            samples[name]=dict(props)
    return dict(selection=selection,occupied=bounds(blocks),count=len(blocks),types=len(c),
                states=len(variants),common_states=samples,detail_count=sum(n for m,n in c.items() if partial(m)),
                materials=dict(c.most_common()),layers=dict(sorted(Counter(p[1] for p in blocks).items())))

def tops(blocks):
    out={}
    for (x,y,z),v in blocks.items():
        if (x,z) not in out or out[x,z][0]<y:
            out[x,z]=y,v[0]
    return out

def difference(a,b):
    common=sum(p in b for p in a)
    same=sum(b.get(p,(None,))[0]==m[0] for p,m in a.items())
    ha,hb=tops(a),tops(b)
    errors=sorted(abs(y-hb[p][0]) for p,(y,_) in ha.items() if p in hb)
    union=len(a)+len(b)-common
    changes=Counter((m[0],b[p][0]) for p,m in a.items() if p in b and m[0]!=b[p][0])
    return dict(reference_count=len(a),model_count=len(b),missing=len(a)-common,extra=len(b)-common,
                shared_positions=common,matching_names=same,
                name_match_on_union=round(same/union,5) if union else None,
                most_changed=[dict(reference=i,model=j,count=n) for (i,j),n in changes.most_common(8)],
                height_within_one_on_union=round(sum(e<=1 for e in errors)/(len(ha)+len(hb)-len(errors)),5) if union else None,
                occupancy_iou=round(common/union,5) if union else None,
                name_match_on_shared=round(same/common,5) if common else None,
                shared_columns=len(errors),
                mean_height_error=round(sum(errors)/len(errors),3) if errors else None,
                median_height_error=errors[len(errors)//2] if errors else None)

def grade_report(ref,model,grade):
    """Use the same predefined floor profile for both worlds. No score-based alignment."""
    base=grade["default"]
    zones=grade.get("patches",[])
    check(type(base) is int,"Expected a floor block Y")
    for zone in zones:
        check(len(zone)==5 and all(type(v) is int for v in zone)
              and zone[0]<=zone[2] and zone[1]<=zone[3],"Bad floor patch")
    def split(src):
        groups=[{}, {}, {}]
        for p,m in src.items():
            x,y,z=p
            floor=base
            for left,front,right,back,top in zones:
                if left<=x<=right and front<=z<=back:
                    floor=top
            groups[1+(y>floor)-(y<floor)][p]=m
        return groups
    return {label:difference(a,b) for label,a,b in zip(("below","floor","above"),split(ref),split(model))}

def atlas(out,a,b,lo,hi):
    w,h=hi[0]-lo[0]+1,hi[2]-lo[2]+1
    check(w*h<=8000000,"Please narrow ROI for maps")
    size=max(1,min(6,1400//max(w*3,h)))
    left,right=tops(a),tops(b)
    def shade(item):
        if not item:
            return bytes.fromhex("101c2d")
        t=(item[0]-lo[1]+1)/(hi[1]-lo[1]+1)
        return bytes((int(35+216*t),int(95+155*t),int(130+122*t)))
    def diff(x,y):
        if x and y:
            t=y[0]-x[0]
            if abs(t)<=1:
                return bytes.fromhex("37786c")
            return bytes.fromhex("fc9c58" if t>0 else "73b8ff")
        return bytes.fromhex("fa5d76" if y else "3b80de" if x else "101c2d")
    buf=bytearray()
    for z in range(lo[2],hi[2]+1):
        row=[bytearray(),bytearray(),bytearray()]
        for x in range(lo[0],hi[0]+1):
            u,v=left.get((x,z)),right.get((x,z))
            for r,color in zip(row,(shade(u),shade(v),diff(u,v))):
                r.extend(color*size)
        buf.extend((bytes(1)+b"".join(row))*size)
    png(out/"height.png",w*3*size,h*size,buf)

def compare(ref,model,config,out):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    ref,sel=read(ref)
    model,msel=read(model)
    result={"reference":overview(ref,sel),"model":overview(model,msel),"alignment":config}
    (a,c,d),(e,f,g)=config.get("roi",bounds(ref))
    check(a<=e and c<=f and d<=g,"Bad ROI")
    u,v,w=config.get("offset",[0,0,0])
    sx,sz=config.get("sign",[1,1])
    check(sx in (1,-1) and sz in (1,-1),"Bad sign")
    skip=set(config.get("exclude",[]))
    def crop(src,move):
        cropped={}
        for (x,y,z),b in src.items():
            if move:
                if config.get("swap_xz",False):
                    x,z=z,x
                x,y,z=sx*x+u,y+v,sz*z+w
            if a<=x<=e and c<=y<=f and d<=z<=g and b[0] not in skip:
                cropped[x,y,z]=b
        return cropped
    ref=crop(ref,False)
    model=crop(model,True)
    check(ref and model,"Empty region after alignment")
    result["roi_reference"]=overview(ref,None)
    result["roi_model"]=overview(model,None)
    result["metrics"]=difference(ref,model)
    if "grade" in config:
        result["by_grade"]=grade_report(ref,model,config["grade"])
    print({k:v for k,v in result["metrics"].items() if k!="most_changed"})
    for label,region in config.get("regions",{}).items():
        (a,c,d),(e,f,g)=region
        ra,rb=crop(ref,False),crop(model,False)
        if ra or rb:
            entry=difference(ra,rb)
            if "grade" in config:
                entry["by_grade"]=grade_report(ra,rb,config["grade"])
            result.setdefault("regions",{})[label]=entry
    lo,hi=config.get("roi",result["reference"]["occupied"])
    atlas(out,ref,model,lo,hi)
    (out/"comparison.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("reference")
    p.add_argument("model")
    p.add_argument("config")
    p.add_argument("output")
    args=p.parse_args()
    compare(args.reference,args.model,json.loads(Path(args.config).read_text(encoding="utf-8-sig")),args.output)
