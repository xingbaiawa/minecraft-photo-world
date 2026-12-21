"""Fit one horizontal scale to a rectified site or an earlier layout."""
from math import floor, hypot
from statistics import median

from fuse import numeric, require


def integers(p, n):
    return numeric(p, n) and all(type(x) is int for x in p)


def rectangle(box):
    return (isinstance(box, (list, tuple)) and len(box) == 2
            and all(numeric(p, 2) for p in box)
            and all(a < b for a, b in zip(*box)))


def fit(references, scales, diagonal):
    """Keep design choices separate from measured spans and held-out checks."""
    rows = []
    priority = ("target", "grid", "design")
    require(isinstance(references, list) and all(isinstance(r, dict) for r in references),
            "Expected a list of site references")
    for ref in references:
        kind, key, span = ref.get("kind"), ref.get("reference"), ref.get("span")
        check = ref.get("check", False)
        require(isinstance(key, str) and key.strip() and kind in (*priority, "minimum"),
                "Identify the physical reference and its scale kind")
        require(type(check) is bool and not (check and kind == "minimum"), "Invalid site check")
        require(numeric([span], 1) and 0 < span <= diagonal, f"Invalid source span for {key}")
        if kind == "grid":
            axis = ref.get("axis")
            run = scales.get(ref.get("face"), {}).get(axis)
            require(axis in ("x", "z") and run and run["span"] and run["verification"] != "failed"
                    and "blocks" not in ref, f"Need a usable surveyed horizontal grid for {key}")
            blocks = run["span"]
        else:
            blocks = ref.get("blocks")
            if kind in ("design", "minimum"):
                require(isinstance(ref.get("note"), str) and ref["note"].strip(),
                        f"Explain the size assumption for {key}")
        require(numeric([blocks], 1) and blocks > 0, f"Invalid target length for {key}")
        rows.append(dict(ref, blocks=blocks, scale=blocks/span, check=check))

    basis = next((k for k in priority if any(r["kind"] == k and not r["check"] for r in rows)), None)
    require(basis, "Need a target, grid or design reference for site scale")
    # Use one long baseline per physical object. Retain all shorter spans for review.
    chosen = {}
    for row in rows:
        key = row["reference"]
        if row["kind"] == basis and not row["check"]:
            if key not in chosen or row["span"] > chosen[key]["span"]:
                chosen[key] = row
    base = median(row["scale"] for row in chosen.values())
    lower = max((r["scale"] for r in rows if r["kind"] == "minimum"), default=0)
    raised = basis == "design" and lower > base
    scale = lower if raised else base
    review = []
    conflict = False
    for row in rows:
        kind, key = row["kind"], row["reference"]
        predicted = row["span"] * scale
        delta = predicted - row["blocks"]
        tolerance = {"target": .5, "grid": .75, "design": max(1, .12 * row["blocks"]),
                     "minimum": 0}[kind]
        ok = delta >= -1e-8 if kind == "minimum" else abs(delta) <= tolerance
        if kind == basis and not row["check"] and abs(row["span"]*base-row["blocks"]) > tolerance:
            conflict = True
            ok = False
        row.update(projected=round(predicted, 3), error=round(delta, 3),
                   fitted=chosen.get(key) is row, consistent=ok)
        if not ok:
            review.append(key)
    return dict(status="conflict" if conflict else "ready", basis=basis, scale=scale,
                raised_to_minimum=raised, references=rows, review=sorted(set(review)))


def layout(site, scales):
    require(("extent" in site) != ("bounds" in site), "Supply site extent or previous world bounds")
    previous = "bounds" in site
    if previous:
        bounds = site["bounds"]
        require(isinstance(bounds, list) and len(bounds) == 2 and all(integers(p, 3) for p in bounds)
                and all(a <= b for a, b in zip(*bounds)), "Invalid previous occupied bounds")
        lo, hi = bounds
        extent = [[lo[0], lo[2]], [hi[0]+1, hi[2]+1]]
    else:
        extent = site["extent"]
    require(rectangle(extent), "Expected increasing site edge pairs")
    lo, hi = extent
    axes = site.get("axes", ["+x", "+z"])
    require(isinstance(axes, list) and len(axes) == 2 and all(a in ("+x", "-x", "+z", "-z") for a in axes)
            and axes[0][1] != axes[1][1], "Need two distinct signed horizontal axes")
    origin = site.get("origin", lo if previous else [0, 0])
    require(integers(origin, 2), "Expected minimum world X and Z")
    spans = [b-a for a, b in zip(lo, hi)]
    report = fit(site.get("references", []), scales, hypot(*spans))

    def project_xz(point, cell=False):
        # Quantize all edges in one frame. Marks select the containing cell.
        pos = list(origin)
        for i, axis in enumerate(axes):
            j = "xz".index(axis[1])
            d = point[i]-lo[i] if axis[0] == "+" else hi[i]-point[i]
            distance = d*report["scale"]
            pos[j] += min(report["size"][j]-1, floor(distance)) if cell else floor(distance + .5)
        return pos

    def project(box, name):
        require(rectangle(box) and all(a <= u < v <= b for a, u, v, b in zip(lo, *box, hi)),
                f"Invalid or out-of-site rectangle {name}")
        pairs = list(zip(project_xz(box[0]), project_xz(box[1])))
        start, end = [min(p) for p in pairs], [max(p)-1 for p in pairs]
        size = [b-a+1 for a, b in zip(start, end)]
        require(min(size) > 0, f"{name} collapses below one block. Review the scale.")
        return {"from": start, "to": end, "size": size}

    report.update(project(extent, "site"))
    report["zones"] = {key: project(box, key) for key, box in site.get("zones", {}).items()}
    report["group_targets"] = {}
    for label, zone in site.get("check_groups", {}).items():
        require(label.strip() and zone in report["zones"], f"Unknown zone for site group {label}")
        report["group_targets"][label] = report["zones"][zone]["size"]
    report["points"] = {}
    for key, point in site.get("points", {}).items():
        require(numeric(point, 2) and all(a <= q < b for a, q, b in zip(lo, point, hi)),
                f"Point outside site: {key}")
        report["points"][key] = project_xz(point, cell=True)
    if previous:
        w, d = report["size"]
        report.update(previous_size=spans, area_ratio=round(w*d/(spans[0]*spans[1]), 4))
    return report


def size_check(bounds, target):
    """Compare occupied inclusive bounds, allowing for trim and grid rounding."""
    actual = [bounds[1][i]-bounds[0][i]+1 for i in (0, 2)]
    require(integers(target, 2) and min(target) > 0, "Expected site_target [width, depth]")
    delta = [a-t for a, t in zip(actual, target)]
    return dict(actual=actual, target=target, delta=delta,
                passed=all(abs(d) <= (0 if t < 5 else max(1, round(.02*t))) for d, t in zip(delta, target)))


def group_sizes(owners, targets):
    """Measure only surviving blocks of selected structural groups."""
    boxes = {}
    for pos, label in owners.items():
        if label not in boxes:
            boxes[label] = [list(pos), list(pos)]
        lo, hi = boxes[label]
        for axis in (0, 2):
            lo[axis] = min(lo[axis], pos[axis])
            hi[axis] = max(hi[axis], pos[axis])
    results = {}
    for label, target in targets.items():
        require(label in boxes, f"No structural blocks left for site group {label}")
        results[label] = size_check(boxes[label], target)
    return results
