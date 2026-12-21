"""Read-only, journal-only Bedrock worlds. Never extract or change the source."""
import re
import sys
import zipfile
import struct
from pathlib import Path
from io import BytesIO
from functools import lru_cache

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inspect_world import logical,check

def take(f,n):
    check(0<=n<=67108864,"Invalid field size")
    b=f.read(n)
    check(len(b)==n,"Truncated field")
    return b

def number(f,fmt):
    return struct.unpack("<"+fmt,take(f,struct.calcsize("<"+fmt)))[0]

def sized(f):
    n=0
    for bit in range(0,35,7):
        a=number(f,"B")
        n|=(a&127)<<bit
        if a<128:
            return take(f,n)
    raise ValueError("Invalid varint")

def text(f):
    return take(f,number(f,"H")).decode("utf8")

def value(f,t,depth=0):
    check(depth<10,"Too many nested palette fields")
    if t in range(1,7):
        return number(f,"?hiqfd"[t-1])
    if t==8:
        return text(f)
    if t==10:
        obj={}
        while True:
            kind=number(f,"B")
            if not kind:
                return obj
            key=text(f)
            obj[key]=value(f,kind,depth+1)
    raise ValueError(f"Unsupported palette tag {t}")

@lru_cache(32768)
def state(name,props):
    return name.removeprefix("minecraft:"),props

def section(data,sy):
    f=BytesIO(data)
    version,layers=take(f,2)
    check(version in (8,9),"Expected subchunk v8/v9")
    if version==9:
        check(number(f,"b")==sy,"Section Y mismatch")
    if not layers:
        return
    head=number(f,"B")
    bits=head>>1
    check(not head&1 and bits in (0,1,2,3,4,5,6,8,16),"Unsupported storage")
    per=32//bits if bits else 4096
    n=(4095//per)+1
    words=struct.unpack("<%dI"%n,take(f,4*n)) if bits else [0]
    count=number(f,"I") if bits else 1
    check(1<=count<=1<<bits,"Invalid palette")
    palette=[]
    for _ in range(count):
        check(number(f,"B")==10,"Expected little-endian compound")
        text(f)
        obj=value(f,10)
        palette.append(state(obj["name"],tuple(sorted(obj.get("states",{}).items()))))
    mask=(1<<bits)-1
    for i in range(4096):
        idx=(words[i//per]>>(i%per*bits))&mask
        check(idx<count,"Invalid palette index")
        block=palette[idx]
        if block[0]!="air":
            yield i,block

def read(path):
    sections={}
    with zipfile.ZipFile(path) as f:
        names=f.namelist()
        check(not any(n.lower().endswith((".ldb",".sst")) for n in names),
              "SSTable worlds are unsupported. Supply a journal-only export.")
        logs=sorted(n for n in names if re.fullmatch(r"db/\d+\.log",n))
        check(len(logs)==1 and f.getinfo(logs[0]).file_size<256*1024**2,
              "Need one db/NNNNNN.log below 256 MiB")
        title=f.read("levelname.txt").decode() if "levelname.txt" in names else ""
        pattern=r"@\[(-?\d+),(-?\d+),(-?\d+)\]~\[(-?\d+),(-?\d+),(-?\d+)\]"
        m=re.search(pattern,Path(path).stem) or re.search(pattern,title)
        bounds=None
        if m:
            a,b,c,d,e,g=map(int,m.groups())
            bounds=[list(map(min,(a,b,c),(d,e,g))),list(map(max,(a,b,c),(d,e,g)))]
        with f.open(logs[0]) as stream:
            for data in logical(stream):
                batch=BytesIO(data)
                seq,count=struct.unpack("<QI",take(batch,12))
                for i in range(count):
                    op=number(batch,"B")
                    check(op in (0,1),"Unknown journal operation")
                    k=sized(batch)
                    raw=sized(batch) if op else None
                    if len(k)==10 and k[8]==47 and seq+i>=sections.get(k,(-1,None))[0]:
                        sections[k]=seq+i,raw
                check(not batch.read(1),"Trailing bytes in batch")
    blocks={}
    for k,(_,raw) in sections.items():
        if not raw:
            continue
        cx,cz,sy=struct.unpack("<iixb",k)
        for i,block in section(raw,sy):
            x,y,z=cx*16+(i>>8),sy*16+(i&15),cz*16+(i>>4&15)
            if bounds:
                lo,hi=bounds
                if not(lo[0]<=x<=hi[0] and lo[1]<=y<=hi[1] and lo[2]<=z<=hi[2]):
                    continue
            blocks[x,y,z]=block
            check(len(blocks)<=8000000,"Selection exceeds 8 million occupied blocks")
    check(blocks,"No Overworld blocks in selection")
    return blocks,bounds
