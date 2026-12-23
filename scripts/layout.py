"""从逐栋清单绘制平面，检查相交范围和前门方位。"""

import argparse
import sys
from html import escape
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_io import Check, ReadJSON, WriteJSON
from site_scale import BuildingTargets


def LayoutReport(plan):
	"""检查逐栋范围、前立面和相交情况。"""
	layout = plan["building_layout"]
	BuildingTargets(plan, {})
	ordered = sorted(layout, key=lambda name: layout[name]["bounds"][0][0])
	active, overlaps = [], []
	for label in ordered:
		(x, z), (a, b) = layout[label]["bounds"]
		active = [(k, r, t, bottom) for k, r, t, bottom in active if r >= x]
		for k, right, top, bottom in active:
			if z <= bottom and top <= b:
				overlaps.append({"labels": [k, label], "bounds": [[x, max(z, top)], [min(a, right), min(b, bottom)]]})
		active.append((label, a, z, b))
	return {
		"count": len(layout), "overlaps": overlaps,
		"unknown_front": [k for k in ordered if layout[k]["front"] == "unknown"],
		"no_interior_view": [k for k in ordered if not layout[k].get("interior_views")],
	}


def DrawLayout(plan, dest):
	"""输出逐栋平面示意及结构化检查报告。"""
	report = LayoutReport(plan)
	layout = plan["building_layout"]
	corners = [p for row in layout.values() for p in row["bounds"]]
	x, z = map(min, zip(*corners))
	a, b = map(max, zip(*corners))
	w, h = a - x + 1, b - z + 1
	unit = max(w, h) / 1000
	border = unit * 24
	doc = [
		f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x-border} {z-border} {w+2*border} {h+2*border}">',
		f'<rect x="{x-border}" y="{z-border}" width="{w+2*border}" height="{h+2*border}" fill="#f6f4ec"/>',
		f'<text x="{x}" y="{z-6*unit}" font-size="{14*unit}" fill="#344b51">↑ −Z　→ +X　{len(layout)} 栋</text>',
	]
	marks = {r["id"]: r["pos"] for r in plan.get("quality", {}).get("landmarks", [])}
	for key, row in layout.items():
		(i, j), (m, n) = row["bounds"]
		width, depth = m - i + 1, n - j + 1
		size = min(15 * unit, width / (len(key) + 1), depth * 0.55)
		doc.append(
			f'<rect x="{i}" y="{j}" width="{width}" height="{depth}" fill="#d2e5dc" stroke="#285f55" '
			f'stroke-width="{unit}"><title>{escape(key)} · {row["front"]} · {width} × {depth}</title></rect>'
			f'<text x="{i+width/2}" y="{j+depth/2+size/3}" font-size="{size}" text-anchor="middle">{escape(key)}</text>'
		)
		if row["front"] != "unknown":
			u, _, v = marks[row["front_mark"]]
			doc.append(f'<circle cx="{u+.5}" cy="{v+.5}" r="{3*unit}" fill="#1759c4"/>')
	for row in report["overlaps"]:
		(i, j), (m, n) = row["bounds"]
		doc.append(f'<rect x="{i}" y="{j}" width="{m-i+1}" height="{n-j+1}" fill="#da6344" opacity=".65"/>')
	dest.mkdir(parents=True, exist_ok=False)
	WriteJSON(dest / "layout.json", report)
	(dest / "layout.svg").write_text("\n".join(doc) + "</svg>", encoding="utf8")
	return report


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("plan", type=Path)
	parser.add_argument("dest", type=Path)
	args = parser.parse_args()
	plan = ReadJSON(args.plan)
	Check(plan.get("building_layout"), "需要逐栋清单")
	report = DrawLayout(plan, args.dest)
	print(report["count"], "栋，相交范围", len(report["overlaps"]))


if __name__ == "__main__":
	main()
