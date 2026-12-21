"""Consolidate model-authored block observations before laying out a scene."""
import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import COLORS, material
from fuse import numeric, pixel, require
from measure import plane
from site_scale import layout
from features import KINDS
from evidence import components, changes, summarize

CUES = {"shape", "joint", "texture", "pattern", "orientation", "attachment",
        "transparency", "flow", "color", "lighting"}
CATALOG = json.loads((Path(__file__).resolve().parents[1] / "references" /
                      "blocks.json").read_text(encoding="utf-8"))
RANK = {"low": 0, "medium": 1, "high": 2}


def text(value):
    return isinstance(value, str) and bool(value.strip())


def candidate(spec):
    """Return an explicit palette entry and any missing visual state."""
    require(isinstance(spec, str) or (isinstance(spec, dict) and text(spec.get("name"))),
            "Expected block shorthand or a palette object")
    if isinstance(spec, str):
        require(not spec.endswith(("@", ":")), "Incomplete shorthand")
    name, pairs = material("item", {"item": spec})
    require(name != "air", "Keep voids in the geometry")
    states = dict(pairs)
    out = {"name": name}
    if states:
        out["states"] = states
    mode = spec.partition("@")[2] if isinstance(spec, str) else None
    needed = {}
    if name.endswith("_stairs"):
        needed = {"weirdo_direction": range(4), "upside_down_bit": (True, False)}
        if mode is not None and ":" not in mode:
            states.pop("upside_down_bit")
    elif name.endswith("_slab") and not name.endswith("_double_slab"):
        needed = {"minecraft:vertical_half": ("top", "bottom")}
    elif name.endswith("_log") or name in ("bone_block", "quartz_pillar"):
        needed = {"pillar_axis": ("x", "y", "z")}
    elif name == "ladder":
        needed = {"facing_direction": range(2, 6)}
    elif name in ("lantern", "soul_lantern"):
        needed = {"hanging": (True, False)}
    elif name in ("lava", "water", "flowing_lava", "flowing_water"):
        needed = {"liquid_depth": range(16)}
    elif name.endswith("trapdoor"):
        needed = {"direction": range(4), "open_bit": (True, False), "upside_down_bit": (True, False)}
    elif name.endswith("_wall"):
        needed = {"wall_connection_type_" + face: ("none", "short", "tall")
                  for face in ("north", "south", "west", "east")}
        needed["wall_post_bit"] = (True, False)
    for key, allowed in needed.items():
        if key in states:
            v = states[key]
            require(type(v) is type(allowed[0]) and v in allowed, f"Invalid {name}.{key}")
    # Legacy construction defaults are not observations.
    if needed and (mode == "" or not needed.keys() <= states.keys()):
        return out, "missing_state"
    if name not in COLORS:
        return out, "unlisted"
    return out, None


def decide(votes):
    """One best vote per source. A single independent vote must be high."""
    choices = {}
    clashes = []
    for group, entries in votes.items():
        rank = max(r for r, _ in entries)
        best = {key for r, key in entries if r == rank}
        if len(best) == 1:
            choices[group] = (best.pop(), rank)
        else:
            clashes.append(group)
    counts = Counter(key for key, _ in choices.values())
    status = "conflict" if clashes or choices else "uncertain"
    selected, support = None, []
    if counts:
        key, n = counts.most_common(1)[0]
        if n * 2 > len(choices):
            support = [g for g, (k, _) in choices.items() if k == key]
            if n > 1 or choices[support[0]][1] == RANK["high"]:
                status = "consensus" if n > 1 else "single"
                selected = key
            elif not clashes:
                status = "uncertain"
    return dict(status=status, selected=selected, independent=len(choices),
                supporting_groups=support, conflicting_groups=clashes,
                dissent=[g for g in choices if g not in support])


def visual_checks(item):
    names = set()
    for row in item["observations"]:
        for spec in [row.get("block"), *row.get("alternatives", [])]:
            if spec is not None:
                names.add(candidate(spec)[0]["name"])
    return [dict(family=entry["family"], inspect=entry["inspect"], compare=entry["compare"])
            for entry in CATALOG if any(n in entry.get("names", []) or
                                         n.endswith(tuple(entry.get("suffix", []))) for n in names)]


