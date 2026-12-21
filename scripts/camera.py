"""Pinhole preview with voxel traversal. No third-party graphics packages."""
import argparse
import json
import math
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from preview import png,COLORS
from materials import FLOWERS
from archive import read,check
from texture import thin_hit, surface

def tracer(blocks, config):
    """Use exactly the same rays and partial-block intersections for probes and images."""
    w,h=config.get("size",[800,450])
    check(type(w) is int and type(h) is int and w>0 and h>0, "Invalid image size")
    eye=config["eye"]
    yaw=math.radians(config["yaw"])
    pitch=math.radians(config["down"])
    sy,cy,sp,cp=math.sin(yaw),math.cos(yaw),math.sin(pitch),math.cos(pitch)
    angle=config["hfov"]
    check(1<angle<178,"Invalid horizontal FOV")
    focal=.5*w/math.tan(math.radians(angle/2))
    X,Y,Z=eye
    far=config.get("far",450)
    check(0<far<=2048,"Invalid view distance")
    check(all(math.isfinite(a) for a in (X,Y,Z,sy,cy,sp,cp)), "Nonfinite camera")
    ox,oy,oz=map(math.floor,eye)
    def trace(px, py, layers=None):
        v=(py-h*.5)/focal
        dy=-sp-v*cp
        forward=cp-v*sp
        u=(px-w*.5)/focal
        dx,dz=forward*sy+u*cy,forward*cy-u*sy
        x,y,z=ox,oy,oz
        i=1 if dx>0 else -1
        j=1 if dy>0 else -1
        k=1 if dz>0 else -1
        a=abs(1/dx) if dx else 1e30
        b=abs(1/dy) if dy else 1e30
        c=abs(1/dz) if dz else 1e30
        tx=(x+1-X if i>0 else X-x)*a
        ty=(y+1-Y if j>0 else Y-y)*b
        tz=(z+1-Z if k>0 else Z-z)*c
        while True:
            if tx<ty and tx<tz:
                t=tx; tx+=a; x+=i; light=.69
            elif ty<tz:
                t=ty; ty+=b; y+=j; light=1 if j<0 else .58
            else:
                t=tz; tz+=c; z+=k; light=.84
            if t>far:
                return None
            block=blocks.get((x,y,z))
            if not block:
                continue
            m,props=block
            if m in ("barrier","structure_void") or m.startswith("light_block"):
                continue
            if m in FLOWERS:
                # Intersect two diagonal plant planes instead of a full solid cube.
                hits=[]
                for sign in (-1,1):
                    denom=dx+sign*dz
                    if not denom:
                        continue
                    hit=(x+.5-X+sign*(z+.5-Z))/denom
                    if t-1e-9<=hit<min(tx,ty,tz):
                        u=abs(X+dx*hit-x-.5)
                        v=Y+dy*hit-y
                        if (v<=.54 and u<.07 or .44<=v<=.81 and u<.22 or
                                .16<=v<=.43 and abs(v-u-.13)<.09):
                            hits.append(hit)
                if not hits:
                    continue
                t=min(hits)
            elif m=="iron_bars" or m.endswith(("_pane","_fence")):
                result=thin_hit(blocks,(x,y,z),m,eye,(dx,dy,dz),t,min(tx,ty,tz))
                if not result:
                    continue
                t,light=result
            elif m.endswith("_stairs"):
                props=dict(props)
                direction=props.get("weirdo_direction",0)
                O,V,base=(X,dx,x) if direction<2 else (Z,dz,z)
                high=direction in (0,2)
                upper=props.get("upside_down_bit",False)
                if (Y+dy*t-y>=.5)!=upper and (O+V*t-base>=.5)!=high:
                    end=min(tx,ty,tz)
                    vert=(y+.5-Y)/dy if dy else -1
                    hor=(base+.5-O)/V if V else -1
                    if t<=vert<end and not t<=hor<vert:
                        t=vert
                        light=1 if j<0 else .58
                    elif not t<=hor<end:
                        continue
                    else:
                        t=hor
                        light=.69 if direction<2 else .84
            elif m.endswith("_carpet"):
                if Y+dy*t-y>.0625:
                    hit=(y+.0625-Y)/dy if dy else -1
                    if not t<=hit<min(tx,ty,tz):
                        continue
                    t=hit
                    light=1
            elif m.endswith("_slab") and not m.endswith("_double_slab"):
                top=("minecraft:vertical_half","top") in props
                if (Y+dy*t-y>=.5)!=top:
                    hit=(y+.5-Y)/dy if dy else -1
                    if not t<=hit<min(tx,ty,tz):
                        continue
                    t=hit
                    light=1 if j<0 else .58
            if t > far:
                return None
            if layers is not None:
                if not layers(m,props,(x,y,z),(X+t*dx,Y+t*dy,Z+t*dz),light,t):
                    continue
            return m, t, (x,y,z), light
    return trace


