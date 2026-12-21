"""Build a tree from model-authored local branch paths and canopy landmarks."""
from collections import deque
from itertools import chain
from random import Random


def require(ok, message):
    if not ok:
        raise ValueError(message)


def vector(p):
    require(isinstance(p, (tuple, list)) and len(p) == 3 and all(type(i) is int for i in p),
            "Tree points and radii must be integer triples")
    return tuple(p)


def segment(a, b):
    """Visit crossings of cell faces in travel order. Split simultaneous crossings."""
    steps = [v-u for u, v in zip(a, b)]
    crossings = sorted(((j+.5)/abs(d), i)
                       for i, d in enumerate(steps) for j in range(abs(d)))
    p = list(a)
    for _, i in crossings:
        p[i] += 1 if steps[i] > 0 else -1
        yield tuple(p), "xyz"[i]


def cluster(center, radii, drop, seed):
    """Solid leaf core, a broken outline, and optional pendant foliage."""
    rng = Random(f"{seed}/{center}")
    fringe = Random(f"{seed}/{center}/fringe")
    x, y, z = center
    a, b, c = radii
    for i in range(-a, a+1):
        for k in range(-c, c+1):
            horizontal = (i/(a+.45))**2 + (k/(c+.45))**2
            if horizontal > 1.1:
                continue
            bottom = None
            for j in range(-b, b+1):
                d = horizontal + (j/(b+.45))**2
                if d > 1.1 or d > .72 and rng.random() < (d-.72)/.38:
                    continue
                if bottom is None:
                    bottom = y+j
                yield x+i, y+j, z+k
            if drop and bottom is not None and horizontal > .42 and fringe.random() < .53:
                length = fringe.randint(max(1, drop//3), drop)
                for j in range(1, min(length, bottom-1)+1):
                    yield x+i, bottom-j, z+k


def custom_shape(root, part, resolve, seed):
    """Return geometry only. Soil, reserved space and world bounds are checked on placement."""
    trunk, props = resolve(part.get("trunk", "oak_log@y"))
    require(trunk.endswith("_log"), "A custom tree needs a log trunk")
    logs = {axis: (trunk, tuple(sorted(dict(props, pillar_axis=axis).items())))
            for axis in "xyz"}
    paths, crowns = part.get("branches"), part.get("crowns")
    require(isinstance(paths, list) and 1 <= len(paths) <= 256, "Supply tree branch paths")
    require(isinstance(crowns, list) and 1 <= len(crowns) <= 256, "Supply tree crowns")
    origin = (0, 0, 0)
    skeleton = {origin: logs["y"]}
    budget = 32768
    for path in paths:
        require(isinstance(path, list) and len(path) >= 2, "Each branch needs at least two points")
        start = vector(path[0])
        require(start in skeleton, f"Branch must begin on existing wood at {start}")
        for end in map(vector, path[1:]):
            budget -= sum(abs(i-j) for i,j in zip(start, end))
            require(budget >= 0 and start != end and 0 <= end[1] <= 383, "Invalid branch span")
            for pos, axis in segment(start, end):
                skeleton.setdefault(pos, logs[axis])
            start = end

    radius = part.get("base_radius", 0)
    require(type(radius) is int and 0 <= radius <= 3, "Tree base radius must be 0..3")
    if radius:
        # Offset the transition of each buttress so the whole trunk never steps in at once.
        leader = list(map(vector, paths[0]))
        height = max(p[1] for p in leader)
        rng = Random(f"{seed}/base")
        spread = {(i, k): (i*i+k*k)**.5 + rng.uniform(-.25, .20)
                  for i in range(-radius, radius+1) for k in range(-radius, radius+1)
                  if i*i+k*k <= (radius+.3)**2}
        steps = chain.from_iterable(segment(a, b) for a, b in zip(leader, leader[1:]))
        for (x, y, z), axis in chain([(origin, "y")], steps):
            size = radius+.35-(radius+.35)*y/max(1, .64*height)
            for (i, k), distance in spread.items():
                if distance <= size:
                    skeleton.setdefault((x+i, y, z+k), logs[axis])

    leaves = {}
    budget = 1000000
    for crown in crowns:
        require(isinstance(crown, dict), "Each crown needs at and radii")
        center = vector(crown.get("at"))
        require(center in skeleton, f"Anchor crown on wood at {center}")
        radii = vector(crown.get("radii"))
        require(all(1 <= a <= 48 for a in radii), "Crown radii must be 1..48")
        drop = crown.get("drop", 0)
        require(type(drop) is int and 0 <= drop <= 64, "Invalid hanging length")
        a, b, c = radii
        budget -= (2*a+1)*(2*b+1+drop)*(2*c+1)
        require(budget >= 0, "Split oversized crowns")
        leaf, props = resolve(crown.get("leaves", part.get("leaves", "oak_leaves")))
        require(leaf.endswith("_leaves"), "Use leaf blocks for a crown")
        value = leaf, tuple(sorted(dict(props, persistent_bit=True, update_bit=False).items()))
        for p in cluster(center, radii, drop, seed):
            if p not in skeleton:
                leaves[p] = value

    # Keep foliage only when it is connected to this tree, independent of nearby trees.
    queue = deque(skeleton)
    result = dict(skeleton)
    while queue:
        x, y, z = queue.popleft()
        for p in ((x+1,y,z),(x-1,y,z),(x,y+1,z),(x,y-1,z),(x,y,z+1),(x,y,z-1)):
            if p in leaves:
                result[p] = leaves.pop(p)
                queue.append(p)
    require(len(result) > len(skeleton), "No visible leaves on custom tree")
    require(all(p[1] >= 0 for p in result), "Crown extends below the planting level")
    return {tuple(u+v for u,v in zip(root,p)): value for p,value in result.items()}
