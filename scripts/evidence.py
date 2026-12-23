"""按独立视角合并构件记录，标出有变化的部位。"""

from collections import Counter

from plan_io import Check


def CollectEvidence(data, groups):
	"""汇总各独立拍摄组对构件的观察。"""
	results = {}
	for label, item in data.items():
		Check(isinstance(label, str) and label.strip() and isinstance(item, dict), "构件记录无效")
		votes = {}
		observations = item.get("observations", [])
		for row in observations:
			view = row.get("view")
			Check(
				all(isinstance(v, str) and v.strip() for v in (view, row.get("note"))),
				"观测记录缺少视角或依据",
			)
			if row.get("visible", True) is False:
				continue
			Check(row.get("visible", True) is True, "visible 应为布尔值")
			Check(isinstance(row.get("value"), str) and row["value"].strip(), "缺少统一口径的观测值")
			votes.setdefault(groups.get(view, view), set()).add(row["value"])
		values = set().union(*votes.values())
		value = None
		if not values:
			value = item.get("assume")
			Check(isinstance(value, str) and value.strip(), f"构件 {label} 缺少观测或推断")
			status = "inferred"
		elif len(values) > 1:
			status = "conflict"
		else:
			value = next(iter(values))
			status = "confirmed" if len(votes) > 1 else "single"
		results[label] = {
			"status": status,
			"value": value,
			"sources": sorted(votes),
			"observations": observations,
		}
	return results


def CompareEvidence(old, new):
	"""比较新旧构件观察并标出变化。"""
	report = {}
	for key in sorted(set(old) | set(new)):
		previous = old.get(key, {})
		current = new.get(key, {})
		if not current:
			state = "missing"
		elif current["status"] == "conflict":
			state = "conflict"
		elif not previous:
			state = "added"
		elif previous["status"] == "inferred" and current["status"] != "inferred":
			state = "replace_inference"
		elif previous["value"] != current["value"]:
			state = "recheck"
		elif (
			previous["status"] != current["status"]
			or previous["sources"] != current["sources"]
			or previous.get("observations") != current.get("observations")
		):
			state = "evidence_changed"
		else:
			state = "unchanged"
		report[key] = state
	return report


def EvidenceSummary(rows):
	"""统计已确认、单视角和推断构件。"""
	return dict(Counter(r["status"] for r in rows.values()))
