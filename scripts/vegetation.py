"""Deterministic, ground-anchored vegetation for Bedrock plans."""
from functools import lru_cache
from random import Random
from materials import FLOWERS, preset
from custom_tree import custom_shape

SOIL = {"grass_block", "dirt", "coarse_dirt", "podzol", "rooted_dirt", "moss_block"}
# Height counts vertical logs, not the cap of leaves above them.
HEIGHT = {"oak": (4, 6), "birch": (5, 7), "spruce": (6, 10),
          "fancy_oak": (7, 11), "dark_oak": (6, 8)}
FACES = ("north", "south", "west", "east")
STEPS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def local_random(seed, x, z, tag=0):
    # Independent streams keep edits in one planting bed local.
    return Random(f"{seed}/{x}/{z}/{tag}")


@lru_cache(None)
def state(spec):
    value = preset(spec)
    return value["name"], tuple(sorted(value.get("states", {}).items()))


def tree_shape(root, species, seed=0, height=None):
    """Return a connected candidate, including correctly oriented branch logs."""
    x, y, z = root
    y -= 1  # Layer 1 is the first log. Layer 0 is the soil.
    require(isinstance(species, str) and species in HEIGHT, "Unknown tree species")
    rng = local_random(seed, x, z)
    low, high = HEIGHT[species]
    require(height is None or type(height) is int and low <= height <= high,
            f"{species} trunk height must be {low}..{high}")
    h = rng.randint(low, high) if height is None else height
    wood = "oak" if species == "fancy_oak" else species
    logs, leaves = {}, set()

    def log(u, v, w, axis="y"):
        logs[x+u, y+v, z+w] = state(wood+"_log@"+axis)

    def crown(u, v, w, radius, corners=.5, wide=0):
        # Vanilla-style square tiers. Clip only corners, never punch interior holes.
        for i in range(-radius, radius+1+wide):
            for k in range(-radius, radius+1+wide):
                a, b = max(-i, i-wide), max(-k, k-wide)
                if radius and a == b == radius and rng.random() >= corners:
                    continue
                if radius >= 3 and a+b == 2*radius-1 and rng.random() < .5:
                    continue
                leaves.add((x+u+i, y+v, z+w+k))

    if species in ("oak", "birch"):
        for j in range(1, h+1):
            log(0, j, 0)
        for dy, r in ((-2, 2), (-1, 2), (0, 1), (1, 1)):
            crown(0, h+dy, 0, r, 0 if dy == 1 else .5)
    elif species == "spruce":
        for j in range(1, h+1):
            log(0, j, 0)
        # Alternate broad skirts and narrow whorls below a single pointed tip.
        tiers = [0, 1, 1, 2, 1, 2, 2, 1, 2]
        if h == 10 or h >= 8 and rng.randrange(2):
            tiers[6:] = [3, 1, 2]
        if h >= 8 and rng.randrange(2):
            tiers.pop(2)
            tiers.append(1)
        for d in range(h+1-rng.randint(2, min(h-4, 3))):
            crown(0, h+1-d, 0, tiers[d], 0)
    elif species == "fancy_oak":
        for j in range(1, h+1):
            log(0, j, 0)

        def tuft(u, v, w):
            for dy, r in ((-1, 1), (0, 2), (1, 2), (2, 1)):
                crown(u, v+dy, w, r, .15 if r == 2 else .45)
        tuft(0, h, 0)
        for dx, dz in rng.sample(STEPS, rng.randint(3, 4)):
            length = rng.randint(2, 3)
            u, v, w = 0, rng.randint(max(3, h-5), h-3), 0
            for step in range(length):
                u, w = u+dx, w+dz
                log(u, v, w, "x" if dx else "z")
                if step == 0 or rng.randrange(2):
                    v += 1
                    log(u, v, w)
            tuft(u, v, w)
    elif species == "dark_oak":
        # Dark oak has a four-block base and a dense, off-centre crown.
        dx, dz = rng.choice(STEPS)
        for j in range(1, h+1):
            for i in range(2):
                for k in range(2):
                    log(i+dx*(j >= h-1), j, k+dz*(j >= h-1))
        for dy, radius in ((-2, 2), (-1, 3), (0, 3), (1, 2)):
            crown(dx, h+dy, dz, radius, 0, 1)
        if rng.randrange(3):
            crown(dx, h+2, dz, rng.randint(0, 1), 0, 1)
        for a, b in rng.sample(STEPS, 2):
            u, w = dx+int(a > 0)+a, dz+int(b > 0)+b
            log(u, h-1, w, "x" if a else "z")
            log(u, h-2, w)
            crown(u+a, h-2, w+b, 1, .25)
            crown(u+a, h-1, w+b, 1, .5)
    leaf = state(wood+"_leaves")
    return {**dict.fromkeys(sorted(leaves), leaf), **logs}