def identify(item, groups):
    rows = []
    names = defaultdict(list)
    states = defaultdict(list)
    require(item.get("observations"), "Each surface needs observations")
    for obs in item["observations"]:
        view, cues, confidence = obs["view"], obs["cues"], obs["confidence"]
        require(text(view) and text(obs["at"]) and text(obs["note"]), "Describe view, at and note")
        require(isinstance(cues, list) and cues and set(cues) <= CUES and confidence in RANK,
                "Invalid cues or confidence")
        group = groups.get(view, view)
        block, reason = candidate(obs["block"]) if obs.get("block") is not None else (None, "unknown")
        for alt in obs.get("alternatives", []):
            candidate(alt)
        rank = RANK[confidence]
        if block and not set(cues) - {"color", "lighting"}:
            reason = "color_only"
        elif block and not rank:
            reason = "weak"
        if reason in (None, "missing_state") and block["name"] in COLORS:
            names[group].append((rank, block["name"]))
        if not reason:
            states[group].append((rank, json.dumps(block, sort_keys=True)))
        rows.append(dict(obs, group=group, excluded=reason))

    identity = decide(names)
    result = decide(states)
    result.update(identity=identity, observations=rows)
    selected = json.loads(result["selected"]) if result["selected"] else None
    if identity["status"] == "conflict" or (selected and identity["selected"] != selected["name"]):
        result["status"] = "conflict"
        selected = None
    if "assume" in item and selected is None:
        fallback = item["assume"]
        require(text(fallback["reason"]), "State the reason for the approximation")
        selected, problem = candidate(fallback["block"])
        require(problem != "missing_state", "Approximation must specify block states")
        result["assumption"] = fallback["reason"]
    result["selected"] = selected
    return result

def measure_run(view, run, surfaces, project):
    """Use grid intervals on one rectangular plane, separately from block identity."""
    axis = run["axis"]
    axes = [a[1] for a in view["axes"]]
    require(axis in axes, "Run must follow a plane axis")
    i = axes.index(axis)
    count = run["count"]
    require(type(count) is int and count > 0 and text(run["note"]), "Count intervals and give evidence")
    surface = run["surface"]
    require(surface in surfaces, f"Unknown surface {surface}")
    obs = [r for r in surfaces[surface]["observations"] if r["view"] == view["view"]]
    require(obs, "Run needs a surface observed in this view")
    unit = run["unit"]
    require(unit in ("grid", "slab_height"), "Expected grid or slab_height")
    a, b = run["from"], run["to"]
    require(numeric(a, 2) and numeric(b, 2), "Run endpoints must be pixel pairs")
    if unit == "slab_height":
        def slab(row):
            if row.get("block") is None or row["confidence"] == "low" or "shape" not in row["cues"]:
                return False
            name = candidate(row["block"])[0]["name"]
            return name.endswith("_slab") and not name.endswith("_double_slab")
        if axis != "y" or not any(map(slab, obs)):
            return {"reason": "unverified_slab_height"}
    if not any(set(r["cues"]) & {"joint", "shape", "pattern"} for r in obs):
        return {"reason": "no_grid_evidence"}
    length = count * (0.5 if unit == "slab_height" else 1)
    radius = pixel(view)
    if math.dist(a, b) < max(4, 8 * radius):
        return {"reason": "too_short"}
    try:
        u, v = project(a), project(b)
        if min(u + v) < -1e-6 or max(u + v) > 1.000001:
            return {"reason": "outside"}
        delta = abs(u[i] - v[i])
        if delta < 1e-8 or abs(u[1-i] - v[1-i]) > .025:
            return {"reason": "off_axis"}
        span = length / delta
        # Bound the effect of moving both endpoints and perturb one control at a time.
        def error(p, value):
            return max(abs(project([p[0]+dx, p[1]+dy])[i] - value)
                       for dx in (-radius, radius) for dy in (-radius, radius))
        drift = error(a, u[i]) + error(b, v[i])
        if drift >= delta:
            return {"reason": "unstable"}
        corner_error = 0
        for j, (x, y) in enumerate(view["corners"]):
            for dx, dy in ((radius, 0), (-radius, 0), (0, radius), (0, -radius)):
                moved = list(view["corners"])
                moved[j] = [x+dx, y+dy]
                f = plane(moved, [1, 1])
                corner_error = max(corner_error, abs(length / abs(f(a)[i] - f(b)[i]) - span))
        sensitivity = length / (delta - drift) - span + corner_error
    except (ValueError, ZeroDivisionError):
        return {"reason": "unstable"}
    reason = "low_resolution" if sensitivity > max(.75, .06 * span) else None
    return dict(estimate=round(span, 4), sensitivity=round(sensitivity, 4), reason=reason)


