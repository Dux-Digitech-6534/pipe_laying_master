// Quantities are only added up inside one unit: "1209.500 Meter + 220.000 Nos", never one number (1429.5) made of Meters and Nos.
export function quantityByUnit(rows, quantityField = "qty") {
  const totals = new Map();
  for (const row of rows || []) {
    const quantity = Number(row[quantityField]);
    if (!Number.isFinite(quantity) || !quantity) continue;
    const unit = row.uom || "";
    totals.set(unit, Math.round(((totals.get(unit) || 0) + quantity + Number.EPSILON) * 1000) / 1000);
  }
  if (!totals.size) return "0.000";
  return [...totals].map(([unit, quantity]) => `${quantity.toFixed(3)}${unit ? ` ${unit}` : ""}`).join(" + ");
}
