"""Track model-authored component observations independently of material votes."""
from collections import Counter
from fuse import require


def components(data,groups):
    results={}
    for label,item in data.items():
        require(isinstance(label,str) and label.strip() and isinstance(item,dict),"Invalid component")
        votes={}
        observations=item.get("observations",[])
        for row in observations:
            view=row.get("view")
            require(all(isinstance(v,str) and v.strip() for v in (view,row.get("note"))),
                    "Supply view, normalized value and visual evidence")
            if row.get("visible",True) is False:
                continue
            require(row.get("visible",True) is True,"Use a boolean visible flag")
            require(isinstance(row.get("value"),str) and row["value"].strip(),"Supply a normalized value")
            votes.setdefault(groups.get(view,view),set()).add(row["value"])
        values=set().union(*votes.values())
        value=None
        if not values:
            value=item.get("assume")
            require(isinstance(value,str) and value.strip(),f"Document a provisional design for {label}")
            status="inferred"
        elif len(values)>1:
            status="conflict"
        else:
            value=next(iter(values))
            status="confirmed" if len(votes)>1 else "single"
        results[label]=dict(status=status,value=value,sources=sorted(votes),observations=observations)
    return results


def changes(old,new):
    report={}
    for key in sorted(set(old)|set(new)):
        previous=old.get(key,{})
        current=new.get(key,{})
        if not current:
            state="missing"
        elif current["status"]=="conflict":
            state="conflict"
        elif not previous:
            state="added"
        elif previous["status"]=="inferred" and current["status"]!="inferred":
            state="replace_inference"
        elif previous["value"]!=current["value"]:
            state="recheck"
        elif (previous["status"]!=current["status"] or previous["sources"]!=current["sources"]
              or previous.get("observations")!=current.get("observations")):
            state="evidence_changed"
        else:
            state="unchanged"
        report[key]=state
    return report


def summarize(rows):
    return dict(Counter(r["status"] for r in rows.values()))