def span_result(rows):
    # A repeated full-side count is an input scale, even if its pixel error
    # is tiny. Reserve disjoint, separately counted runs for verification.
    by_group = defaultdict(list)
    tests = []
    for row in rows:
        if row.get("check", False):
            tests.append(row)
        elif not row.get("reason"):
            by_group[row["group"]].append(row)
    result = dict(status="unusable", span=None, independent=len(by_group), runs=rows,
                  verification="unchecked", checked=0)
    if not by_group:
        return result
    values = []
    fitted = []
    for group in by_group.values():
        estimates = [r["estimate"] for r in group]
        if max(estimates) - min(estimates) > .75:
            result["status"] = "conflict"
            return result
        fitted.extend(group)
        values.append(min(group, key=lambda r: r["sensitivity"])["estimate"])
    if max(values) - min(values) > .75:
        result["status"] = "conflict"
        return result
    span = median(values)
    result.update(status="single" if len(values) == 1 else "consensus", span=span)
    failed = False
    for test in tests:
        if test.get("reason"):
            continue
        if test.get('full_span'):
            test['reason'] = 'full_span_not_independent'
            continue
        if not test.get("reference"):
            test["reason"] = "missing_reference"
            continue
        for row in fitted:
            if not row.get("reference") or test["reference"] == row["reference"]:
                test["reason"] = "missing_or_reused_reference"
                break
            if row["group"] == test["group"]:
                if test["plane"] != row["plane"]:
                    test["reason"] = "same_source_crop"
                    break
                if min(test["interval"][1], row["interval"][1]) > max(
                        test["interval"][0], row["interval"][0]) + 1e-6:
                    test["reason"] = "overlapping_count"
                    break
        if test.get("reason"):
            continue
        test["span_error"] = round(abs(test["estimate"]-span), 4)
        result["checked"] += 1
        failed |= test["span_error"] > .75
    if result["checked"]:
        result["verification"] = "failed" if failed else "passed"
    return result


def tree_form(item, groups):
    """Consolidate visual judgements about growth form independently of species."""
    votes = defaultdict(list)
    rows = []
    require(item.get("observations"), "Missing tree observations")
    for obs in item["observations"]:
        view, form = obs.get("view"), obs.get("form")
        confidence = obs.get("confidence")
        require(text(view) and text(obs.get("at")) and text(obs.get("note")),
                "Identify the view, location and visible tree structure")
        require(form in ("vanilla", "decorative", "uncertain") and confidence in RANK,
                "Invalid tree form or confidence")
        group = groups.get(view, view)
        rows.append(dict(obs, group=group))
        if form != "uncertain" and RANK[confidence]:
            votes[group].append((RANK[confidence], form))
    result = decide(votes)
    result["observations"] = rows
    if result["dissent"] or result["conflicting_groups"]:
        result.update(status="conflict", selected=None)
    if not result["selected"] and "assume" in item:
        guess = item["assume"]
        require(guess.get("form") in ("vanilla", "decorative") and text(guess.get("reason")),
                "State a provisional tree form and why it fits")
        result.update(selected=guess["form"], assumption=guess["reason"])
    return result


def survey(data):
    groups = data.get("groups", {})
    require(all(text(k) and text(v) for k, v in groups.items()), "Invalid view groups")
    require(data.get("surfaces"), "No surfaces")
    surfaces = {}
    for name, item in data["surfaces"].items():
        require(re.fullmatch(r"[\w.-]+", name), f"Invalid surface id {name}")
        surfaces[name] = identify(item, groups)
        surfaces[name]["visual_checks"] = visual_checks(item)
    runs = {}
    ids = set()
    for view in data.get("planes", []):
        face, ident, source = view["face"], view["id"], view["view"]
        require(text(face) and text(source) and text(ident) and ident not in ids, "Invalid plane id or view")
        ids.add(ident)
        axes = view["axes"]
        require(len(axes) == 2 and all(a in ("+x","-x","+y","-y","+z","-z") for a in axes)
                and axes[0][1] != axes[1][1], "Expected two distinct signed axes")
        axes = {a[1] for a in axes}
        if face not in runs:
            runs[face] = {axis: [] for axis in sorted(axes)}
        require(axes == runs[face].keys(), "Use the same world axes for a shared face")
        corners = view["corners"]
        require(len(corners) == 4 and all(numeric(p, 2) for p in corners), "Invalid corners")
        project = plane(corners, [1, 1])
        for run in view.get("runs", []):
            require(type(run.get("check", False)) is bool, "check must be boolean")
            if "reference" in run:
                require(text(run["reference"]), "Name the counted physical reference")
            measured = measure_run(view, run, surfaces, project)
            if measured["reason"] is None:
                i = [a[1] for a in view["axes"]].index(run["axis"])
                values = sorted(project(run[k])[i] for k in ("from", "to"))
                measured["interval"] = values if view["axes"][i][0]=="+" else [1-values[1],1-values[0]]
                measured["full_span"] = measured["interval"][1]-measured["interval"][0] >= .995
            row = {**run, **measured, "plane": ident, "view": source, "group": groups.get(source, source)}
            runs[face][run["axis"]].append(row)
    scales = {k: {axis: span_result(rows) for axis, rows in axes.items()} for k, axes in runs.items()}
    review = [k for k, v in surfaces.items() if v["status"] in ("uncertain","conflict")
              or any(d["dissent"] or d["conflicting_groups"] for d in (v, v["identity"]))]
    result = dict(surfaces=surfaces, review=review, scales=scales)
    if "components" in data:
        result["components"]=components(data["components"],groups)
    if "site" in data:
        result["site"] = layout(data["site"], scales)
    if data.get("trees"):
        trees = {name: tree_form(item, groups) for name, item in data["trees"].items()}
        result.update(trees=trees, tree_review=[name for name, row in trees.items()
                      if row["status"] in ("uncertain", "conflict")])
    return result


