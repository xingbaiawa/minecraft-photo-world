"""Expand model-measured features in local coordinates before normal compilation."""
from math import floor, hypot
from fuse import require, numeric

KINDS={"facade","ridge_roof","terrain","road"}


def integer(n,lo,hi):
    require(type(n) is int and lo<=n<=hi,f"Expected integer {lo}..{hi}")
    return n


def coord(p,n=3):
    require(numeric(p,n) and all(type(v) is int for v in p),"Integer coordinates required")
    return p


def box(a,b,m):
    return {"from":list(a),"to":list(b),"block":m}


def facade(p):
    """End piers are included. Distribute rounding over the full measured span."""
    a,b=coord(p["from"]),coord(p["to"])
    normal=p["front"]
    require(normal in ("north","south","west","east"),"Expected facade front")
    along=0 if normal in ("north","south") else 2
    sign=1 if normal in ("south","east") else -1
    width=b[along]-a[along]
    height=b[1]-a[1]+1
    require(a[2-along]==b[2-along] and 3<=width<=4096 and 4<=height<=384,
            "Facade needs one increasing horizontal axis and vertical extent")
    count=integer(p["bays"],1,width//3)
    floors=integer(p["floors"],1,height//4)
    reveal=integer(p.get("recess",1),0,2)
    doors=p.get("doors",[])
    require(isinstance(doors,list) and all(type(i) is int and 0<=i<count for i in doors),
            "Invalid ground floor door bay")
    def pt(i,j,d):
        pos=list(a)
        pos[along]+=i
        pos[1]+=j
        pos[2-along]+=d*sign
        return pos
    def edge(i):
        return (2*i*width+count)//(2*count)
    for f in range(floors):
        base=f*height//floors
        top=(f+1)*height//floors-1
        sill=base+integer(p.get("sill",1),1,top-base-2)
        lintel=top-integer(p.get("head",1),1,top-sill)
        yield box(pt(0,base,0),pt(width,top,0),p["wall"])
        for k in range(count+1):
            x=edge(k)
            yield box(pt(x,base,0),pt(x,top,reveal),p["frame"])
            if k==count:
                continue
            left,right=x+1,edge(k+1)-1
            entry=f==0 and k in doors
            if entry:
                yield box(pt(left,base,0),pt(right,top-1,reveal),"air")
            else:
                yield box(pt(left,sill,0),pt(right,lintel,0),p["glass"])
                if reveal:
                    yield box(pt(left,sill-1,1),pt(right,sill-1,reveal),p.get("trim",p["frame"]))
                if p.get("mullion") and right-left>=2:
                    mid=(left+right)//2
                    yield box(pt(mid,sill,0),pt(mid,lintel,0),p["mullion"])
            if reveal:
                yield box(pt(left,top,1),pt(right,top,reveal+int(entry)),p.get("trim",p["frame"]))


def roof(p):
    a,b=coord(p["from"]),coord(p["to"])
    e=integer(p.get("overhang",1),0,6)
    axis=p.get("ridge_axis","x")
    require(axis in ("x","z") and a[0]<b[0] and a[2]<b[2] and a[1]<=b[1],"Invalid roof bounds")
    lo=[a[0]-e,a[1],a[2]-e]
    hi=[b[0]+e,b[1],b[2]+e]
    across=2 if axis=="x" else 0
    mid=(lo[across]+hi[across])//2
    require(0<mid-lo[across] and hi[across]-lo[across]<=4096,"Invalid gable width")
    yield dict(box(lo,hi,p["cover"]),type="gable_roof",ridge_axis=axis,backed=True)
    left,right=lo[:],hi[:]
    left[1]=right[1]=b[1]+1
    left[across]=mid
    right[across]=lo[across]+hi[across]-mid
    yield box(left,right,p["ridge"])
    if e>1:
        # Close both long walls under the raised edge of a wide overhang.
        h=a[1]+round((e-1)*(b[1]-a[1])/(mid-lo[across]))
        if h>a[1]:
            for i in (a[across],b[across]):
                start,end=list(a),list(b)
                start[across]=end[across]=i
                end[1]=h-1
                yield box(start,end,p["cover"])
    if "gable" in p:
        for i in range(a[across],b[across]+1):
            d=min(i-lo[across],hi[across]-i)
            h=a[1]+round(max(0,d-1)*(b[1]-a[1])/(mid-lo[across]))
            if h>a[1]:
                for end in (a[2-across],b[2-across]):
                    u=[i,a[1],end] if across==0 else [end,a[1],i]
                    yield box(u,[u[0],h-1,u[2]],p["gable"])


def terrain(p):
    """Bilinear height grid with deterministic, pin-preserving relief and slope bands."""
    x,y,z=coord(p["origin"])
    step=integer(p["step"],1,256)
    grid=p["heights"]
    require(isinstance(grid,list) and len(grid)>=2 and isinstance(grid[0],list)
            and len(grid[0])>=2 and all(isinstance(row,list) and len(row)==len(grid[0])
            and all(type(h) is int for h in row) for row in grid),"Invalid height rows")
    w,d=(len(grid[0])-1)*step,(len(grid)-1)*step
    require((w+1)*(d+1)<=250000,"Split terrain at common grid edges")
    seed=integer(p.get("seed",0),-2147483648,2147483647)
    amount=integer(p.get("relief",0),0,16)
    level=p.get("water_y")
    if level is not None:
        integer(level,y,319)
    def sample(i,j):
        a,b=min(i//step,len(grid[0])-2),min(j//step,len(grid)-2)
        u,v=i/step-a,j/step-b
        def blend(row):
            return row[a]*(1-u)+row[a+1]*u
        h=(1-v)*blend(grid[b])+v*blend(grid[b+1])
        # Smooth value noise vanishes on grid edges, keeping adjoining tiles aligned.
        if amount:
            scale=max(2,step//3)
            l,k=i//scale,j//scale
            r,s=(i%scale)/scale,(j%scale)/scale
            def value(m,n):
                t=(m*73856093 ^ n*19349663 ^ seed*83492791)&0xffffffff
                return (((t^(t>>15))*2246822519)&65535)/32767.5-1
            def noise(n):
                return value(l,n)*(1-r)+value(l+1,n)*r
            h+=16*u*(1-u)*v*(1-v)*amount*(noise(k)*(1-s)+noise(k+1)*s)
        return floor(h+.5)
    heights={(i,j):sample(i,j) for i in range(w+1) for j in range(d+1)}
    threshold=integer(p.get("cliff",2),1,64)
    for (i,j),h in heights.items():
        require(y<=h<=319,"Terrain exceeds vertical bounds")
        slope=max(abs(h-heights.get((i+u,j+v),h)) for u,v in ((1,0),(-1,0),(0,1),(0,-1)))
        shore=level is not None and h<=level+1
        cap=p["rock"] if slope>=threshold else p.get("bank","sandstone") if shore else p["surface"]
        def column(low,high,m):
            return box((x+i,low,z+j),(x+i,high,z+j),m)
        if h>y:
            yield column(y,h-1,p["rock"])
        yield column(h,h,cap)
        if level is not None and h<level:
            yield column(h+1,level,p.get("water","water@source"))


def road(p):
    """Rasterize the union of segment beds, preserving even carriageway widths."""
    points=[coord(q,2) for q in p["points"]]
    require(2<=len(points)<=512,"Use a polyline of 2..512 points")
    width=integer(p["width"],1,64)
    shoulder=integer(p.get("shoulder",1),0,10)
    y=integer(p["y"],-64,319)
    # Optional cut/fill applies to terrain already built, within a bounded layer.
    bed=p.get("grade")
    if bed is not None:
        require(isinstance(bed,dict) and "fill" in bed,"Road grade needs fill")
        bottom=integer(bed["bottom"],-64,y)
        top=integer(bed["top"],y,319)
    radius=width/2+shoulder
    inset=.5 if width%2==0 else 0
    distances={}
    offset=0
    for (x,z),(X,Z) in zip(points,points[1:]):
        dx,dz=X-x,Z-z
        length=hypot(dx,dz)
        require(0<length<=4096,"Invalid road segment")
        n=max(abs(dx),abs(dz))
        # Sample along the major axis and resolve all contacts by minimum distance.
        pad=int(radius+1)
        require((n+1)*(2*pad+1)<=1000000,"Split long roads")
        along_x=abs(dx)>=abs(dz)
        for k in range(-pad,n+pad+1):
            u=x+dx*k/n
            v=z+dz*k/n
            for l in range(-2*pad,2*pad+1):
                i,j=(round(u),round(v)+l) if along_x else (round(u)+l,round(v))
                a,b=i-x-inset,j-z-inset
                t=max(0,min(1,(a*dx+b*dz)/(length*length)))
                dist=hypot(a-dx*t,b-dz*t)
                if dist<radius and ((i,j) not in distances or distances[i,j][0]>dist):
                    distances[i,j]=dist,offset+length*t
            require(len(distances)<=500000,"Split large road networks")
        offset+=length
    for (x,z),(distance,chainage) in distances.items():
        m=p["surface"] if distance<width/2 else p.get("curb","polished_andesite")
        if "stripe" in p and distance<width/2 and distance<=.51 and int(chainage+1e-7)%9<4:
            m=p["stripe"]
        if bed is not None:
            if bottom<y:
                yield box([x,bottom,z],[x,y-1,z],bed["fill"])
            if y<top:
                yield box([x,y+1,z],[x,top,z],"air")
        yield dict(pos=[x,y,z],block=m)


def expand_feature(part):
    return {"facade":facade,"ridge_roof":roof,"terrain":terrain,"road":road}[part["type"]](part)
