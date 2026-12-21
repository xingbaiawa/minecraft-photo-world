"""Original procedural texels and connected thin-block geometry for camera previews."""
from functools import lru_cache
from math import floor
from materials import FLOWERS


def noise(a,b,c):
    n=(a*45989+b*1597334677+c*3812015801)&0xffffffff
    n=((n^(n>>16))*2246822519)&0xffffffff
    return ((n^(n>>13))&255)/255


@lru_cache(1024)
def parts(fence,arms):
    r=.125 if fence else .0625
    a,b=.5-r,.5+r
    result=[(a,0,a,b,1,b)]
    for i,connect in enumerate(arms):
        if not connect:
            continue
        for bottom,top in (((.375,.5625),(.75,.9375)) if fence else ((0,1),)):
            low,high=(.5,1) if i%2==0 else (0,.5)
            result.append((low,bottom,a,high,top,b) if i<2 else (a,bottom,low,b,top,high))
    return result


def thin_hit(blocks,pos,name,eye,ray,t,until):
    x,y,z=pos
    fence=name.endswith("_fence")
    def joins(other):
        if other=="air" or other in FLOWERS or other in ("water","lava","ladder","lantern"):
            return False
        if other.endswith(("_pane","_fence","_bars")):
            return other==name or other.endswith("_pane") and name.endswith("_pane")
        return not other.endswith(("_leaves","_slab","_carpet"))
    arms=tuple(joins(blocks.get((x+i,y,z+k),("air",))[0]) for i,k in ((1,0),(-1,0),(0,1),(0,-1)))
    best=None
    for box in parts(fence,arms):
        near,far,axis=-1e30,until,0
        for i in range(3):
            a=pos[i]+box[i]-eye[i]
            b=pos[i]+box[i+3]-eye[i]
            if not ray[i]:
                if not a<=0<=b:
                    far=-1e30
                    break
                continue
            lo,hi=sorted((a/ray[i], b/ray[i]))
            if lo>near:
                near,axis=lo,i
            far=min(far,hi)
        if max(near,t)<far and (best is None or near<best[0]):
            best=max(near,t),(.69,1 if ray[1]<0 else .58,.84)[axis]
    return best


def surface(m,props,pos,hit,light,colors):
    """Sample a 16-pixel face grid. Alpha zero continues through a foliage gap."""
    x,y,z=pos
    face=0 if light==.69 else 2 if light==.84 else 1
    a,b=(2,1) if face==0 else (0,1) if face==2 else (0,2)
    u,v=(max(0,min(15,floor((hit[i]-pos[i])*16))) for i in (a,b))
    seed=x*71+y*251+z*359
    grain=noise(u,v,seed)
    alpha=1.
    level=light*(.97+.06*grain)
    rgb=colors.get(m,(137,136,138))
    if m.endswith("_leaves"):
        cluster=noise(u//3,v//3,seed)
        if .68*grain+.32*cluster<.35:
            return rgb,0.
        level*=.71+.38*cluster+.31*grain
    elif m=="glass" or m.endswith(("_glass","_pane")):
        border=min(u,v,15-u,15-v)==0
        stripe=(u-v)%16 in (1,2,5)
        alpha=.72 if border else .39 if stripe else .16 if m in ("glass","glass_pane") else .31
        if border or stripe:
            rgb=tuple(int(n*.58+102) for n in rgb)
    elif m in ("water","flowing_water"):
        level*=.88+.22*noise(u//6,v,seed)
        alpha=.34
    elif m=="grass_block":
        if face!=1 and (light==.58 or v<12-int(3*noise(u,1,seed))):
            rgb=colors["dirt"]
        level*=.84+.29*grain
    elif m.endswith("_log"):
        axis="xyz".index(dict(props).get("pillar_axis","y"))
        if axis==face:
            ring=max(abs(u-7.5),abs(v-7.5))
            level*=1.36 if ring%3>1 else 1.04
        else:
            level*=.69+.46*noise(v if axis==a else u,0,seed)+.13*grain
    elif m.endswith("_planks") or m in ("stone_bricks","brick_block","cracked_stone_bricks"):
        pitch=4 if m.endswith("_planks") else 8
        if v%pitch==0 or (u+8*(v//pitch%2))%16==0:
            level*=.73
        else:
            level*=.9+.17*noise(u//6,v,seed)
    elif m=="bookshelf" and face!=1:
        if v%8 in (0,7):
            rgb=colors["oak_planks"]
        else:
            rgb=((135,61,41),(97,124,88),(197,147,65),(63,91,120))[int(noise(u//2,v//8,seed)*3.99)]
    elif m in ("sea_lantern","glowstone","lantern"):
        level=1.09
    return tuple(min(255,n*level) for n in rgb),alpha