def for_fusion(data, report):
    planes = []
    for view in data.get("planes", []):
        if not view.get("points"):
            continue
        face = view["face"]
        span = [report["scales"][face][a[1]]["span"] for a in view["axes"]]
        require(None not in span, f"Unresolved scale on {face}")
        require(all(report["scales"][face][a[1]]["verification"] != "failed" for a in view["axes"]),
                f"Independent scale check failed on {face}")
        require(numeric(view.get("origin"), 3), "Supply a world origin for each landmark plane")
        plane_data = {k: view[k] for k in ("id", "axes", "origin", "corners", "points")}
        planes.append(dict(plane_data, pixel_error=pixel(view), span=span,
                           group=data.get("groups", {}).get(view["view"], view["view"])))
    require(planes, "No planes with landmarks")
    return {"planes": planes}


def bind(template, report):
    plan = deepcopy(template)
    palette = plan.setdefault("palette", {})
    used = set()
    noted = set()
    site = report.get("site")
    plan["survey_summary"]={k:len(report.get(k,[])) for k in ("surfaces","review","trees","tree_review")}
    if "components" in report:
        plan["evidence_summary"]=summarize(report["components"])
    if site:
        require(site["status"] == "ready", "Resolve conflicting site references before binding")
        require(plan.setdefault("site_target", site["size"]) == site["size"],
                "Stale site_target. Rebuild from the source template.")
        if site["group_targets"]:
            require(plan.setdefault("group_targets", site["group_targets"]) == site["group_targets"],
                    "Stale group_targets. Rebuild from the source template.")
        if site["basis"] == "design":
            for row in site["references"]:
                if row["fitted"] or (row["kind"] == "minimum" and site["raised_to_minimum"]
                                     and row["scale"] == site["scale"]):
                    plan.setdefault("inference_notes", []).append(row["note"])
    def marker(ref):
        if not isinstance(ref, dict) or "site_point" not in ref:
            return ref
        name = ref["site_point"]
        require(site and name in site["points"] and set(ref) == {"site_point", "y"}
                and type(ref["y"]) is int, "Expected a known site_point and integer y")
        x, z = site["points"][name]
        return [x, ref["y"], z]

    if "spawn" in plan:
        plan["spawn"] = marker(plan["spawn"])
    if "checkpoints" in plan:
        plan["checkpoints"] = list(map(marker, plan["checkpoints"]))

    for row in plan.get("quality",{}).get("routes",[]):
        if "start" in row:
            row["start"]=marker(row["start"])
        row["goals"]=list(map(marker,row["goals"]))
    for name in ("lights","landmarks"):
        for row in plan.get("quality",{}).get(name,[]):
            row["pos"]=marker(row["pos"])

    def visit(part):
        kind = part.get("type")
        if "evidence" in part:
            key=part["evidence"]
            rec=report.get("components",{}).get(key)
            require(rec and rec["status"]!="conflict",f"Review component {key}")
            if "observed_value" in part:
                require(part["observed_value"]==rec["value"],f"Stale component {key}")
            part["observed_value"]=rec["value"]
        if kind=="road" and "grade" in part:
            fill=part["grade"]["fill"]
            if isinstance(fill,str) and fill.startswith("$"):
                used.add(fill)
        if kind in KINDS:
            for field in ("frame","wall","glass","trim","mullion","ridge","cover","gable",
                          "surface","rock","bank","water","curb","stripe"):
                key=part.get(field)
                if isinstance(key,str) and key.startswith("$"):
                    used.add(key)
        for key in ("pos", "center", "origin"):
            if key in part:
                part[key] = marker(part[key])
        for key in ("from", "to"):
            ref = part.get(key)
            if isinstance(ref, dict) and "zone" in ref:
                require(site and ref["zone"] in site["zones"], f"Unknown site zone {ref['zone']}")
                require(set(ref) == {"zone", "y"} and type(ref["y"]) is int,
                        "Zone corners need zone and integer y")
                x, z = site["zones"][ref["zone"]][key]
                part[key] = [x, ref["y"], z]
        if kind in ("tree", "grove", "custom_tree") and (report.get("trees") or "tree_id" in part):
            ident = part.get("tree_id")
            require(text(ident) and ident in report.get("trees", {}),
                    "Link each tree or grove to a surveyed tree_id")
            rec = report["trees"][ident]
            require(rec["selected"], f"Check the evidence or state an assumption for tree {ident}")
            require(rec["selected"] != "decorative" or kind == "custom_tree",
                    f"Decorative tree {ident} needs a designed branch and crown layout")
            if ident not in noted and "assumption" in rec:
                plan.setdefault("inference_notes", []).append(f"{ident}: {rec['assumption']}")
                noted.add(ident)
        if kind == "custom_tree":
            for crown in part.get("crowns", []):
                require(isinstance(crown, dict), "Each crown needs at and radii")
                key = crown.get("leaves")
                if isinstance(key, str) and key.startswith("$"):
                    used.add(key)
        block = part.get("block")
        if isinstance(block, dict) and str(block.get("name", "")).startswith("$"):
            alias = block["name"]
            rec = report["surfaces"].get(alias[1:])
            require(rec and rec["identity"]["selected"] and rec["status"] == "uncertain",
                    f"Need an identified material with unresolved states: {alias}")
            block["name"] = rec["identity"]["selected"]
            require(block.get("states") and candidate(block)[1] is None,
                    f"Specify complete states for {alias}")

        for key in [part.get("block"), part.get("under"), part.get("accent"), part.get("trunk"),
                    part.get("leaves"), *part.get("mix", {})]:
            if isinstance(key, str) and key.startswith("$"):
                used.add(key)
        for child in part.get("parts", []):
            visit(child)
        if "part" in part:
            visit(part["part"])
    for part in plan.get("parts", []) + plan.get("blocks", []):
        visit(part)
    for key in sorted(used):
        require(key not in palette, f"Reserved survey alias {key} already in template")
        record = report["surfaces"].get(key[1:])
        require(record and record["selected"], f"Unresolved surface {key}")
        palette[key] = record["selected"]
        if "assumption" in record:
            plan.setdefault("inference_notes", []).append(f"{key}: {record['assumption']}")
    return plan


