"""Check this writer's fresh archives, not arbitrary modified game saves."""
import re
import zipfile
from pathlib import Path
from struct import unpack_from
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bedrock import checksum, batches, manifest, string

def check(ok,msg):
    if not ok:
        raise ValueError(msg)

def logical(f):
    partial=None
    while True:
        page=f.read(32768)
        if not page:
            break
        i=0
        while i+7<=len(page):
            crc,n,t=unpack_from("<IHB",page,i)
            i+=7
            part=page[i:i+n]
            i+=n
            check(len(part)==n and checksum(bytes([t])+part)==crc,"Corrupt journal")
            check(t in ((1,2) if partial is None else (3,4)),"Invalid fragment")
            partial=(partial or b"")+part
            if t in (1,4):
                yield partial
                partial=None
        check(not any(page[i:]),"Bad padding")
    check(partial is None,"Incomplete journal")

def verify(path,blocks=None):
    path=Path(path)
    with zipfile.ZipFile(path) as f:
        title=f.read("levelname.txt").decode()
        m=re.fullmatch(r".+@\[(-?\d+),(-?\d+),(-?\d+)\]~\[(-?\d+),(-?\d+),(-?\d+)\]",title)
        check(m and title==path.stem,"Filename and world range must match")
        coords=tuple(map(int,m.groups()))
        check(-64<=coords[1]<=coords[4]<=319 and all(coords[i]<=coords[i+3] for i in range(3)),"Invalid range")
        dat=f.read("level.dat")
        check(unpack_from("<II",dat)==(10,len(dat)-8) and string("LevelName")+string(title) in dat,"Bad level.dat")
        check(f.read("db/CURRENT")==b"MANIFEST-000000\n" and f.read("db/MANIFEST-000000")==manifest(),"Invalid manifest")
        if blocks:
            expected=tuple(fn(p[i] for p in blocks) for fn in (min,max) for i in range(3))
            check(coords==expected,"Wrong selection")
            records=batches(blocks)
        count=0
        with f.open("db/000001.log") as stream:
            for count,data in enumerate(logical(stream),1):
                check(unpack_from("<QIB",data)==(count,1,1),"Bad batch")
                if blocks:
                    check(next(records,None)==data,"Serialized block mismatch")
        check(count>0 and (not blocks or next(records,None) is None),"Missing records")
        if blocks is not None and len(blocks)<=1000000:
            from archive import read
            decoded,_=read(path)
            check(decoded==blocks,"Decoded block coordinates or states differ from plan")
        return title,count

if __name__=="__main__":
    print(verify(sys.argv[1]))
