import re


def first_number(text):
	"""First number inside a size such as '110x63', '100K9' or 'DIDS BEND 100' (0 when there is none)."""
	match = re.search(r"\d+(?:\.\d+)?", str(text or ""))
	return float(match.group(0)) if match else 0.0


def trench_depth_m(size):
	"""Trench depth (m) for a pipe size in mm: diameter + 1.0 m (client sheet 'New Pipe Laying Measurement 18.12.2026': Calculated Depth = Dia + 1.0m). 0 when the size has no number (no rule)."""
	diameter = first_number(size)
	if diameter <= 0:
		return 0.0
	return round(diameter / 1000 + 1.0, 4)


def size_from_number(number):
	number = float(number or 0)
	return ("%g" % number) if number else ""


def item_size_text(item):
	"""Size text of an Item (or Item-like dict): the Size field, else the old numeric diameter."""
	size = (item.get("custom_cmr_size") or "").strip()
	return size or size_from_number(item.get("custom_cmr_diameter"))


def normalize_size(raw):
	"""Library size text -> display size: '110 MM X 63 MM' -> '110x63'; text without a digit is not a size."""
	text = re.sub(r"\s+", " ", str(raw or "").strip())
	if not re.search(r"\d", text):
		return ""
	text = re.sub(r"(?<=\d)\s*MM\b", "", text, flags=re.I)
	text = re.sub(r"(?<=[\d.'\"])\s*[xX\u00d7]\s*(?=\d)", "x", text)
	return re.sub(r"\s+", " ", text).strip()