def render_camera(blocks,config,target,colors=None):
    colors={**COLORS,**(colors or {}),**config.get("colors",{})}
    trace=tracer(blocks,config)
    w,h=config.get("size",[800,450])
    check(w*h<=9000000 and max(w,h)<=8192,"Scale the camera to at most 9 megapixels")
    ss=config.get("samples",1)
    check(type(ss) is int and ss in (1,2,3), "Use 1, 2 or 3 samples per axis")
    sky=bytes.fromhex("d1dee9")
    pixels=bytearray()
    cache={}
    pitch=math.radians(config["down"])
    eye_y=config["eye"][1]
    vertical_step=math.cos(pitch)*2*math.tan(math.radians(config["hfov"])/2)/w
    vertical_axis=math.sin(pitch)
    def shade(hit,py):
        if hit is None:
            return sky
        m,t,pos,light=hit
        if m in FLOWERS and eye_y-(vertical_axis+(py-h*.5)*vertical_step)*t-pos[1]<.44:
            m="grass_block"
        key=(m,light,int(t//8))
        if key not in cache:
            rgb=bytes.fromhex(colors.get(m,"89888a"))
            check(len(rgb)==3,"Need six digit RGB")
            haze=min(.33,int(t//8)*8*.0007)
            cache[key]=bytes(int(s*haze+r*light*(1-haze)) for r,s in zip(rgb,sky))
        return cache[key]
    detailed=config.get("textured",True)
    palette={m:bytes.fromhex(rgb) for m,rgb in colors.items()} if detailed else {}
    check(all(len(rgb)==3 for rgb in palette.values()),"Need six digit RGB")
    def pixel_at(px,py):
        if not detailed:
            return shade(trace(px,py),py)
        value=[0.,0.,0.]
        weight=1.
        def blend(m,props,pos,hit,light,t):
            nonlocal weight
            if m in FLOWERS and hit[1]-pos[1]<.44:
                m="grass_block"
            rgb,alpha=surface(m,props,pos,hit,light,palette)
            if not alpha:
                return False
            haze=min(.33,t*.0007)
            for i in range(3):
                value[i]+=alpha*weight*(sky[i]*haze+rgb[i]*(1-haze))
            weight*=1-alpha
            return weight<.012
        trace(px,py,blend)
        return bytes(round(value[i]+weight*sky[i]) for i in range(3))
    offsets=[((a+.5)/ss,(b+.5)/ss) for a in range(ss) for b in range(ss)]
    for row in range(h):
        pixels.append(0)
        for col in range(w):
            if ss==1:
                pixels.extend(pixel_at(col+.5,row+.5))
            else:
                samples=[pixel_at(col+x,row+y) for x,y in offsets]
                pixels.extend(round(sum(c)/len(samples)) for c in zip(*samples))
    if target is None:
        return pixels
    png(target,w,h,pixels)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("camera",type=Path)
    p.add_argument("png",type=Path)
    args=p.parse_args()
    cfg=json.loads(args.camera.read_text(encoding="utf-8-sig"))
    colors={}
    if args.source.suffix.lower()==".mcworld":
        blocks,_=read(args.source)
    else:
        from build import compile_plan
        plan=json.loads(args.source.read_text(encoding="utf-8-sig"))
        blocks=compile_plan(plan)
        colors=plan.get("colors",{})
    if "alignment" in cfg:
        align=cfg["alignment"]
        sx,sz=align.get("sign",[1,1])
        a,b,c=align.get("offset",[0,0,0])
        check(sx in (1,-1) and sz in (1,-1),"Bad sign")
        flip=align.get("swap_xz",False)
        def transformed(pos):
            x,y,z=pos
            if cfg.get("inverse",False):
                x,y,z=(x-a)*sx,y-b,(z-c)*sz
                return (z,y,x) if flip else (x,y,z)
            return ((z if flip else x)*sx+a,y+b,(x if flip else z)*sz+c)
        def oriented(item):
            name,states=item
            if flip and name.endswith("_log") and "pillar_axis" in dict(states):
                props=dict(states)
                props["pillar_axis"]={"x":"z","z":"x","y":"y"}[props["pillar_axis"]]
                return name,tuple(sorted(props.items()))
            if name.endswith("_stairs") and "weirdo_direction" in dict(states):
                props=dict(states)
                direction=props["weirdo_direction"]
                if direction in range(4):
                    delta=[(1,0,0),(-1,0,0),(0,0,1),(0,0,-1)]
                    v=tuple(i-j for i,j in zip(transformed(delta[direction]),transformed((0,0,0))))
                    props["weirdo_direction"]=delta.index(v)
                    return name,tuple(sorted(props.items()))
            return item
        blocks={transformed(p):oriented(m) for p,m in blocks.items()}
    render_camera(blocks,cfg,args.png,colors)