def save(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--planes", type=Path)
    parser.add_argument("--previous",type=Path,help="Previous survey report to compare")
    parser.add_argument("--template", type=Path)
    parser.add_argument("--plan", type=Path)
    args = parser.parse_args()
    require(bool(args.template) == bool(args.plan), "Use --template with --plan")
    data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    report = survey(data)
    if args.previous:
        old=json.loads(args.previous.read_text(encoding="utf-8-sig"))
        report["component_changes"]=changes(old.get("components",{}),report.get("components",{}))
    if "components" in report:
        print("Components:",summarize(report["components"]))
    save(args.output, report)
    print(len(report["surfaces"]), "surfaces. Review:", ", ".join(report["review"]) or "none")
    if "site" in report:
        site = report["site"]
        print("Site XZ:", site["size"], site["basis"], site["status"],
              "Review:", ", ".join(site["review"]) or "none")
    if "trees" in report:
        print(len(report["trees"]), "tree forms. Review:", ", ".join(report["tree_review"]) or "none")
    for face, axes in report["scales"].items():
        for axis, row in axes.items():
            if row["runs"]:
                print(face, axis, row["span"], row["status"], row["verification"])
    if args.planes:
        save(args.planes, for_fusion(data, report))
    if args.template:
        template = json.loads(args.template.read_text(encoding="utf-8-sig"))
        save(args.plan, bind(template, report))