def soil(blocks, pos):
    return blocks.get(pos, (None,))[0] in SOIL


def ground(blocks, x, z, low, high):
    # Only the uppermost occupied layer inside the survey interval is eligible.
    for y in range(high, low-1, -1):
        p = x, y, z
        if p in blocks:
            return p if soil(blocks, p) else None
    return None


@lru_cache(None)
def neighbours(spacing):
    return tuple((i, k) for i in range(1-spacing, spacing)
                 for k in range(1-spacing, spacing) if i*i+k*k < spacing*spacing)


def grove_sites(lo, hi, spacing, density, seed):
    """Jittered candidates, with coherent patches of denser growth and clearings."""
    x0, _, z0 = lo
    x1, _, z1 = hi
    if not density:
        return
    cell = max(2, spacing*2//3)
    patch_rates = {}
    for pass_id in (0, 1):
        for i in range(x0//cell, x1//cell+1):
            for k in range(z0//cell, z1//cell+1):
                rng = local_random(seed, i, k, 10+pass_id)
                x = rng.randint(max(x0, i*cell), min(x1, i*cell+cell-1))
                z = rng.randint(max(z0, k*cell), min(z1, k*cell+cell-1))
                patch = x//(spacing*3), z//(spacing*3)
                if patch not in patch_rates:
                    patch_rates[patch] = density*(.25+.75*local_random(seed, *patch, 3).random())
                if rng.random() < patch_rates[patch]:
                    yield x, z


def single_species(p, resolve):
    """Use survey names as species evidence and orient each actual branch separately."""
    wood = set()
    for key, suffix in (("trunk", "_log"), ("leaves", "_leaves")):
        if key in p:
            name, _ = resolve(p[key])
            require(name.endswith(suffix), f"Expected {suffix} in {key}")
            wood.add(name.removesuffix(suffix))
    species = p.get("species", next(iter(wood), "oak"))
    require(isinstance(species, str), "Expected a tree species")
    require(not wood or wood == {"oak" if species == "fancy_oak" else species},
            "Tree species does not match trunk and leaves")
    return species


def belt_columns(x0, z0, length, span, front, style, seed, height, base, accent, flowers):
    """Describe greenbelt columns in local coordinates from the path towards the rear."""
    along_x = front in ("north", "south")
    # Each run shares a colour, profile and bloom type. Offsets break up stripes.
    rng = local_random(seed, x0, z0, 2)
    u = 0
    while u < length:
        run = min(length-u, rng.randint(4, 8))
        dark = rng.random() < .38
        flower = (state(rng.choice(flowers)) if flowers and style != "trimmed"
                  and rng.random() < (.8 if style == "layered" else .55) else None)
        nflowers = min(run, rng.randint(1, 3)) if flower else 0
        first = rng.randint(0, run-nflowers) if flower else 0
        inset = rng.randrange(min(3, span)) if style == "natural" else 0
        tall = rng.random() < .7
        for i in range(run):
            end = min(i, run-i-1)
            for j in range(span):
                v = j if front in ("north", "west") else span-1-j
                a, b = (u+i, v) if along_x else (v, u+i)
                x, z = x0+a, z0+b
                material, h = base, height
                if style != "trimmed":
                    rear = j*2 >= span
                    material = accent if (rear and not dark) or (span == 1 and dark) else base
                    if style == "natural":
                        if j < inset or end == 0 and rng.random() < .55:
                            continue
                        h = min(height, 1+int(tall and end > 0)+int(rear and end > 1 and tall))
                        if span > 2 and j in (inset, span-1):
                            h = max(1, h-1)
                    else:
                        h = 1 if not rear and span > 1 else height
                        if not tall or end == 0:
                            h = max(1, h-1)
                    if flower and j == inset and first <= i < first+nflowers:
                        material, h = flower, 1
                    elif span > 2 and j == 0 and end == 0:
                        continue
                yield x, z, h, material, material == flower
        u += run


def plant(blocks, jobs, protected, resolve, report=None):
    """Plant after hardscape. Never overwrite any previously modelled block."""
    foliage = set()
    bases = set()
    zones = [(lo, hi) for p, lo, hi in jobs if p["type"] == "plant_clearance"]

    def free(pos):
        x, y, z = pos
        return (-64 <= y <= 319 and max(abs(x), abs(z)) < 30000000 and
                pos not in protected and not any(
                    a <= x <= d and b <= y <= e and c <= z <= f
                    for (a, b, c), (d, e, f) in zones))

    def nearby(x, z, distance):
        return any((x+i, z+k) in bases for i,k in neighbours(distance))

    def place(root, species, seed, height=None, design=None):
        x, y, z = root
        if design is not None:
            candidate = custom_shape(root, design, resolve, seed)
            feet = [(u,w) for (u,v,w),(m,_) in candidate.items() if v == y and m.endswith("_log")]
        else:
            size = 2 if species == "dark_oak" else 1
            feet = [(x+i, z+k) for i in range(size) for k in range(size)]
        if not all(soil(blocks, (u, y-1, v)) for u, v in feet):
            return "unsuitable ground"
        if design is None:
            candidate = tree_shape(root, species, seed, height)
        for pos, (m, _) in candidate.items():
            if not free(pos) or pos in blocks and (pos not in foliage or m.endswith("_log")):
                return f"obstacle or boundary at {pos}"
            if m.endswith("_leaves"):
                u, v, w = pos
                for level in (v-1, v-2):
                    below = blocks.get((u, level, w))
                    if below and below[0] not in SOIL and not below[0].endswith("_leaves"):
                        return f"insufficient headroom at {pos}"
        for pos, value in candidate.items():
            if pos not in blocks:
                blocks[pos] = value
                if value[0].endswith("_leaves"):
                    foliage.add(pos)
        bases.update(feet)
        return None

    def put_shrub(x, z, height, material, y0, y1):
        site = ground(blocks, x, z, y0, y1)
        if site is None:
            return 0
        y = site[1]
        count = 0
        for level in range(1, height+1):
            pos = x, y+level, z
            if pos in blocks or not free(pos):
                break
            blocks[pos] = material
            count += 1
        return count

    def leaf(key):
        value = resolve(key)
        require(value[0].endswith("_leaves"), "Use leaves for a hedge")
        props = dict(value[1])
        props.update(persistent_bit=True, update_bit=False)
        return value[0], tuple(sorted(props.items()))

    priority = {"tree": 0, "custom_tree": 0, "grove": 1, "greenbelt": 2, "plant_clearance": 3}
    for p, lo, hi in sorted(jobs, key=lambda item: priority[item[0]["type"]]):
        kind = p["type"]
        seed = p.get("seed", 0)
        require(type(seed) is int, "Vegetation seed must be an integer")
        require(-64 <= lo[1] <= hi[1] <= 319 and
                max(abs(q) for q in (*lo[::2], *hi[::2])) < 30000000,
                "Planting area outside Overworld")
        if kind == "plant_clearance":
            continue
        if kind == "custom_tree":
            error = place(lo, None, seed, design=p)
            require(not error, f"Cannot place custom tree at {lo}: {error}")
            result = dict(type=kind, root=lo, branches=len(p["branches"]), crowns=len(p["crowns"]))
        elif kind == "tree":
            species = single_species(p, resolve)
            height = p.get("height")
            error = place(lo, species, seed, height)
            require(not error, f"Cannot place {species} at {lo}: {error}")
            result = dict(type=kind, root=lo, species=species)
        else:
            x0, y0, z0 = lo
            x1, y1, z1 = hi
            width, depth = x1-x0+1, z1-z0+1
            require(width*depth <= 1000000 and width*depth*(y1-y0+1) <= 8000000,
                    "Split large planting areas")
            if kind == "grove":
                spacing = p.get("spacing", 5)
                density = p.get("density", .72)
                species = p.get("species", {"oak": 6, "birch": 2, "fancy_oak": 1})
                if isinstance(species, str):
                    species = {species: 1}
                require(type(spacing) is int and 3 <= spacing <= 24, "Grove spacing must be 3..24")
                require(type(density) in (int, float) and 0 <= density <= 1,
                        "Grove density must be in [0,1]")
                require(isinstance(species, dict) and species and all(
                    s in HEIGHT and type(w) is int and 1 <= w <= 100000
                    for s, w in species.items()), "Expected species or positive tree weights")
                slope=p.get("max_slope")
                require(slope is None or type(slope) is int and 0<=slope<=32,"Invalid grove slope")
                planted = {}
                names = sorted(species)
                weights = [species[n] for n in names]
                for x, z in grove_sites(lo, hi, spacing, density, seed):
                    site = ground(blocks, x, z, y0, y1)
                    if not site or nearby(x, z, spacing):
                        continue
                    if slope is not None:
                        adjacent=[ground(blocks,x+i,z+k,y0,y1) for i,k in ((1,0),(-1,0),(0,1),(0,-1))]
                        if any(q is None or abs(q[1]-site[1])>slope for q in adjacent):
                            continue
                    root = x, site[1]+1, z
                    rng = local_random(seed, x, z, 1)
                    chosen = rng.choices(names, weights)[0]
                    if chosen == "dark_oak" and (x == x1 or z == z1 or
                            any(nearby(x+i, z+k, spacing) for i,k in ((1,0),(0,1),(1,1)))):
                        continue
                    if not place(root, chosen, seed):
                        planted[chosen] = planted.get(chosen, 0)+1
                    require(len(blocks) <= 8000000, "Over 8 million blocks. Reduce scale.")
                result = dict(type=kind, bounds=[lo, hi], trees=sum(planted.values()),
                              species=planted)
            else:
                style = p.get("style", "layered")
                height = p.get("height", 2 if style != "trimmed" else 1)
                front = p.get("front", "south" if width >= depth else "east")
                require(style in ("trimmed", "layered", "natural"), "Unknown greenbelt style")
                require(type(height) is int and 1 <= height <= 3, "Hedge height must be 1..3")
                require(front in FACES, "Unknown planting bed front")
                base = leaf(p.get("block", "oak_leaves"))
                accent = leaf(p.get("accent", "dark_oak_leaves"))
                flowers = p.get("flowers", [])
                require(isinstance(flowers, list) and all(isinstance(f, str) and f in FLOWERS for f in flowers),
                        "Use a list of supported flowers")
                along_x = front in ("north", "south")
                length, span = (width, depth) if along_x else (depth, width)
                planted = blooms = 0
                for x, z, h, material, is_flower in belt_columns(
                        x0, z0, length, span, front, style, seed, height, base, accent, flowers):
                    n = put_shrub(x, z, h, material, y0, y1)
                    planted += n
                    if is_flower:
                        blooms += n
                result = dict(type=kind, bounds=[lo, hi], blocks=planted, flowers=blooms)
        require(len(blocks) <= 8000000, "Over 8 million blocks. Reduce scale.")
        if report is not None:
            report.append(result)
