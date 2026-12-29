<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import "../modern-form.css";
import SearchSelect from "../components/forms/SearchSelect.vue";
import ActivityPanel from "../components/common/ActivityPanel.vue";
import { activeProject, projectRestricted } from "../projectContext.js";
import { takePrefill } from "../prefillContext.js";
import { quantityByUnit } from "../quantityTotals.js";

const props = defineProps({ pageKey: { type: String, required: true }, title: String, recordName: { type: String, default: "" }, hierarchyEnabled: { type: Boolean, default: false } });
const emit = defineEmits(["close", "saved", "create-master", "return-material", "edit-return"]);
const today = new Date().toISOString().slice(0, 10);
const loading = ref(true);
const saving = ref(false);
const error = ref("");
const success = ref(null);
const options = ref({ companies: [], projects: [], sites: [], zones: [], villages: [], pipes: [], suppliers: [], warehouses: [], items: [], item_attributes: {}, select_options: {}, contractors: [], measurements: [], users: [], purchase_orders: [], purchase_receipts: [], purchase_tax_templates: [] });
const form = ref({});
const activeRecordName = ref(props.recordName || "");
const documentInfo = ref(null);
const purchaseReturns = ref(null);
const measurementSegments = ref([]);
const loadingSegments = ref(false);
const gpsAccuracy = ref(null);
const gpsMessage = ref("");
const gpsMessageType = ref("");
const gpsCapturing = ref(false);
const restorationGpsTarget = ref("");
const unloadingCapturing = ref(false);
const unloadingMessage = ref("");
const unloadingMessageType = ref("");
const attachmentFields = [
  { field: "invoice_attachment", label: "Invoice" },
  { field: "test_report_attachment", label: "Test Report" },
  { field: "bilty_attachment", label: "Bilty" },
];

const isMaterial = computed(() => ["material-inward", "material-issue", "material-return"].includes(props.pageKey));
const isTransfer = computed(() => props.pageKey === "material-issue" || props.pageKey === "material-return");
const isHandover = computed(() => props.pageKey === "material-inward" && form.value.receipt_source === "Client Handover");
const showReceiptSource = computed(() => props.pageKey === "material-inward" && (Boolean(options.value.handover?.enabled) || isHandover.value));
const showUnloadingLocation = computed(() => props.pageKey === "material-inward" && Boolean(options.value.unloading_location?.enabled));
const unloadingFilled = value => value !== null && value !== undefined && value !== "";
const hasUnloadingLocation = computed(() => [form.value.unloading_latitude, form.value.unloading_longitude].every(value => unloadingFilled(value) && Number.isFinite(Number(value))));
const hasAnyUnloadingValue = computed(() => [form.value.unloading_latitude, form.value.unloading_longitude, form.value.unloading_accuracy].some(unloadingFilled));
const unloadingMapUrl = computed(() => hasUnloadingLocation.value ? `https://www.google.com/maps?q=${form.value.unloading_latitude},${form.value.unloading_longitude}` : "");
const hasLocationHierarchy = computed(() => props.hierarchyEnabled && ["pipe-laying", "valves", "restoration"].includes(props.pageKey));
const isRaisoniReferenceEntry = computed(() => props.hierarchyEnabled && ["valves", "restoration"].includes(props.pageKey));
const isRaisoniValve = computed(() => props.hierarchyEnabled && props.pageKey === "valves");
const isRaisoniRestoration = computed(() => props.hierarchyEnabled && props.pageKey === "restoration");
const filteredWarehouses = computed(() => options.value.warehouses.filter(row => !form.value.company || row.company === form.value.company));
const filteredReceivingStores = computed(() => filteredWarehouses.value.filter(row => !(row.parent_warehouse || "").startsWith("Contractor Warehouses")));
const filteredTargetWarehouses = computed(() => filteredWarehouses.value.filter(row => row.name !== form.value.source_warehouse));
const filteredSites = computed(() => options.value.sites.filter(row => form.value.project && row.project === form.value.project));
const filteredContractors = computed(() => (options.value.contractors || []).filter(row => form.value.project && row.project === form.value.project && (!form.value.site || row.site === form.value.site)));
const filteredZones = computed(() => (options.value.zones || []).filter(row => form.value.project && row.project === form.value.project && (!form.value.site || row.site === form.value.site)));
// Pipe Laying with a Pipe master: the village list is the project's villages, taken from its Sites ("Village, block - Block"); no Zone is needed
const siteVillages = computed(() => {
  const seen = new Set();
  return filteredSites.value.map(row => {
    const [village, ...rest] = String(row.site_name || row.name || "").split(", block - ");
    return { name: village.trim(), village_name: village.trim(), zone: rest.join(", block - ").trim(), site: row.name };
  }).filter(row => row.name && !seen.has(row.name) && seen.add(row.name)).sort((a, b) => a.name.localeCompare(b.name));
});
const filteredVillages = computed(() => props.pageKey === "pipe-laying" && props.hierarchyEnabled && usePipeMaster.value
  ? siteVillages.value.filter(row => !form.value.site || row.site === form.value.site)
  : (options.value.villages || []).filter(row => form.value.project && form.value.zone && row.project === form.value.project && (!form.value.site || row.site === form.value.site) && row.zone === form.value.zone));
const filteredMeasurements = computed(() => {
  if (isRaisoniReferenceEntry.value || !hasLocationHierarchy.value) return options.value.measurements;
  if (!form.value.project || !form.value.zone || !form.value.village) return [];
  return options.value.measurements.filter(row => row.project === form.value.project && (!form.value.site || row.site === form.value.site) && row.zone === form.value.zone && row.village === form.value.village);
});
const hasGpsLocation = computed(() =>
  form.value.gps_latitude !== null && form.value.gps_latitude !== "" && form.value.gps_latitude !== undefined &&
  form.value.gps_longitude !== null && form.value.gps_longitude !== "" && form.value.gps_longitude !== undefined
);
const gpsButtonLabel = computed(() => hasGpsLocation.value ? "Refresh Location" : "Capture GPS Location");
const submitLabel = computed(() => props.pageKey === "pipe-laying" && !props.hierarchyEnabled ? "Send for Approval" : "Save & Submit");
const isEditing = computed(() => Boolean(activeRecordName.value));
const isReadOnly = computed(() => Boolean(documentInfo.value && documentInfo.value.docstatus !== 0));
const statusLabel = computed(() => documentInfo.value?.docstatus === 0 ? "Draft" : documentInfo.value?.docstatus === 1 ? (documentInfo.value.status || "Submitted") : "Cancelled");
const formHeading = computed(() => !isEditing.value ? `New ${props.title}` : isReadOnly.value ? `View ${props.title}` : `Edit ${props.title}`);
const totalPipeLaidLength = computed(() => measurementTotal(form.value.segments, "actual_length"));
const totalExcavationQty = computed(() => measurementTotal(form.value.excavation_details, "actual_qty"));
function trenchDepthM(size) {
  const match = String(size || "").match(/\d+(?:\.\d+)?/);
  const diameter = match ? Number(match[0]) : 0;
  return diameter <= 0 ? 0 : Math.round((diameter / 1000 + 1) * 10000) / 10000;
}
const requiredExcavationQty = computed(() => roundedMeasurement((form.value.segments || []).reduce((total, row) => total + measurementNumber(row.actual_length) * measurementNumber(form.value.pipe_width) * trenchDepthM(row.size), 0)));
const excavationShort = computed(() => requiredExcavationQty.value > totalExcavationQty.value + 0.0005);
const totalRefillQty = computed(() => measurementTotal(form.value.refill_details, "quantity"));
const totalDewateringQty = computed(() => measurementTotal(form.value.dewatering_details, "dewatering_qty"));
// Block Name: the block part of the site names of this project ("Village, block - Ghatigaon" -> Ghatigaon)
const blockOptions = computed(() => [...new Set(filteredSites.value.map(row => String(row.site_name || "").split(" - ").slice(1).join(" - ").trim()).filter(Boolean))].sort().map(name => ({ name })));
function siteBlock(siteName) { return String((options.value.sites.find(x => x.name === siteName) || {}).site_name || "").split(" - ").slice(1).join(" - ").trim(); }
// Standard Width (client sheet): Min. 0.5 m, or the biggest laid diameter + 0.3 / 0.4 / 0.6 m
const STANDARD_WIDTHS = ["Min. 0.5 m", "D + 0.3", "D + 0.4", "D + 0.6"];
function applyStandardWidth() {
  const choice = form.value.standard_width;
  if (!choice) return;
  const diameter = Math.max(0, ...(form.value.segments || []).map(row => (Number(String(row.size || "").match(/\d+(?:\.\d+)?/)?.[0]) || 0) / 1000));
  const extra = { "D + 0.3": 0.3, "D + 0.4": 0.4, "D + 0.6": 0.6 }[choice];
  form.value.pipe_width = choice === "Min. 0.5 m" ? 0.5 : (diameter > 0 ? Math.max(0.5, Math.round((diameter + extra) * 1000) / 1000) : 0);
}
watch(() => (form.value.segments || []).map(row => row.size).join("|"), applyStandardWidth);
// Excavation / Refill Width (= Trench Width), Calculated Depth (= biggest pipe Dia + 1 m) and Refill Length (= pipe laid length) come from the top of the form
function syncDerivedDimensions() {
  if (props.pageKey !== "pipe-laying" || !props.hierarchyEnabled || isReadOnly.value) return;
  const width = measurementNumber(form.value.pipe_width);
  const depth = Math.max(0, ...(form.value.segments || []).map(row => trenchDepthM(row.size)));
  const laid = totalPipeLaidLength.value;
  (form.value.excavation_details || []).forEach(row => { row.width = width; if (depth > 0) row.calculated_depth = depth; recalculateExcavation(row); });
  (form.value.refill_details || []).forEach(row => { row.width = width; if (laid > 0) row.length = laid; recalculateRefill(row); });
}
watch(() => [form.value.pipe_width, (form.value.segments || []).map(row => row.size + ":" + row.actual_length).join("|"), (form.value.excavation_details || []).length, (form.value.refill_details || []).length].join("#"), syncDerivedDimensions);
function captureSegmentGps(row, which) {
  if (!navigator.geolocation) { error.value = "GPS location is unavailable in this browser or device."; return; }
  navigator.geolocation.getCurrentPosition(position => {
    row[`gps_latitude_${which}`] = Number(position.coords.latitude.toFixed(6));
    row[`gps_longitude_${which}`] = Number(position.coords.longitude.toFixed(6));
  }, () => { error.value = "Could not capture GPS. Please allow location access and try again."; }, { enableHighAccuracy: true, timeout: 20000 });
}
const totalFittingQty = computed(() => measurementTotal(form.value.fittings, "quantity"));
const totalConcreteQuantity = computed(() => roundedMeasurement(["m15", "m20", "m30"].reduce((total, grade) => total + concreteQtyNumber(grade), 0)));
const totalQuantityText = computed(() => quantityByUnit(form.value.items));
const totalSupplyCost = computed(() => roundedMeasurement((form.value.items || []).reduce((total, row) => total + amount(row), 0)));
const finalMaterialTotal = computed(() => roundedMeasurement(totalSupplyCost.value + measurementNumber(form.value.transport_cost)));
const breakupItems = computed(() => {
  const catalog = new Map((options.value.items || []).map(item => [item.item_code || item.name, item]));
  return (form.value.items || [])
    .filter(row => row.item_code)
    .map(row => {
      const item = catalog.get(row.item_code) || {};
      return { ...item, ...row, item_code: row.item_code, item_name: item.item_name || row.item_code, material_type: row.material_type || item.material_type || "" };
    })
    .filter(row => row.material_type === "Pipe");
});
const dismantlingQuantity = computed(() => roundedMeasurement(measurementNumber(form.value.dismantling_length) * measurementNumber(form.value.pipe_width) * measurementNumber(form.value.dismantling_depth)));

function blankItem() { return { item_code: "", qty: 1, rate: 0, uom: "", material_type: "", category: "", sub_category: "", moc: "", pressure_rating: "", size: "", consumable_type: "", purchase_order: "", purchase_order_item: "", source_stock: 0, target_stock: 0, unloading_latitude: null, unloading_longitude: null, unloading_accuracy: null }; }
function blankSegment() { return { pipe_no: "", pipe_item: "", sub_category: "", start_node: "", end_node: "", chainage_from: 0, chainage_to: 0, chainage_length: 0, drawing_length: 0, actual_length: 0, size: "", moc: "", pressure_rating: "", current_stock: 0, as_built_length: 0, gps_latitude_from: null, gps_longitude_from: null, gps_latitude_to: null, gps_longitude_to: null }; }
function blankExcavation() { return { excavation_type: "Ordinary Soil", length: 0, width: 0, calculated_depth: 0, actual_depth: 0, calculated_qty: 0, actual_qty: 0 }; }
function blankDewatering() { return { pump_capacity: 0, pumping_duration: 0, dewatering_qty: 0 }; }
function recalculateDewatering(row) { row.dewatering_qty = roundedMeasurement(measurementNumber(row.pump_capacity) * measurementNumber(row.pumping_duration)); }
function blankRefill() { return { material_type: "Sand", length: 0, width: 0, depth: 0, quantity: 0 }; }
function blankFitting() { return { item_code: "", sub_category: "", quantity: 1, uom: "", junction_no: "", gps_latitude: null, gps_longitude: null, current_stock: 0, moc: "", pressure_rating: "", size: "" }; }
function blankBreakup() { return { item_code: "", pipe_or_roll: "Pipe", nos: 1, length: 0, total_length: 0 }; }

function resetForm() {
  success.value = null; error.value = ""; documentInfo.value = null; purchaseReturns.value = null; activeRecordName.value = "";
  measurementSegments.value = [];
  gpsAccuracy.value = null;
  gpsMessage.value = "";
  gpsMessageType.value = "";
  restorationGpsTarget.value = "";
  unloadingCapturing.value = false;
  unloadingMessage.value = "";
  unloadingMessageType.value = "";
  if (props.pageKey === "material-inward") form.value = { posting_date: today, company: "", project: "", supplier: "", site: "", warehouse: "", po_number: "", supplier_delivery_note: "", mrn_no: "", vehicle_type: "Truck", vehicle_no: "", transporter_name: "", transport_cost: 0, driver_name: "", driver_mobile: "", lr_no: "", invoice_no: "", invoice_date: "", invoice_status: "Pending", invoice_attachment: "", test_report_attachment: "", bilty_attachment: "", receipt_source: "Purchase", handover_ref: "", handover_attachment: "", unloading_latitude: null, unloading_longitude: null, unloading_accuracy: null, remarks: "", items: [blankItem()], quantity_breakup: [] };
  else if (isTransfer.value) form.value = { posting_date: today, company: "", project: "", site: "", contractor_assignment: "", source_warehouse: "", target_warehouse: "", receiver: "", remarks: "", items: [blankItem()] };
  else if (props.pageKey === "pipe-laying") form.value = { laying_date: today, company: "", project: "", site: "", zone: "", village: "", pipeline_zone: "", type_of_work: "Distribution Network", block_name: "", checked_by: "", approved_by: "", standard_width: "", laying_mode: "Single", trench_method: "Open Trench", section_incharge: "", contractor_assignment: "", pipe_width: 0, restoration_required: 1, end_cap: "N/A", remarks: "", segments: [blankSegment()], excavation_details: [blankExcavation()], refill_details: [blankRefill()], dewatering_details: [blankDewatering()], fittings: [] };
  else if (props.pageKey === "valves") form.value = { installation_date: today, company: "", project: "", site: "", zone: "", village: "", pipe_measurement: "", pipe_no: "", contractor_assignment: "", valve_item: "", sub_category: "", quantity: 1, uom: "", moc: "", pressure_rating: "", size: "", current_stock: 0, chamber_size: "", specific_location: "", gps_latitude: null, gps_longitude: null, gps_accuracy: null, total_fitting_qty: 0, remarks: "", fittings: [] };
  else form.value = { restoration_date: today, company: "", project: "", site: "", zone: "", village: "", pipe_measurement: "", pipe_no: "", contractor_assignment: "", pipe_length: 0, pipe_width: 0, restoration_type: "CC Road", dismantling_length: 0, dismantling_depth: 0, dismantling_quantity: 0, m15_length: 0, m15_depth: 0, m20_length: 0, m20_depth: 0, m30_length: 0, m30_depth: 0, total_concrete_quantity: 0, gps_latitude_from: null, gps_longitude_from: null, gps_latitude_to: null, gps_longitude_to: null, remarks: "" };
  if (activeProject.value && !form.value.project) form.value.project = activeProject.value;
  const prefill = takePrefill(props.pageKey);
  if (prefill) form.value = { ...form.value, ...prefill, items: prefill.items?.length ? prefill.items : form.value.items };
}

function call(method, args = {}) {
  return new Promise((resolve, reject) => window.frappe.call({ method, args, callback: r => resolve(r.message), error: reject }));
}
async function loadDocument() {
  const result = await call("cmr_pipe_laying_master.api.entries.get_entry_document", { entry_type: props.pageKey, record_name: activeRecordName.value });
  documentInfo.value = result._document || null;
  purchaseReturns.value = result._purchase_returns || null;
  delete result._document;
  delete result._purchase_returns;
  form.value = result;
  // a saved row does not keep the Library Category: take it from the Item master
  for (const row of form.value.items || []) {
    if (row.item_code && !row.category) row.category = (options.value.items || []).find(item => (item.item_code || item.name) === row.item_code)?.category || "";
  }
  gpsAccuracy.value = form.value.gps_accuracy ?? null;
  if (isRaisoniValve.value && documentInfo.value?.docstatus === 0 && Number(form.value.gps_latitude) === 0 && Number(form.value.gps_longitude) === 0) {
    form.value.gps_latitude = null;
    form.value.gps_longitude = null;
  }
  if (isRaisoniRestoration.value && documentInfo.value?.docstatus === 0) {
    for (const target of ["from", "to"]) {
      if (Number(form.value[`gps_latitude_${target}`]) === 0 && Number(form.value[`gps_longitude_${target}`]) === 0) {
        form.value[`gps_latitude_${target}`] = null;
        form.value[`gps_longitude_${target}`] = null;
      }
    }
  }
  recalculatePipeForm();
}
async function loadOptions() {
  loading.value = true; error.value = "";
  try {
    options.value = await call("cmr_pipe_laying_master.api.entries.get_entry_options");
    if (isEditing.value) {
      await loadDocument();
      if (isRaisoniReferenceEntry.value && form.value.pipe_measurement) await loadMeasurementSegments(true);
    } else if (!isRaisoniReferenceEntry.value) {
      const company = options.value.companies?.[0]?.name || "";
      if (!form.value.company) form.value.company = company;
    }
  } catch (e) { error.value = "Form data could not be loaded. Please check document and role permissions."; }
  finally { loading.value = false; }
}
watch(() => [form.value.source_warehouse, form.value.target_warehouse], refreshAllStocks);
watch(() => form.value.company, company => {
  if (isReadOnly.value) return;
  for (const field of ["warehouse", "source_warehouse", "target_warehouse"]) {
    const selected = options.value.warehouses.find(row => row.name === form.value[field]);
    if (selected && company && selected.company !== company) form.value[field] = "";
  }
});
function clearMeasurementReference() {
  if (!["valves", "restoration"].includes(props.pageKey)) return;
  form.value.pipe_measurement = "";
  form.value.pipe_no = "";
  measurementSegments.value = [];
}
function projectChanged() {
  form.value.site = "";
  form.value.contractor_assignment = "";
  form.value.pipeline_zone = "";
  if (hasLocationHierarchy.value) {
    form.value.zone = "";
    form.value.village = "";
    clearMeasurementReference();
  }
}
function selectSite(clearContractor = true) {
  const site = options.value.sites.find(x => x.name === form.value.site);
  if (!site) return;
  form.value.company = site.company || form.value.company;
  if (clearContractor) form.value.contractor_assignment = "";
  if (hasLocationHierarchy.value) {
    form.value.zone = "";
    form.value.village = "";
    clearMeasurementReference();
  } else {
    form.value.project = site.project || form.value.project;
    form.value.zone = site.zone || form.value.zone;
    form.value.village = site.village || form.value.village;
  }
  if (props.pageKey === "material-inward" && site.default_warehouse) form.value.warehouse = site.default_warehouse;
  if (props.pageKey === "material-issue" && site.default_warehouse) form.value.source_warehouse = site.default_warehouse;
  if (props.pageKey === "material-return" && site.default_warehouse) form.value.target_warehouse = site.default_warehouse;

}
const projectPipes = computed(() => props.pageKey !== "pipe-laying" || !form.value.project ? [] : (options.value.pipes || []).filter(row => row.project === form.value.project));
const usePipeMaster = computed(() => projectPipes.value.length > 0);
// Work Type is picked first; the Pipeline Zone list then shows only the zones of that work type
function zoneWorkType(zone) {
  const name = String(zone || "").toUpperCase();
  return name.includes("RAW") ? "Raw Water Pipeline" : name.startsWith("CW") ? "Clear Water Pipeline" : (name.startsWith("OHT") || name.includes("DISTRIBUTION")) ? "Distribution Network" : name.includes("HSC") ? "HSC Connection" : "";
}
const pipelineZoneOptions = computed(() => [...new Set(projectPipes.value.map(row => row.pipeline_zone).filter(zone => !form.value.type_of_work || !zoneWorkType(zone) || zoneWorkType(zone) === form.value.type_of_work))].sort((a, b) => String(a).localeCompare(String(b), undefined, { numeric: true })).map(name => ({ name, count: projectPipes.value.filter(row => row.pipeline_zone === name).length })));
const zonePipeOptions = computed(() => projectPipes.value
  .filter(row => row.pipeline_zone === form.value.pipeline_zone)
  .sort((a, b) => String(a.pipe_id).localeCompare(String(b.pipe_id), undefined, { numeric: true }))
  .map(row => ({ ...row, label: `${row.pipe_id}`, detail: `${row.diameter} mm ${row.material || ""} · ${row.start_node} → ${row.stop_node}` })));
function pipeOptionsFor(row) {
  const usedElsewhere = new Set((form.value.segments || []).filter(other => other !== row && other.pipe_no).map(other => other.pipe_no));
  return zonePipeOptions.value.filter(pipe => !usedElsewhere.has(pipe.pipe_id));
}
function pipeLocked(row) { return usePipeMaster.value && !!row.pipe_no; }
function clearPipeDetails(row) {
  Object.assign(row, { pipe_no: "", pipe_item: "", sub_category: "", start_node: "", end_node: "", drawing_length: 0, size: "", moc: "", pressure_rating: "", uom: "", current_stock: 0 });
}
function pipelineZoneChanged() {
  (form.value.segments || []).forEach(clearPipeDetails);
  syncPipeZone();
}
// the old Zone is not asked on a Pipe master project: it follows the Pipeline Zone
function syncPipeZone() {
  if (props.pageKey === "pipe-laying" && usePipeMaster.value) form.value.zone = form.value.pipeline_zone || "";
}
watch(() => [form.value.pipeline_zone, usePipeMaster.value], syncPipeZone);
function pipeVillagePicked() {
  const row = siteVillages.value.find(item => item.name === form.value.village);
  if (!row) return;
  if (!form.value.site) form.value.site = row.site;
  if (!form.value.block_name && row.zone) form.value.block_name = row.zone;
}
function workTypeChanged() {
  if (form.value.pipeline_zone && zoneWorkType(form.value.pipeline_zone) && zoneWorkType(form.value.pipeline_zone) !== form.value.type_of_work) {
    form.value.pipeline_zone = "";
    (form.value.segments || []).forEach(clearPipeDetails);
    syncPipeZone();
  }
}
// Excavation Type dropdown: "Create a new type" opens a popup with the whole list + an add box
const excavationTypes = computed(() => selectOptions("excavation_type", ["Cement Concrete Pavement", "Bitumin Pavement", "Ordinary Soil", "Hard Rock with Blasting", "Hard Rock without Blasting", "Soft Rock"]));
const typePopup = ref({ open: false, row: null, name: "", error: "", busy: false });
function excavationTypePicked(row) {
  if (row.excavation_type !== "__new__") return;
  row.excavation_type = excavationTypes.value.includes("Ordinary Soil") ? "Ordinary Soil" : (excavationTypes.value[0] || "");
  typePopup.value = { open: true, row, name: "", error: "", busy: false };
}
async function addExcavationType() {
  const popup = typePopup.value;
  const name = popup.name.trim();
  if (!name) { popup.error = "Type name likho"; return; }
  popup.busy = true; popup.error = "";
  try {
    const values = await call("cmr_pipe_laying_master.api.entries.add_select_option", { key: "excavation_type", value: name });
    options.value.select_options = { ...options.value.select_options, excavation_type: values };
    if (popup.row) popup.row.excavation_type = values.find(v => v.toLowerCase() === name.toLowerCase()) || name;
    typePopup.value = { open: false, row: null, name: "", error: "", busy: false };
  } catch (e) {
    popup.error = (e && (e.message || e._server_messages)) ? String(e.message || "Could not add the type") : "Could not add the type";
  } finally { popup.busy = false; }
}
function pickExcavationType(value) {
  if (typePopup.value.row) typePopup.value.row.excavation_type = value;
  typePopup.value = { open: false, row: null, name: "", error: "", busy: false };
}
function pipePicked(row) {
  const pipe = zonePipeOptions.value.find(item => item.pipe_id === row.pipe_no);
  if (!pipe) { clearPipeDetails(row); return; }
  Object.assign(row, { start_node: pipe.start_node || "", end_node: pipe.stop_node || "", drawing_length: Number(pipe.length || 0), size: pipe.diameter ? String(Math.round(Number(pipe.diameter))) : "", moc: pipe.moc || "", pressure_rating: pipe.pressure_rating || "", sub_category: "", pipe_item: "", uom: "", current_stock: 0 });
  autoPickExecutionItem(row, "pipe_item");
}
function zoneChanged() {
  if (!hasLocationHierarchy.value) return;
  form.value.village = "";
  clearMeasurementReference();
}
function villageChanged() {
  if (hasLocationHierarchy.value) clearMeasurementReference();
}
function applyIssueTargetWarehouse(assignment) {
  const targetWarehouse = assignment?.contractor_warehouse || "";
  if (targetWarehouse && targetWarehouse === form.value.source_warehouse) {
    form.value.target_warehouse = "";
    window.frappe.show_alert({ message: "Contractor Store is the same as Receiving Store. Select a different To Store or update Contractor master.", indicator: "orange" }, 8);
    return;
  }
  form.value.target_warehouse = targetWarehouse;
}
function selectContractor() {
  const assignment = options.value.contractors.find(x => x.name === form.value.contractor_assignment);
  if (!assignment) return;
  const locationChanged = hasLocationHierarchy.value && (
    (assignment.project && assignment.project !== form.value.project) ||
    (assignment.site && assignment.site !== form.value.site)
  );
  form.value.company = assignment.company || form.value.company;
  form.value.project = assignment.project || form.value.project;
  form.value.site = assignment.site || form.value.site;
  if (locationChanged) {
    form.value.zone = "";
    form.value.village = "";
    clearMeasurementReference();
  }
  if (props.pageKey === "material-issue") applyIssueTargetWarehouse(assignment);
  if (props.pageKey === "material-return") form.value.source_warehouse = assignment.contractor_warehouse || "";

  if (!hasLocationHierarchy.value) selectSite(false);
  refreshAllStocks();
}
async function loadMeasurementSegments(preservePipeNo = false) {
  measurementSegments.value = [];
  if (!form.value.pipe_measurement) {
    form.value.pipe_no = "";
    return;
  }

  loadingSegments.value = true;
  try {
    const rows = await call("cmr_pipe_laying_master.api.entries.get_measurement_segments", {
      pipe_measurement: form.value.pipe_measurement,
      purpose: props.pageKey === "restoration" ? "restoration" : "valve",
    });
    measurementSegments.value = rows || [];
    const currentExists = measurementSegments.value.some(row => row.pipe_no === form.value.pipe_no);
    if (!preservePipeNo) {
      form.value.pipe_no = measurementSegments.value.length === 1 ? measurementSegments.value[0].pipe_no : "";
    } else if (!currentExists && !isReadOnly.value) {
      form.value.pipe_no = "";
    }
  } catch (e) {
    form.value.pipe_no = "";
    error.value = "Pipe segments could not be loaded for the selected measurement.";
  } finally {
    loadingSegments.value = false;
  }
}

async function selectMeasurement() {
  const measurement = options.value.measurements.find(x => x.name === form.value.pipe_measurement);
  if (!measurement) {
    for (const field of ["company", "project", "site", "zone", "village", "contractor_assignment", "pipe_no"]) form.value[field] = "";
    measurementSegments.value = [];
    return;
  }
  for (const field of ["company", "project", "site", "zone", "village", "contractor_assignment"]) {
    form.value[field] = measurement[field] || "";
  }
  if (isRaisoniReferenceEntry.value) await loadMeasurementSegments(false);
}
function itemChanged(row, field = "item_code") {
  const item = options.value.items.find(x => (x.item_code || x.name) === row[field]);
  if (!item) return;
  row.uom = item.stock_uom || row.uom;
  row.material_type = item.material_type || row.material_type;
  row.category = item.category || "";
  row.sub_category = item.sub_category || "";
  row.consumable_type = item.consumable_type || "";
  row.moc = item.moc || "";
  row.pressure_rating = item.pressure_rating || "";
  row.size = item.size || "";
  refreshRowStock(row, field);
}
function selectOptions(key, fallback = []) {
  const configured = options.value.select_options?.[key] || [];
  return configured.length ? configured : fallback;
}
function attributeValues(field, row, priorFields = []) {
  // values defined in Item Attributes are only offered while nothing narrows the list
  const configured = priorFields.every(key => !row[key]) ? [...(options.value.item_attributes?.[field] || []), ...(field === "material_type" ? selectOptions("material_type") : [])] : [];
  const itemValues = (options.value.items || [])
    .filter(item => priorFields.every(key => !row[key] || String(item[key] || "") === String(row[key])))
    .map(item => item[field])
    .filter(value => value !== null && value !== undefined && value !== "");
  return [...new Set([...configured, ...itemValues].map(String))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
}
function filteredItems(row) {
  return (options.value.items || []).filter(item => ["material_type", "category", "sub_category", "moc", "pressure_rating", "size"].every(key => !row[key] || String(item[key] || "") === String(row[key])));
}
const ITEM_CASCADE = ["material_type", "category", "moc", "sub_category", "pressure_rating", "size"];
function resetItemAfterAttribute(row, changedField = "") {
  row.item_code = ""; row.uom = ""; row.source_stock = 0; row.target_stock = 0;
  // a new Type makes the earlier Sub Category / MOC / Class / Size choices stale
  if (changedField === "material_type") ["category", "moc", "sub_category", "pressure_rating", "size"].forEach(field => { row[field] = ""; });
  else if (ITEM_CASCADE.indexOf(changedField) > 0) {
    // a later choice that is no longer one of the narrowed options (a Size after a new Sub Category, say) is cleared
    const start = ITEM_CASCADE.indexOf(changedField);
    ITEM_CASCADE.slice(start + 1).forEach((field, index) => {
      if (row[field] && !attributeValues(field, row, ITEM_CASCADE.slice(0, start + 1 + index)).includes(String(row[field]))) row[field] = "";
    });
  }
  autoPickItem(row);
}
// Once Type / Sub Category / MOC / Class / Size leave exactly one item, the Item fills in by itself.
function autoPickItem(row) {
  const matches = filteredItems(row);
  if (matches.length !== 1) return;
  row.item_code = matches[0].item_code || matches[0].name;
  itemChanged(row);
}
function executionItemsOfType(expectedType) {
  const normalized = String(expectedType || "").trim().toLowerCase();
  return (options.value.items || []).filter(item => String(item.material_type || "").trim().toLowerCase() === normalized);
}
function executionAttributeValues(expectedType, field, row, priorFields = []) {
  const values = executionItemsOfType(expectedType)
    .filter(item => priorFields.every(key => !row[key] || String(item[key] || "") === String(row[key])))
    .map(item => item[field])
    .filter(value => value !== null && value !== undefined && value !== "")
    .map(String);
  return [...new Set(values)].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
}
function filteredExecutionItems(expectedType, row) {
  return executionItemsOfType(expectedType).filter(item => ["category", "sub_category", "moc", "pressure_rating", "size"].every(key => !row[key] || String(item[key] || "") === String(row[key])));
}
function resetExecutionItemAfterAttribute(row, itemField, changedField) {
  // Fittings: MOC is picked first (client request); Pipe / Valve keep Sub Category first
  const fields = itemField === "item_code" ? ["moc", "category", "sub_category", "pressure_rating", "size"] : ["category", "moc", "sub_category", "pressure_rating", "size"];
  const changedIndex = fields.indexOf(changedField);
  fields.slice(changedIndex + 1).forEach(field => { row[field] = ""; });
  row[itemField] = "";
  row.uom = "";
  row.current_stock = 0;
  autoPickExecutionItem(row, itemField);
}
const executionItemTypes = { pipe_item: "Pipe", valve_item: "Valve", item_code: "Fitting" };
function autoPickExecutionItem(row, itemField) {
  const expectedType = executionItemTypes[itemField];
  const matches = expectedType ? filteredExecutionItems(expectedType, row) : [];
  if (matches.length !== 1) return;
  row[itemField] = matches[0].item_code || matches[0].name;
  itemChanged(row, itemField);
}
function stockWarehouses() {
  if (isTransfer.value) return [form.value.source_warehouse, form.value.target_warehouse];
  const assignment = (options.value.contractors || []).find(row => row.name === form.value.contractor_assignment);
  return [assignment?.contractor_warehouse || "", ""];
}
async function refreshRowStock(row, field = "item_code") {
  const itemCode = row[field];
  if (!itemCode) return;
  const [source, target] = stockWarehouses();
  try {
    row.source_stock = source ? await call("cmr_pipe_laying_master.api.entries.get_warehouse_stock", { item_code: itemCode, warehouse: source }) : 0;
    row.target_stock = target ? await call("cmr_pipe_laying_master.api.entries.get_warehouse_stock", { item_code: itemCode, warehouse: target }) : 0;
    if (!isTransfer.value) row.current_stock = row.source_stock;
  } catch (e) { row.source_stock = 0; row.target_stock = 0; row.current_stock = 0; }
}
function refreshAllStocks() {
  (form.value.items || []).forEach(row => refreshRowStock(row));
  (form.value.segments || []).forEach(row => refreshRowStock(row, "pipe_item"));
  (form.value.fittings || []).forEach(row => refreshRowStock(row));
  if (form.value.valve_item) refreshRowStock(form.value, "valve_item");
}

function selectAttachment(field, label) {
  if (!window.frappe?.ui?.FileUploader) { error.value = "Attachment uploader is unavailable. Please refresh and try again."; return; }
  new window.frappe.ui.FileUploader({ allow_multiple: false, is_private: 1, on_success(file) { form.value[field] = file.file_url; window.frappe.show_alert({ message: `${label} attached`, indicator: "green" }, 5); } });
}
function attachmentFileName(path, fallback) {
  if (!path) return `No ${fallback.toLowerCase()} attached`;
  const value = String(path).split("?")[0].split("/").pop() || fallback;
  try { return decodeURIComponent(value); } catch (e) { return value; }
}
function addBreakup() {
  if (!breakupItems.value.length) {
    error.value = "Please select a Pipe item in Material Items first to use the Pipe / Roll breakup.";
    return;
  }
  error.value = "";
  const row = blankBreakup();
  if (breakupItems.value.length === 1) row.item_code = breakupItems.value[0].item_code;
  form.value.quantity_breakup.push(row);
}
function recalculateBreakup(row) { row.total_length = roundedMeasurement(measurementNumber(row.nos) * measurementNumber(row.length)); }
function captureRowGps(row) {
  if (!navigator.geolocation) { error.value = "GPS location is unavailable in this browser or device."; return; }
  navigator.geolocation.getCurrentPosition(position => { row.gps_latitude = Number(position.coords.latitude.toFixed(6)); row.gps_longitude = Number(position.coords.longitude.toFixed(6)); window.frappe.show_alert({ message: "Fitting GPS captured", indicator: "green" }, 5); }, () => { error.value = "Fitting GPS could not be captured. Check location permission."; }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 });
}
function openMaster(pageKey) { emit("create-master", pageKey); }
// Receipt Source dropdown. Client Handover: no supplier, PO, invoice or rate (the server drops them too); picking Purchase again brings the usual fields back
function receiptSourceChanged() {
  if (form.value.receipt_source === "Client Handover") (form.value.items || []).forEach(row => { row.rate = 0; row.purchase_order = ""; row.purchase_order_item = ""; });
}
function addRow(table, factory) { form.value[table].push(factory()); }
function removeRow(table, index) { if (form.value[table].length > 1 || ["fittings", "quantity_breakup"].includes(table)) form.value[table].splice(index, 1); }

// Mobile-only (<620px): child table rows are edited one at a time in a popup sheet
// instead of an inline stacked-card table row, then shown as a compact summary card.
const isMobileView = ref(typeof window !== "undefined" && window.innerWidth < 620);
function syncMobileView() { isMobileView.value = window.innerWidth < 620; }
onMounted(() => window.addEventListener("resize", syncMobileView));
onBeforeUnmount(() => window.removeEventListener("resize", syncMobileView));
const mobileSheet = ref(null);
const mobileRow = computed(() => mobileSheet.value ? form.value[mobileSheet.value.table]?.[mobileSheet.value.index] : null);
function openMobileSheet(table, index) { mobileSheet.value = { table, index }; }
function closeMobileSheet() { mobileSheet.value = null; }
function addMobileRow(table, factory) { addRow(table, factory); openMobileSheet(table, form.value[table].length - 1); }
function addMobileBreakup() {
  const before = form.value.quantity_breakup.length;
  addBreakup();
  if (form.value.quantity_breakup.length > before) openMobileSheet("quantity_breakup", form.value.quantity_breakup.length - 1);
}
function removeMobileRow() {
  if (!mobileSheet.value) return;
  removeRow(mobileSheet.value.table, mobileSheet.value.index);
  closeMobileSheet();
}
function cardTitle(table, row) {
  if (table === "items" || table === "quantity_breakup") return row.item_code || "Select item";
  if (table === "segments") return row.pipe_no || "New segment";
  if (table === "excavation_details") return row.excavation_type || "Excavation";
  if (table === "refill_details") return row.material_type || "Refill";
  if (table === "fittings") return row.item_code || "Select item";
  return "";
}
function cardMeta(table, row) {
  if (table === "items" || table === "fittings") return [row.moc, row.pressure_rating, row.size].filter(Boolean).join(" · ");
  if (table === "segments") return [row.pipe_item, row.size].filter(Boolean).join(" · ");
  if (table === "quantity_breakup") return `${row.nos || 0} × ${row.length || 0} m`;
  return "";
}
function cardValue(table, row) {
  if (table === "items") return `${row.qty || 0} ${row.uom || ""}`.trim();
  if (table === "fittings") return `${row.quantity || 0} ${row.uom || ""}`.trim();
  if (table === "segments") return `${Number(row.actual_length || 0).toFixed(3)} m`;
  if (table === "excavation_details") return `${Number(row.actual_depth || 0).toFixed(3)} m depth`;
  if (table === "refill_details") return `${Number(row.quantity || 0).toFixed(3)} m³`;
  if (table === "quantity_breakup") return `${Number(row.total_length || 0).toFixed(3)} m`;
  return "";
}
const mobileSheetTitle = computed(() => {
  const labels = { items: "Material Item", quantity_breakup: "Pipe / Roll", segments: "Pipe Segment", excavation_details: "Excavation", refill_details: "Refill", fittings: "Fitting" };
  return mobileSheet.value ? labels[mobileSheet.value.table] || "" : "";
});
function amount(row) { return (Number(row.qty) || 0) * (Number(row.rate) || 0); }
function measurementNumber(value) { const number = Number(value); return Number.isFinite(number) ? number : 0; }
function roundedMeasurement(value) { return Math.round((measurementNumber(value) + Number.EPSILON) * 1000) / 1000; }
function measurementTotal(rows, field) { return roundedMeasurement((rows || []).reduce((total, row) => total + measurementNumber(row[field]), 0)); }
function validDimensions(values) { return values.every(value => Number.isFinite(Number(value)) && Number(value) >= 0); }
function recalculateSegment(row) {
  if (!validDimensions([row.chainage_from, row.chainage_to])) { row.chainage_length = 0; return; }
  row.chainage_length = roundedMeasurement(Math.abs(Number(row.chainage_to) - Number(row.chainage_from)));
}
function recalculateExcavation(row) {
  if (!validDimensions([row.length, row.width, row.calculated_depth, row.actual_depth])) { row.calculated_qty = 0; row.actual_qty = 0; return; }
  row.calculated_qty = roundedMeasurement(Number(row.length) * Number(row.width) * Number(row.calculated_depth));
  row.actual_qty = roundedMeasurement(Number(row.length) * Number(row.width) * Number(row.actual_depth));
}
function recalculateRefill(row) {
  if (!validDimensions([row.length, row.width, row.depth])) { row.quantity = 0; return; }
  row.quantity = roundedMeasurement(Number(row.length) * Number(row.width) * Number(row.depth));
}
function recalculatePipeForm() {
  if (props.pageKey !== "pipe-laying" || !props.hierarchyEnabled) return;
  syncDerivedDimensions();
  (form.value.segments || []).forEach(recalculateSegment);
  (form.value.excavation_details || []).forEach(recalculateExcavation);
  (form.value.refill_details || []).forEach(recalculateRefill);
}
function displayDoctype(value) { return String(value || "").replace(/^CMR\s+/, ""); }
function captureGps() {
  gpsMessage.value = "";
  gpsMessageType.value = "";
  if (!navigator.geolocation) {
    gpsMessage.value = "GPS location is unavailable in this browser or device.";
    gpsMessageType.value = "error";
    return;
  }

  gpsCapturing.value = true;
  navigator.geolocation.getCurrentPosition(
    position => {
      form.value.gps_latitude = Number(position.coords.latitude.toFixed(6));
      form.value.gps_longitude = Number(position.coords.longitude.toFixed(6));
      form.value.gps_accuracy = gpsAccuracy.value = Number.isFinite(position.coords.accuracy)
        ? Number(position.coords.accuracy.toFixed(2))
        : null;
      gpsMessage.value = "GPS location captured successfully.";
      gpsMessageType.value = "success";
      gpsCapturing.value = false;
    },
    locationError => {
      const messages = {
        1: "Location permission was denied. Please allow location access and try again.",
        2: "GPS location is currently unavailable. Please try again.",
        3: "GPS request timed out. Please try again.",
      };
      gpsMessage.value = messages[locationError.code] || "GPS location could not be captured.";
      gpsMessageType.value = "error";
      gpsCapturing.value = false;
    },
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
  );
}
// Material Inward: where the pipes were unloaded. Taken from this device only when the button is clicked; optional.
function captureUnloadingLocation() {
  unloadingMessage.value = "";
  unloadingMessageType.value = "";
  const fail = text => { unloadingMessage.value = text; unloadingMessageType.value = "error"; unloadingCapturing.value = false; };
  if (window.isSecureContext === false) return fail("Location works only on a secure (https) page. Open the portal from its https address.");
  if (!navigator.geolocation) return fail("GPS location is unavailable in this browser or device.");
  unloadingCapturing.value = true;
  navigator.geolocation.getCurrentPosition(
    position => {
      form.value.unloading_latitude = Number(position.coords.latitude.toFixed(6));
      form.value.unloading_longitude = Number(position.coords.longitude.toFixed(6));
      form.value.unloading_accuracy = Number.isFinite(position.coords.accuracy) ? Number(position.coords.accuracy.toFixed(2)) : null;
      unloadingMessage.value = "Unloading location captured.";
      unloadingMessageType.value = "success";
      unloadingCapturing.value = false;
    },
    locationError => fail({
      1: "Location permission was denied. Please allow location access and try again.",
      2: "GPS location is currently unavailable. Please try again.",
      3: "GPS request timed out. Please try again.",
    }[locationError.code] || "GPS location could not be captured."),
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
  );
}
function clearUnloadingLocation() {
  form.value.unloading_latitude = null;
  form.value.unloading_longitude = null;
  form.value.unloading_accuracy = null;
  unloadingMessage.value = "";
  unloadingMessageType.value = "";
}
// The coordinates can also be typed. Accuracy only describes a GPS reading, so it goes away as soon as the numbers are changed by hand.
function unloadingTyped() {
  form.value.unloading_accuracy = null;
  unloadingMessage.value = "";
  unloadingMessageType.value = "";
}
// Pasting "23.179301, 75.784912" (what Google Maps copies) into either box fills both
function pasteUnloadingLocation(event) {
  const text = (event.clipboardData?.getData("text") || "").replace(/[()°]/g, " ").trim();
  const match = text.match(/^(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)$/);
  if (!match) return;
  const latitude = Number(match[1]);
  const longitude = Number(match[2]);
  if (Math.abs(latitude) > 90 || Math.abs(longitude) > 180) return;
  event.preventDefault();
  form.value.unloading_latitude = latitude;
  form.value.unloading_longitude = longitude;
  unloadingTyped();
  unloadingMessage.value = "Latitude and Longitude filled from the pasted text.";
  unloadingMessageType.value = "success";
}
function unloadingProblem() {
  if (!showUnloadingLocation.value) return "";
  const filled = [form.value.unloading_latitude, form.value.unloading_longitude].map(unloadingFilled);
  if (!filled[0] && !filled[1]) return "";
  if (filled[0] !== filled[1]) return "Unloading Location needs both Latitude and Longitude. Fill both, or clear the location.";
  const latitude = Number(form.value.unloading_latitude);
  const longitude = Number(form.value.unloading_longitude);
  if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90) return "Unloading Latitude must be a number between -90 and 90.";
  if (!Number.isFinite(longitude) || longitude < -180 || longitude > 180) return "Unloading Longitude must be a number between -180 and 180.";
  return "";
}
// Unloading location of ONE item row (pipes of one receipt can be unloaded at different spots)
const rowLocBusy = ref(null);
const rowLocNote = ref({ row: null, text: "", type: "" });
const rowHasLocation = row => [row.unloading_latitude, row.unloading_longitude].every(value => unloadingFilled(value) && Number.isFinite(Number(value)));
const rowHasAnyLocation = row => [row.unloading_latitude, row.unloading_longitude, row.unloading_accuracy].some(unloadingFilled);
const rowMapUrl = row => rowHasLocation(row) ? `https://www.google.com/maps?q=${row.unloading_latitude},${row.unloading_longitude}` : "";
const rowNote = row => (rowLocNote.value.row === row ? rowLocNote.value : { text: "", type: "" });
function captureRowLocation(row) {
  const fail = text => { rowLocNote.value = { row, text, type: "error" }; rowLocBusy.value = null; };
  rowLocNote.value = { row, text: "", type: "" };
  if (window.isSecureContext === false) return fail("Location works only on a secure (https) page. Open the portal from its https address.");
  if (!navigator.geolocation) return fail("GPS location is unavailable in this browser or device.");
  rowLocBusy.value = row;
  navigator.geolocation.getCurrentPosition(
    position => {
      row.unloading_latitude = Number(position.coords.latitude.toFixed(6));
      row.unloading_longitude = Number(position.coords.longitude.toFixed(6));
      row.unloading_accuracy = Number.isFinite(position.coords.accuracy) ? Number(position.coords.accuracy.toFixed(2)) : null;
      rowLocNote.value = { row, text: "Location captured for this item.", type: "success" };
      rowLocBusy.value = null;
    },
    locationError => fail({
      1: "Location permission was denied. Please allow location access and try again.",
      2: "GPS location is currently unavailable. Please try again.",
      3: "GPS request timed out. Please try again.",
    }[locationError.code] || "GPS location could not be captured."),
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
  );
}
function clearRowLocation(row) { row.unloading_latitude = null; row.unloading_longitude = null; row.unloading_accuracy = null; rowLocNote.value = { row: null, text: "", type: "" }; }
function rowLocationTyped(row) { row.unloading_accuracy = null; }
function copyHeaderLocationToRow(row) {
  if (!hasUnloadingLocation.value) return;
  row.unloading_latitude = Number(form.value.unloading_latitude);
  row.unloading_longitude = Number(form.value.unloading_longitude);
  row.unloading_accuracy = unloadingFilled(form.value.unloading_accuracy) ? Number(form.value.unloading_accuracy) : null;
}
function rowLocationProblem() {
  if (!showUnloadingLocation.value) return "";
  for (const [index, row] of (form.value.items || []).entries()) {
    const filled = [row.unloading_latitude, row.unloading_longitude].map(unloadingFilled);
    if (!filled[0] && !filled[1]) continue;
    if (filled[0] !== filled[1]) return `Item ${index + 1}: Unloading Location needs both Latitude and Longitude. Fill both, or clear the location.`;
    const latitude = Number(row.unloading_latitude), longitude = Number(row.unloading_longitude);
    if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90) return `Item ${index + 1}: Latitude must be a number between -90 and 90.`;
    if (!Number.isFinite(longitude) || longitude < -180 || longitude > 180) return `Item ${index + 1}: Longitude must be a number between -180 and 180.`;
  }
  return "";
}
function hasRestorationGps(target) {
  const latitude = form.value[`gps_latitude_${target}`];
  const longitude = form.value[`gps_longitude_${target}`];
  return latitude !== null && latitude !== "" && latitude !== undefined && longitude !== null && longitude !== "" && longitude !== undefined;
}
function restorationGpsButtonLabel(target) { return hasRestorationGps(target) ? `Refresh ${target === "from" ? "From" : "To"} Location` : `Capture ${target === "from" ? "From" : "To"} Location`; }
function captureRestorationGps(target) {
  gpsMessage.value = "";
  gpsMessageType.value = "";
  if (!navigator.geolocation) {
    gpsMessage.value = "GPS location is unavailable in this browser or device.";
    gpsMessageType.value = "error";
    return;
  }

  restorationGpsTarget.value = target;
  navigator.geolocation.getCurrentPosition(
    position => {
      form.value[`gps_latitude_${target}`] = Number(position.coords.latitude.toFixed(6));
      form.value[`gps_longitude_${target}`] = Number(position.coords.longitude.toFixed(6));
      gpsMessage.value = `${target === "from" ? "From" : "To"} GPS location captured successfully.`;
      gpsMessageType.value = "success";
      restorationGpsTarget.value = "";
    },
    locationError => {
      const messages = {
        1: "Location permission was denied. Please allow location access and try again.",
        2: "GPS location is currently unavailable. Please try again.",
        3: "GPS request timed out. Please try again.",
      };
      gpsMessage.value = messages[locationError.code] || "GPS location could not be captured.";
      gpsMessageType.value = "error";
      restorationGpsTarget.value = "";
    },
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
  );
}
function keepNonNegative(field) { if (Number(form.value[field]) < 0) form.value[field] = 0; }
function digitsOnly(field) { form.value[field] = (form.value[field] || "").replace(/\D/g, ""); }
function concreteQtyNumber(grade) { return roundedMeasurement((Number(form.value[`${grade}_length`]) || 0) * (Number(form.value.pipe_width) || 0) * (Number(form.value[`${grade}_depth`]) || 0)); }
function concreteQty(grade) { return concreteQtyNumber(grade).toFixed(3); }
function validateRestorationForm() {
  if (!isRaisoniRestoration.value) return true;
  const dimensionFields = ["pipe_length", "pipe_width", "dismantling_length", "dismantling_depth", "m15_length", "m15_depth", "m20_length", "m20_depth", "m30_length", "m30_depth"];
  if (!validDimensions(dimensionFields.map(field => form.value[field]))) {
    error.value = "Restoration dimensions must be numeric and cannot be negative.";
    return false;
  }
  if (Number(form.value.pipe_length) <= 0 || Number(form.value.pipe_width) <= 0) {
    error.value = "Restoration Length and Width must be greater than zero.";
    return false;
  }
  if (Number(form.value.dismantling_length) > Number(form.value.pipe_length)) {
    error.value = "Dismantling Length cannot exceed Restoration Length.";
    return false;
  }
  for (const grade of ["m15", "m20", "m30"]) {
    if (Number(form.value[`${grade}_length`]) > Number(form.value.pipe_length)) {
      error.value = `${grade.toUpperCase()} Length cannot exceed Restoration Length.`;
      return false;
    }
  }
  return true;
}
function confirmAction(message) {
  return new Promise(resolve => {
    if (window.frappe?.confirm) window.frappe.confirm(message, () => resolve(true), () => resolve(false));
    else resolve(window.confirm(message));
  });
}
function printDocument() {
  if (!documentInfo.value) return;
  const query = new URLSearchParams({ doctype: documentInfo.value.doctype, name: activeRecordName.value, format: "Standard", no_letterhead: "0", trigger_print: "1" });
  window.open(`/printview?${query.toString()}`, "_blank", "noopener");
}
function deleteMessage() {
  const info = documentInfo.value;
  if (info?.docstatus !== 2) return "Delete this Draft document permanently?";
  const copies = info.amended_copies || [];
  return "Delete this Cancelled document permanently?" + (copies.length ? ` Its amended copy ${copies.join(", ")} stays; only the link to this document is removed.` : "");
}
async function runAction(action) {
  const prompts = { delete: deleteMessage(), cancel: "Cancel this Submitted document? This will reverse its ERP effects.", close: "Close this Purchase Receipt?", reopen: "Reopen this Purchase Receipt?" };
  if (prompts[action] && !await confirmAction(prompts[action])) return;
  saving.value = true; error.value = ""; success.value = null;
  try {
    const result = await call("cmr_pipe_laying_master.api.entries.run_entry_action", { entry_type: props.pageKey, record_name: activeRecordName.value, action });
    if (result.deleted) {
      window.frappe.show_alert({ message: `${result.name} deleted`, indicator: "green" }, 6);
      emit("saved", result);
      return;
    }
    if (["amend", "duplicate"].includes(action)) activeRecordName.value = result.name;
    await loadDocument();
    window.frappe.show_alert({ message: `${activeRecordName.value} ${action} completed`, indicator: "green" }, 6);
  } catch (e) { error.value = `Document action '${action}' could not be completed. Please check ERP status, links and permissions.`; }
  finally { saving.value = false; }
}

async function save(action) {
  error.value = ""; success.value = null;
  if (action === "submit" && isRaisoniValve.value && !hasGpsLocation.value) {
    error.value = "Please capture GPS location before submitting.";
    return;
  }
  if (!validateRestorationForm()) return;
  const locationProblem = unloadingProblem() || rowLocationProblem();
  if (locationProblem) { error.value = locationProblem; return; }
  saving.value = true;
  try {
    recalculatePipeForm();
    if (isRaisoniRestoration.value) {
      form.value.dismantling_quantity = dismantlingQuantity.value;
      form.value.total_concrete_quantity = totalConcreteQuantity.value;
      for (const grade of ["m15", "m20", "m30"]) form.value[`${grade}_quantity`] = concreteQtyNumber(grade);
    }
    if (isRaisoniValve.value) form.value.total_fitting_qty = totalFittingQty.value;
    success.value = await call("cmr_pipe_laying_master.api.entries.save_entry", { entry_type: props.pageKey, payload: JSON.stringify(form.value), action, record_name: activeRecordName.value });
    window.frappe.show_alert({ message: `${success.value.name} ${isEditing.value ? "updated" : "saved"} successfully`, indicator: "green" }, 7);
    emit("saved", success.value);
  } catch (e) {
    error.value = "Entry could not be saved. Please check required fields, stock, linked documents and permissions.";
  } finally { saving.value = false; }
}

resetForm();
activeRecordName.value = props.recordName || "";
onMounted(loadOptions);
</script>
<template>
  <section class="cmr-modern-form" :class="{ 'cmr-with-side': activeRecordName }">
    <div class="cmr-form-toolbar">
      <div>
        <button class="cmr-back-link" type="button" @click="emit('close')">← Back</button>
        <h2>{{ formHeading }}</h2>
        <p class="cmr-backend-document-label"><b v-if="activeRecordName">{{ activeRecordName }}</b><span v-if="activeRecordName"> • </span>Portal entry - ERPNext backend document</p>
      </div>
      <div class="cmr-form-actions">
        <template v-if="!documentInfo || documentInfo.docstatus === 0">
          <button v-if="documentInfo?.can_delete" class="cmr-button danger" type="button" :disabled="saving" @click="runAction('delete')">Delete</button>
          <button v-if="!documentInfo || documentInfo.can_write" class="cmr-button" type="button" :disabled="saving" @click="save('draft')">Save Draft</button>
          <button v-if="!documentInfo || documentInfo.can_submit" class="cmr-button primary" type="button" :disabled="saving" @click="save('submit')">{{ saving ? 'Saving…' : isEditing ? 'Update & Submit' : submitLabel }}</button>
        </template>
        <template v-else>
          <button v-if="pageKey === 'material-inward' && documentInfo.doctype === 'Purchase Receipt' && documentInfo.docstatus === 1 && !documentInfo.is_return && documentInfo.can_create && purchaseReturns?.available_qty > 0" class="cmr-button primary" type="button" :disabled="saving" @click="emit('return-material', activeRecordName)">Return Material</button>
          <button class="cmr-button" type="button" :disabled="saving" @click="printDocument">Print</button>
          <button v-if="documentInfo.can_create" class="cmr-button" type="button" :disabled="saving" @click="runAction('duplicate')">Duplicate</button>
          <button v-if="documentInfo.doctype === 'Purchase Receipt' && documentInfo.docstatus === 1 && documentInfo.can_submit && documentInfo.status !== 'Closed'" class="cmr-button" type="button" :disabled="saving" @click="runAction('close')">Close</button>
          <button v-if="documentInfo.doctype === 'Purchase Receipt' && documentInfo.docstatus === 1 && documentInfo.can_submit && documentInfo.status === 'Closed'" class="cmr-button" type="button" :disabled="saving" @click="runAction('reopen')">Reopen</button>
          <button v-if="documentInfo.docstatus === 1 && documentInfo.can_cancel" class="cmr-button danger" type="button" :disabled="saving" @click="runAction('cancel')">Cancel</button>
          <button v-if="documentInfo.docstatus === 2 && documentInfo.can_delete" class="cmr-button danger" type="button" :disabled="saving" @click="runAction('delete')">Delete</button>
          <button v-if="documentInfo.docstatus === 2 && documentInfo.can_create" class="cmr-button primary" type="button" :disabled="saving" @click="runAction('amend')">Amend</button>
        </template>
      </div>
    </div>
    <div class="cmr-form-layout"><div class="cmr-form-main">
    <div v-if="form.material_request" class="cmr-native-note"><span>↳</span><div>Against Material Request <b>{{ form.material_request }}</b>. Quantities cannot go above what the request still needs.</div></div>
    <div v-if="documentInfo" class="cmr-document-state">
      <div><b>{{ documentInfo.name }}</b><small>{{ displayDoctype(documentInfo.doctype) }} • Last updated {{ documentInfo.modified }}</small></div>
      <span class="cmr-status-pill" :class="`status-${documentInfo.docstatus}`">{{ statusLabel }}</span>
      <p v-if="isReadOnly">Submitted and Cancelled documents are read-only, exactly like ERPNext. Use the available lifecycle actions above.</p>
    </div>
    <div v-if="pageKey === 'material-inward' && documentInfo && !documentInfo.is_return && purchaseReturns" class="cmr-return-summary">
      <div><span>Supplier Return Status</span><b>{{ purchaseReturns.status }}</b></div>
      <div><span>Returned Qty</span><b>{{ Number(purchaseReturns.returned_qty || 0).toFixed(3) }}</b></div>
      <div><span>Available Qty</span><b>{{ Number(purchaseReturns.available_qty || 0).toFixed(3) }}</b></div>
      <div v-if="purchaseReturns.returns?.length" class="cmr-return-links"><span>Purchase Returns</span><button v-for="row in purchaseReturns.returns" :key="row.name" type="button" @click="emit('edit-return', row.name)">{{ row.name }} · {{ row.docstatus === 0 ? 'Draft' : row.docstatus === 1 ? 'Submitted' : 'Cancelled' }}</button></div>
    </div>
    <div v-if="loading" class="cmr-form-message">Loading form data…</div>
    <div v-if="error" class="cmr-form-message error">{{ error }}</div>
    <div v-if="success" class="cmr-form-message success cmr-document-result"><b>{{ success.name }}</b> backend {{ displayDoctype(success.doctype) }} me successfully save hua. <button type="button" @click="resetForm">Create another</button></div>

    <fieldset v-if="!loading" class="cmr-document-fields" :disabled="isReadOnly">

      <div class="cmr-form-section">
        <div class="cmr-section-title"><span>1</span><div><b>{{ isMaterial ? 'Document Details' : 'Work Information' }}</b><small>Basic reference and project information</small></div></div>
        <div class="cmr-form-grid">
          <label v-if="showReceiptSource"><span>Receipt Source</span><select v-model="form.receipt_source" @change="receiptSourceChanged"><option value="Purchase">Purchase</option><option value="Client Handover">Client Handover</option></select></label>
          <label v-if="isRaisoniReferenceEntry"><span>Pipe Measurement *</span><SearchSelect v-model="form.pipe_measurement" :options="filteredMeasurements" secondary-key="project" placeholder="Search submitted measurement..." @change="selectMeasurement" /></label>
          <label><span>Date *</span><input v-model="form[isMaterial ? 'posting_date' : pageKey === 'pipe-laying' ? 'laying_date' : pageKey === 'valves' ? 'installation_date' : 'restoration_date']" type="date" /></label>
          <label><span>Company *</span><SearchSelect v-model="form.company" :options="options.companies" :disabled="true" placeholder="Search company…" /></label>
          <label v-if="isHandover"><span>Received From</span><input :value="options.handover?.party || 'Client Handover'" readonly /></label>
          <label v-if="pageKey === 'material-inward' && !isHandover"><span>Supplier *</span><SearchSelect v-model="form.supplier" :options="options.suppliers" label-key="supplier_name" placeholder="Search supplier…" create-label="Create a new Supplier" @create="openMaster('master-supplier')" /></label>
          <label><span>Project *</span><SearchSelect v-model="form.project" :options="options.projects" :disabled="isRaisoniReferenceEntry" label-key="project_name" placeholder="Search project…" :create-label="projectRestricted ? '' : 'Create a new Project'" @change="projectChanged" @create="openMaster('master-project')" /></label>
          <label><span>Site</span><SearchSelect v-model="form.site" :options="filteredSites" :disabled="isRaisoniReferenceEntry" label-key="site_name" secondary-key="project" placeholder="Search site..." create-label="Create a new Site" @change="selectSite" @create="openMaster('master-site')" /></label>

          <template v-if="pageKey === 'material-inward'">
            <label><span>Receiving Store *</span><SearchSelect v-model="form.warehouse" :options="filteredReceivingStores" label-key="warehouse_name" placeholder="Search store…" /></label>
            <label><span>MRN / GRN No</span><input v-model="form.mrn_no" placeholder="MRN reference" /></label>
            <label v-if="isHandover"><span>Handover / Joint Measurement Ref No</span><input v-model="form.handover_ref" placeholder="Memo or joint measurement no." /></label>
            <label v-if="!isHandover"><span>Supplier Delivery Note</span><input v-model="form.supplier_delivery_note" /></label>
            <label v-if="!isHandover"><span>PO Number</span><input v-model="form.po_number" placeholder="Enter PO number…" /></label>
          </template>
          <template v-if="isTransfer">
            <label><span>Contractor Assignment *</span><SearchSelect v-model="form.contractor_assignment" :options="filteredContractors" label-key="contractor" secondary-key="name" placeholder="Search contractor…" create-label="Create a new Contractor Assignment" @change="selectContractor" @create="openMaster('master-contractor')" /></label>
            <label><span>From Store *</span><SearchSelect v-model="form.source_warehouse" :options="filteredWarehouses" label-key="warehouse_name" placeholder="Search source store…" /></label>
            <label><span>To Store *</span><SearchSelect v-model="form.target_warehouse" :options="filteredTargetWarehouses" label-key="warehouse_name" placeholder="Search destination store…" /></label>
            <label><span>Receiver / Handed Over To</span><SearchSelect v-model="form.receiver" :options="options.users" label-key="full_name" placeholder="Search receiver…" /></label>
          </template>
          <template v-if="pageKey === 'pipe-laying'">
            <template v-if="hierarchyEnabled">
              <label><span>Work Type *</span><select v-model="form.type_of_work" @change="workTypeChanged"><option v-for="value in selectOptions('type_of_work', ['Raw Water Pipeline','Clear Water Pipeline','Distribution Network','HSC Connection'])" :key="value">{{ value }}</option></select></label>
              <label v-if="usePipeMaster"><span>Pipeline Zone *</span><SearchSelect v-model="form.pipeline_zone" :options="pipelineZoneOptions" label-key="name" secondary-key="count" placeholder="Select pipeline zone..." @change="pipelineZoneChanged" /></label><label v-if="!usePipeMaster"><span>Zone *</span><SearchSelect v-model="form.zone" :options="filteredZones" label-key="zone_name" secondary-key="site" placeholder="Search zone..." create-label="Create a new Zone" @change="zoneChanged" @create="openMaster('master-zone')" /></label><label><span>Village *</span><SearchSelect v-model="form.village" :options="filteredVillages" label-key="village_name" secondary-key="zone" placeholder="Search village..." :create-label="usePipeMaster ? '' : 'Create a new Village'" @change="pipeVillagePicked" @create="openMaster('master-village')" /></label><label><span>Block Name</span><SearchSelect v-model="form.block_name" :options="blockOptions" label-key="name" placeholder="Select block..." /></label>
            </template>
            <template v-else><label><span>Zone *</span><input v-model="form.zone" /></label><label><span>Village *</span><input v-model="form.village" /></label></template>
            <label v-if="!hierarchyEnabled"><span>Work Type *</span><select v-model="form.type_of_work"><option v-for="value in selectOptions('type_of_work', ['Raw Water Pipeline','Clear Water Pipeline','Distribution Network','HSC Connection'])" :key="value">{{ value }}</option></select></label>
            <label><span>Laying Mode</span><select v-model="form.laying_mode"><option v-for="value in selectOptions('laying_mode', ['Single','Multiple'])" :key="value">{{ value }}</option></select></label>
            <label><span>Trench Method</span><select v-model="form.trench_method"><option v-for="value in selectOptions('trench_method', ['Open Trench','Trenchless','Above Ground','Other'])" :key="value">{{ value }}</option></select></label>
            <label><span>Section Incharge *</span><SearchSelect v-model="form.section_incharge" :options="options.users" label-key="full_name" placeholder="Search site incharge…" /></label>
            <label><span>Contractor Assignment *</span><SearchSelect v-model="form.contractor_assignment" :options="filteredContractors" label-key="contractor" secondary-key="name" placeholder="Search contractor…" create-label="Create a new Contractor Assignment" @change="selectContractor" @create="openMaster('master-contractor')" /></label>
            <label><span>Checked By</span><SearchSelect v-model="form.checked_by" :options="options.users" label-key="full_name" placeholder="Search user…" /></label>
            <label><span>Approved By</span><SearchSelect v-model="form.approved_by" :options="options.users" label-key="full_name" placeholder="Search user…" /></label>
            <label><span>Standard Width</span><select v-model="form.standard_width" @change="applyStandardWidth"><option value="">Manual</option><option v-for="value in STANDARD_WIDTHS" :key="value">{{ value }}</option></select></label>
            <label><span>Trench Width (m) *</span><input v-model.number="form.pipe_width" type="number" :min="hierarchyEnabled ? 0.001 : null" step="0.001" @input="keepNonNegative('pipe_width')" /></label>
          </template>
          <template v-if="pageKey === 'valves' || pageKey === 'restoration'">
            <template v-if="isRaisoniReferenceEntry">
              <label><span>Zone *</span><SearchSelect v-model="form.zone" :options="options.zones" label-key="zone_name" secondary-key="site" disabled /></label>
              <label><span>Village *</span><SearchSelect v-model="form.village" :options="options.villages" label-key="village_name" secondary-key="zone" disabled /></label>
              <label><span>Pipe No / Segment *</span><SearchSelect v-model="form.pipe_no" :options="measurementSegments" value-key="pipe_no" label-key="pipe_no" secondary-key="pipe_item" :placeholder="loadingSegments ? 'Loading segments...' : 'Search measurement segment...'" :disabled="!form.pipe_measurement || loadingSegments" /></label>
              <label><span>Contractor Assignment *</span><SearchSelect v-model="form.contractor_assignment" :options="filteredContractors" label-key="contractor" secondary-key="name" disabled /></label>
            </template>
            <template v-else>
              <template v-if="hierarchyEnabled">
                <label><span>Zone *</span><SearchSelect v-model="form.zone" :options="filteredZones" label-key="zone_name" secondary-key="site" placeholder="Search zone..." create-label="Create a new Zone" @change="zoneChanged" @create="openMaster('master-zone')" /></label>
                <label><span>Village *</span><SearchSelect v-model="form.village" :options="filteredVillages" label-key="village_name" secondary-key="zone" placeholder="Search village..." create-label="Create a new Village" @change="villageChanged" @create="openMaster('master-village')" /></label>
              </template>
              <template v-else><label><span>Zone *</span><input v-model="form.zone" /></label><label><span>Village *</span><input v-model="form.village" /></label></template>
              <label><span>Pipe Measurement *</span><SearchSelect v-model="form.pipe_measurement" :options="filteredMeasurements" secondary-key="project" placeholder="Search submitted measurement…" @change="selectMeasurement" /></label>
              <label><span>Pipe No *</span><input v-model="form.pipe_no" placeholder="Pipe/segment number" /></label>
              <label><span>Contractor Assignment *</span><SearchSelect v-model="form.contractor_assignment" :options="filteredContractors" label-key="contractor" secondary-key="name" placeholder="Search contractor…" create-label="Create a new Contractor Assignment" @change="selectContractor" @create="openMaster('master-contractor')" /></label>
            </template>
          </template>
        </div>
        <div v-if="showUnloadingLocation" class="cmr-gps-panel cmr-unloading-panel">
          <div class="cmr-gps-header">
            <div><b>Unloading Location</b><small>Where the pipes were unloaded. Use the button to take it from this device, or type the Latitude and Longitude yourself.</small></div>
            <div class="cmr-unloading-actions">
              <button v-if="!isReadOnly" class="cmr-button primary" type="button" :disabled="unloadingCapturing" @click="captureUnloadingLocation">{{ unloadingCapturing ? 'Capturing…' : hasUnloadingLocation ? 'Refresh Location' : 'Capture Unloading Location' }}</button>
              <button v-if="!isReadOnly && hasAnyUnloadingValue" class="cmr-button" type="button" :disabled="unloadingCapturing" @click="clearUnloadingLocation">Clear</button>
            </div>
          </div>
          <div class="cmr-form-grid">
            <label><span>Latitude</span><input v-model.number="form.unloading_latitude" type="number" step="0.000001" min="-90" max="90" inputmode="decimal" placeholder="e.g. 23.179301" @input="unloadingTyped" @paste="pasteUnloadingLocation" /></label>
            <label><span>Longitude</span><input v-model.number="form.unloading_longitude" type="number" step="0.000001" min="-180" max="180" inputmode="decimal" placeholder="e.g. 75.784912" @input="unloadingTyped" @paste="pasteUnloadingLocation" /></label>
            <label><span>Accuracy (m)</span><input :value="form.unloading_accuracy ?? ''" placeholder="only from GPS" readonly /></label>
          </div>
          <p v-if="unloadingMessage" class="cmr-gps-message" :class="unloadingMessageType">{{ unloadingMessage }}</p>
          <a v-if="hasUnloadingLocation" class="cmr-map-link" :href="unloadingMapUrl" target="_blank" rel="noopener noreferrer">Open in Google Maps ↗</a>
          <p v-else class="cmr-gps-help">Optional. Capture it while standing where the pipes are unloaded, or type the coordinates (you can paste "23.179301, 75.784912" copied from Google Maps).</p>
        </div>
      </div>

      <div v-if="isHandover" class="cmr-form-section">
        <div class="cmr-section-title"><span>2</span><div><b>Handover Details</b><small>Joint measurement / handover paper (optional)</small></div></div>
        <div class="cmr-form-grid">
          <div class="cmr-attachment-field">
            <span>Attachments</span>
            <div class="cmr-attachment-actions cmr-attachment-single">
              <div class="cmr-attachment-item">
                <div class="cmr-attachment-copy">
                  <b>Handover / Joint Measurement Document</b>
                  <a v-if="form.handover_attachment" :href="form.handover_attachment" target="_blank" rel="noopener noreferrer" title="Open the document in a new tab">{{ attachmentFileName(form.handover_attachment, 'Handover document') }} ↗</a>
                  <small v-else>{{ attachmentFileName('', 'Handover document') }}</small>
                </div>
                <button class="cmr-button" type="button" @click="selectAttachment('handover_attachment', 'Handover document')">{{ form.handover_attachment ? 'Change' : 'Attach' }}</button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div v-if="pageKey === 'material-inward' && !isHandover" class="cmr-form-section">
        <div class="cmr-section-title"><span>2</span><div><b>Transport & Invoice</b><small>Vehicle, driver and invoice tracking</small></div></div>
        <div class="cmr-form-grid">
          <label><span>Vehicle Type</span><select v-model="form.vehicle_type"><option v-for="value in selectOptions('vehicle_type', ['Truck','Trailer','Tempo','Pickup','Other'])" :key="value">{{ value }}</option></select></label>
          <label><span>Vehicle No</span><input v-model="form.vehicle_no" /></label>
          <label><span>Transporter Name</span><input v-model="form.transporter_name" /></label>
          <label><span>Transport Cost</span><input v-model.number="form.transport_cost" type="number" min="0" step="0.01" @input="keepNonNegative('transport_cost')" /></label>
          <label><span>Driver / Brought By</span><input v-model="form.driver_name" /></label><label><span>Driver Mobile</span><input v-model="form.driver_mobile" type="tel" inputmode="numeric" @input="digitsOnly('driver_mobile')" /></label><label><span>LR No</span><input v-model="form.lr_no" /></label>
          <label><span>Invoice No</span><input v-model="form.invoice_no" /></label><label><span>Invoice Date</span><input v-model="form.invoice_date" type="date" /></label>
          <label><span>Invoice Status</span><select v-model="form.invoice_status"><option v-for="value in selectOptions('invoice_status', ['Pending','Received','Verified','Paid'])" :key="value">{{ value }}</option></select></label>
          <div class="cmr-attachment-field">
            <span>Attachments</span>
            <div class="cmr-attachment-actions">
              <div v-for="attachment in attachmentFields" :key="attachment.field" class="cmr-attachment-item">
                <div class="cmr-attachment-copy">
                  <b>{{ attachment.label }}</b>
                  <a v-if="form[attachment.field]" :href="form[attachment.field]" target="_blank" rel="noopener noreferrer" :title="`Open ${attachment.label} in a new tab`">{{ attachmentFileName(form[attachment.field], attachment.label) }} ↗</a>
                  <small v-else>{{ attachmentFileName('', attachment.label) }}</small>
                </div>
                <button class="cmr-button" type="button" @click="selectAttachment(attachment.field, attachment.label)">{{ form[attachment.field] ? 'Change' : 'Attach' }}</button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div v-if="isMaterial" class="cmr-form-section">
        <div class="cmr-section-title"><span>{{ pageKey === 'material-inward' ? 3 : 2 }}</span><div><b>Material Items</b><small>Stock items and quantities</small></div><button class="cmr-button" type="button" @click="isMobileView ? addMobileRow('items', blankItem) : addRow('items', blankItem)">+ Add Item</button></div>
        <div v-if="isMobileView" class="cmr-mobile-card-list">
          <button v-for="(row,i) in form.items" :key="i" type="button" class="cmr-mobile-card" @click="openMobileSheet('items', i)"><span class="cmr-mobile-card-main"><b>{{ cardTitle('items', row) }}</b><small v-if="cardMeta('items', row)">{{ cardMeta('items', row) }}</small></span><span class="cmr-mobile-card-value">{{ cardValue('items', row) }}</span></button>
          <p v-if="!form.items.length" class="cmr-empty-inline">No items added yet. Tap + Add Item to begin.</p>
        </div>
        <div v-else class="cmr-segment-cards"><div v-for="(row, i) in form.items" :key="i" class="cmr-segment-card"><div class="cmr-segment-card-head"><b>Item {{ i + 1 }}</b><button class="cmr-remove" type="button" @click="removeRow('items', i)">×</button></div><div class="cmr-form-grid"><label><span>Type</span><select v-model="row.material_type" @change="resetItemAfterAttribute(row, 'material_type')"><option value="">All</option><option v-for="value in attributeValues('material_type',row)" :key="value">{{ value }}</option></select></label><label><span>Category</span><select v-model="row.category" :disabled="!!row.item_code" @change="resetItemAfterAttribute(row, 'category')"><option value="">All</option><option v-for="value in attributeValues('category',row,['material_type'])" :key="value">{{ value }}</option></select></label><label><span>MOC</span><select v-model="row.moc" :disabled="!!row.item_code" @change="resetItemAfterAttribute(row, 'moc')"><option value="">All</option><option v-for="value in attributeValues('moc',row,['material_type','category'])" :key="value">{{ value }}</option></select></label><label><span>Sub Category</span><select v-model="row.sub_category" :disabled="!!row.item_code" @change="resetItemAfterAttribute(row, 'sub_category')"><option value="">All</option><option v-for="value in attributeValues('sub_category',row,['material_type','category','moc'])" :key="value">{{ value }}</option></select></label><label><span>Class</span><select v-model="row.pressure_rating" :disabled="!!row.item_code" @change="resetItemAfterAttribute(row, 'pressure_rating')"><option value="">All</option><option v-for="value in attributeValues('pressure_rating',row,['material_type','category','sub_category','moc'])" :key="value">{{ value }}</option></select></label><label><span>Size</span><select v-model="row.size" :disabled="!!row.item_code" @change="resetItemAfterAttribute(row, 'size')"><option value="">All</option><option v-for="value in attributeValues('size',row,['material_type','category','sub_category','moc','pressure_rating'])" :key="value" :value="value">{{ value }}</option></select></label><label><span>Qty *</span><input v-model.number="row.qty" type="number" min="0.001" step="0.001" /></label><label><span>Item *</span><SearchSelect v-model="row.item_code" :options="filteredItems(row)" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search item…" create-label="Create a new Item" @change="itemChanged(row)" @create="openMaster('master-material')" /></label><label v-if="pageKey === 'material-inward' && !isHandover"><span>Rate</span><input v-model.number="row.rate" type="number" min="0" step="0.01" /></label><label><span>UOM</span><input v-model="row.uom" readonly /></label><label v-if="isTransfer"><span>Source Stock</span><input :value="Number(row.source_stock || 0).toFixed(3)" readonly /></label><label v-if="isTransfer"><span>Receiver Stock</span><input :value="Number(row.target_stock || 0).toFixed(3)" readonly /></label><label v-if="pageKey === 'material-inward'"><span>Classify</span><input :value="row.consumable_type || '—'" readonly /></label><label v-if="pageKey === 'material-inward' && !isHandover"><span>Amount</span><input :value="amount(row).toFixed(2)" readonly /></label></div><div v-if="showUnloadingLocation" class="cmr-row-location"><div class="cmr-row-location-head"><b>Unloading Location (this item)</b><span class="cmr-row-location-actions"><button v-if="!isReadOnly" class="cmr-button primary" type="button" :disabled="rowLocBusy === row" @click="captureRowLocation(row)">{{ rowLocBusy === row ? 'Capturing…' : rowHasLocation(row) ? 'Refresh Location' : 'Fetch Location' }}</button><button v-if="!isReadOnly && hasUnloadingLocation" class="cmr-button" type="button" @click="copyHeaderLocationToRow(row)">Same as above</button><button v-if="!isReadOnly && rowHasAnyLocation(row)" class="cmr-button" type="button" @click="clearRowLocation(row)">Clear</button></span></div><div class="cmr-form-grid"><label><span>Latitude</span><input v-model.number="row.unloading_latitude" type="number" step="0.000001" min="-90" max="90" inputmode="decimal" placeholder="e.g. 23.179301" :readonly="isReadOnly" @input="rowLocationTyped(row)" /></label><label><span>Longitude</span><input v-model.number="row.unloading_longitude" type="number" step="0.000001" min="-180" max="180" inputmode="decimal" placeholder="e.g. 75.784912" :readonly="isReadOnly" @input="rowLocationTyped(row)" /></label><label><span>Accuracy (m)</span><input :value="row.unloading_accuracy ?? ''" placeholder="only from GPS" readonly /></label></div><p v-if="rowNote(row).text" class="cmr-gps-message" :class="rowNote(row).type">{{ rowNote(row).text }}</p><a v-if="rowHasLocation(row)" class="cmr-map-link" :href="rowMapUrl(row)" target="_blank" rel="noopener noreferrer">Open in Google Maps ↗</a></div></div></div>
        <div class="cmr-section-summary"><span>Total Quantity</span><strong>{{ totalQuantityText }}</strong></div>
        <template v-if="pageKey === 'material-inward'">
          <div v-if="!isHandover" class="cmr-section-summary"><span>Total Supply Cost</span><strong>{{ totalSupplyCost.toFixed(2) }}</strong><span>Transport</span><strong>{{ Number(form.transport_cost || 0).toFixed(2) }}</strong><span>Final Total</span><strong>{{ finalMaterialTotal.toFixed(2) }}</strong></div>
          <div class="cmr-section-title compact"><div><b>Pipe / Roll Quantity Breakup</b><small>Only selected Material Items classified as Pipe appear here. Nos × Length = Total Length.</small></div><button class="cmr-button" type="button" @click="isMobileView ? addMobileBreakup() : addBreakup()">+ Add Breakup</button></div>
          <div v-if="!breakupItems.length" class="cmr-empty-inline">Select a Pipe item in Material Items first; it will then be available in this breakup.</div>
          <div v-else-if="isMobileView" class="cmr-mobile-card-list">
            <button v-for="(row,i) in form.quantity_breakup" :key="i" type="button" class="cmr-mobile-card" @click="openMobileSheet('quantity_breakup', i)"><span class="cmr-mobile-card-main"><b>{{ cardTitle('quantity_breakup', row) }}</b><small v-if="cardMeta('quantity_breakup', row)">{{ cardMeta('quantity_breakup', row) }}</small></span><span class="cmr-mobile-card-value">{{ cardValue('quantity_breakup', row) }}</span></button>
          </div>
          <div v-else-if="form.quantity_breakup.length" class="cmr-line-table"><table><thead><tr><th>Pipe / Roll</th><th>Nos</th><th>Length</th><th>Total Length</th><th></th></tr></thead><tbody><tr v-for="(row,i) in form.quantity_breakup" :key="i"><td data-label="Pipe / Roll"><SearchSelect v-model="row.item_code" :options="breakupItems" value-key="item_code" label-key="item_code" /></td><td data-label="Nos"><input v-model.number="row.nos" type="number" min="0.001" step="0.001" @input="recalculateBreakup(row)" /></td><td data-label="Length"><input v-model.number="row.length" type="number" min="0.001" step="0.001" @input="recalculateBreakup(row)" /></td><td data-label="Total Length"><input :value="Number(row.total_length || 0).toFixed(3)" readonly /></td><td><button class="cmr-remove" type="button" @click="removeRow('quantity_breakup',i)">×</button></td></tr></tbody></table></div>
        </template>
      </div>

      <template v-if="pageKey === 'pipe-laying'">
        <div class="cmr-form-section">
          <div class="cmr-section-title"><span>2</span><div><b>Pipe Segments</b><small>Chainage and actual laying measurement</small></div><button class="cmr-button" type="button" @click="isMobileView ? addMobileRow('segments', blankSegment) : addRow('segments', blankSegment)">+ Add Segment</button></div>
          <div v-if="isMobileView" class="cmr-mobile-card-list">
            <button v-for="(row,i) in form.segments" :key="i" type="button" class="cmr-mobile-card" @click="openMobileSheet('segments', i)"><span class="cmr-mobile-card-main"><b>{{ cardTitle('segments', row) }}</b><small v-if="cardMeta('segments', row)">{{ cardMeta('segments', row) }}</small></span><span class="cmr-mobile-card-value">{{ cardValue('segments', row) }}</span></button>
            <p v-if="!form.segments.length" class="cmr-empty-inline">No segments added yet. Tap + Add Segment to begin.</p>
          </div>
          <div v-else class="cmr-segment-cards"><div v-for="(row,i) in form.segments" :key="i" class="cmr-segment-card"><div class="cmr-segment-card-head"><b>Segment {{ i + 1 }}</b><button class="cmr-remove" type="button" @click="removeRow('segments',i)">×</button></div><div class="cmr-form-grid"><label v-if="usePipeMaster"><span>Pipe ID *</span><SearchSelect v-model="row.pipe_no" :options="pipeOptionsFor(row)" value-key="pipe_id" label-key="label" secondary-key="detail" :placeholder="form.pipeline_zone ? 'Search pipe ID...' : 'Select Pipeline Zone first'" :disabled="!form.pipeline_zone" @change="pipePicked(row)" /></label><label v-else><span>Pipe No *</span><input v-model="row.pipe_no" /></label><template v-if="hierarchyEnabled"><label><span>Type</span><input value="Pipe" readonly /></label><label><span>MOC</span><select v-model="row.moc" :disabled="pipeLocked(row)" @change="resetExecutionItemAfterAttribute(row,'pipe_item','moc')"><option value="">All</option><option v-for="value in executionAttributeValues('Pipe','moc',row)" :key="value">{{ value }}</option></select></label><label><span>Sub Category</span><select v-model="row.sub_category" @change="resetExecutionItemAfterAttribute(row,'pipe_item','sub_category')"><option value="">All</option><option v-for="value in executionAttributeValues('Pipe','sub_category',row,['moc'])" :key="value">{{ value }}</option></select></label><label><span>Class</span><select v-model="row.pressure_rating" :disabled="pipeLocked(row)" @change="resetExecutionItemAfterAttribute(row,'pipe_item','pressure_rating')"><option value="">All</option><option v-for="value in executionAttributeValues('Pipe','pressure_rating',row,['sub_category','moc'])" :key="value">{{ value }}</option></select></label><label><span>Size</span><select v-model="row.size" :disabled="pipeLocked(row)" @change="resetExecutionItemAfterAttribute(row,'pipe_item','size')"><option value="">All</option><option v-for="value in executionAttributeValues('Pipe','size',row,['sub_category','moc','pressure_rating'])" :key="value" :value="value">{{ value }}</option></select></label><label><span>Pipe Item *</span><SearchSelect v-model="row.pipe_item" :options="filteredExecutionItems('Pipe',row)" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search pipe item…" @change="itemChanged(row,'pipe_item')" /></label></template><label v-else><span>Pipe Item *</span><SearchSelect v-model="row.pipe_item" :options="options.items" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search pipe item…" @change="itemChanged(row,'pipe_item')" /></label><label><span>Start Node</span><input v-model="row.start_node" :readonly="pipeLocked(row)" /></label><label><span>End Node</span><input v-model="row.end_node" :readonly="pipeLocked(row)" /></label><label><span>From</span><input v-model.number="row.chainage_from" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateSegment(row)" /></label><label><span>To</span><input v-model.number="row.chainage_to" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateSegment(row)" /></label><label v-if="hierarchyEnabled"><span>Chainage Length</span><input :value="Number(row.chainage_length || 0).toFixed(3)" readonly /></label><label v-if="usePipeMaster"><span>Drawing Length (m)</span><input :value="Number(row.drawing_length || 0).toFixed(3)" readonly /></label><label><span>Actual Length *</span><input v-model.number="row.actual_length" type="number" :min="hierarchyEnabled ? 0.001 : null" step="0.001" /></label><label><span>As-built Length (m)</span><input v-model.number="row.as_built_length" type="number" min="0" step="0.001" /></label><label v-if="usePipeMaster"><span>From Start (GPS)</span><span class="cmr-gps-cell"><button class="cmr-button" type="button" @click="captureSegmentGps(row,'from')">{{ row.gps_latitude_from != null ? 'Refresh' : 'Capture GPS' }}</button><small v-if="row.gps_latitude_from != null">{{ row.gps_latitude_from }}, {{ row.gps_longitude_from }}</small></span></label><label v-if="usePipeMaster"><span>To End (GPS)</span><span class="cmr-gps-cell"><button class="cmr-button" type="button" @click="captureSegmentGps(row,'to')">{{ row.gps_latitude_to != null ? 'Refresh' : 'Capture GPS' }}</button><small v-if="row.gps_latitude_to != null">{{ row.gps_latitude_to }}, {{ row.gps_longitude_to }}</small></span></label><template v-if="!hierarchyEnabled"><label><span>Size</span><input :value="row.size || '—'" readonly /></label><label><span>MOC</span><input :value="row.moc || '—'" readonly /></label><label><span>Class</span><input :value="row.pressure_rating || '—'" readonly /></label></template><label><span>Contractor Stock</span><input :value="Number(row.current_stock || 0).toFixed(3)" readonly /></label></div></div></div>
          <div v-if="hierarchyEnabled" class="cmr-section-summary"><span>Total Pipe Laid Length</span><strong>{{ totalPipeLaidLength.toFixed(3) }} m</strong></div>
        </div>
        <div class="cmr-form-section">
          <div class="cmr-section-title"><span>3</span><div><b>Excavation & Refilling</b><small>Earthwork quantities are recalculated and validated in ERPNext</small></div></div>
          <h4>Excavation</h4>
          <div v-if="isMobileView" class="cmr-mobile-card-list">
            <button v-for="(row,i) in form.excavation_details" :key="i" type="button" class="cmr-mobile-card" @click="openMobileSheet('excavation_details', i)"><span class="cmr-mobile-card-main"><b>{{ cardTitle('excavation_details', row) }}</b></span><span class="cmr-mobile-card-value">{{ cardValue('excavation_details', row) }}</span></button>
            <p v-if="!form.excavation_details.length" class="cmr-empty-inline">No excavation rows yet.</p>
          </div>
          <div v-else class="cmr-line-table"><table><thead><tr><th>Type</th><th>Length</th><th>Width</th><th>Calculated Depth</th><th>Actual Depth</th><th v-if="hierarchyEnabled">Calculated Qty (m³)</th><th v-if="hierarchyEnabled">Actual Qty (m³)</th><th></th></tr></thead><tbody><tr v-for="(row,i) in form.excavation_details" :key="i"><td data-label="Type"><select v-model="row.excavation_type" @change="excavationTypePicked(row)"><option v-for="value in excavationTypes" :key="value">{{ value }}</option><option value="__new__">＋ Create a new type…</option></select></td><td data-label="Length"><input v-model.number="row.length" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateExcavation(row)" /></td><td data-label="Width"><input v-model.number="row.width" :readonly="hierarchyEnabled" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateExcavation(row)" /></td><td data-label="Calculated Depth"><input v-model.number="row.calculated_depth" :readonly="hierarchyEnabled" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateExcavation(row)" /></td><td data-label="Actual Depth"><input v-model.number="row.actual_depth" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateExcavation(row)" /></td><td v-if="hierarchyEnabled" data-label="Calculated Qty (m³)"><input :value="Number(row.calculated_qty || 0).toFixed(3)" type="number" readonly /></td><td v-if="hierarchyEnabled" data-label="Actual Qty (m³)"><input :value="Number(row.actual_qty || 0).toFixed(3)" type="number" readonly /></td><td><button class="cmr-remove" type="button" @click="removeRow('excavation_details',i)">×</button></td></tr></tbody></table></div>
          <button class="cmr-add-inline" type="button" @click="isMobileView ? addMobileRow('excavation_details',blankExcavation) : addRow('excavation_details',blankExcavation)">+ Add excavation</button>
          <div v-if="hierarchyEnabled" class="cmr-section-summary"><span>Total Excavation Qty</span><strong>{{ totalExcavationQty.toFixed(3) }} m³</strong></div>
          <div v-if="hierarchyEnabled && requiredExcavationQty > 0" class="cmr-section-summary" :style="excavationShort ? 'color:#b42318' : ''"><span>Trench volume of laid pipe (length × width × depth)</span><strong>{{ requiredExcavationQty.toFixed(3) }} m³{{ excavationShort ? ' — more than Total Excavation Qty' : '' }}</strong></div>
          <h4>Refilling</h4>
          <div v-if="isMobileView" class="cmr-mobile-card-list">
            <button v-for="(row,i) in form.refill_details" :key="i" type="button" class="cmr-mobile-card" @click="openMobileSheet('refill_details', i)"><span class="cmr-mobile-card-main"><b>{{ cardTitle('refill_details', row) }}</b></span><span class="cmr-mobile-card-value">{{ cardValue('refill_details', row) }}</span></button>
            <p v-if="!form.refill_details.length" class="cmr-empty-inline">No refill rows yet.</p>
          </div>
          <div v-else class="cmr-line-table"><table><thead><tr><th>Material</th><th>Length</th><th>Width</th><th>Depth</th><th v-if="hierarchyEnabled">Quantity (m³)</th><th></th></tr></thead><tbody><tr v-for="(row,i) in form.refill_details" :key="i"><td data-label="Material"><select v-model="row.material_type"><option v-for="value in selectOptions('refill_material', ['Murum','Excavated Earth','Metal','Stone Dust','Sand','Good Earth','Other'])" :key="value">{{ value }}</option></select></td><td data-label="Length"><input v-model.number="row.length" :readonly="hierarchyEnabled" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateRefill(row)" /></td><td data-label="Width"><input v-model.number="row.width" :readonly="hierarchyEnabled" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateRefill(row)" /></td><td data-label="Depth"><input v-model.number="row.depth" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateRefill(row)" /></td><td v-if="hierarchyEnabled" data-label="Quantity (m³)"><input :value="Number(row.quantity || 0).toFixed(3)" type="number" readonly /></td><td><button class="cmr-remove" type="button" @click="removeRow('refill_details',i)">×</button></td></tr></tbody></table></div>
          <button class="cmr-add-inline" type="button" @click="isMobileView ? addMobileRow('refill_details',blankRefill) : addRow('refill_details',blankRefill)">+ Add refill</button>
          <div v-if="hierarchyEnabled" class="cmr-section-summary"><span>Total Refill Qty</span><strong>{{ totalRefillQty.toFixed(3) }} m³</strong></div>
          <template v-if="hierarchyEnabled">
            <h4 class="cmr-sub-title">Dewatering</h4>
            <div class="cmr-line-table"><table><thead><tr><th>Pump Capacity (m³/hr) *</th><th>Pumping Duration (hrs) *</th><th>Dewatering Qty (m³)</th><th></th></tr></thead><tbody><tr v-for="(row,i) in form.dewatering_details" :key="i"><td data-label="Pump Capacity (m³/hr)"><input v-model.number="row.pump_capacity" type="number" min="0" step="0.001" @input="recalculateDewatering(row)" /></td><td data-label="Pumping Duration (hrs)"><input v-model.number="row.pumping_duration" type="number" min="0" step="0.001" @input="recalculateDewatering(row)" /></td><td data-label="Dewatering Qty (m³)"><input :value="Number(row.dewatering_qty || 0).toFixed(3)" readonly /></td><td><button class="cmr-remove" type="button" @click="form.dewatering_details.splice(i,1)">×</button></td></tr></tbody></table></div>
            <button class="cmr-add-inline" type="button" @click="(form.dewatering_details = form.dewatering_details || []).push(blankDewatering())">+ Add dewatering</button>
            <div class="cmr-section-summary"><span>Total Dewatering Qty</span><strong>{{ totalDewateringQty.toFixed(3) }} m³</strong></div>
          </template>
        </div>
        <div class="cmr-form-section">
          <div class="cmr-section-title"><span>4</span><div><b>Fittings & Completion</b><small>Optional fitting consumption and restoration requirement</small></div><button class="cmr-button" type="button" @click="isMobileView ? addMobileRow('fittings',blankFitting) : addRow('fittings',blankFitting)">+ Add Fitting</button></div>
          <div v-if="isMobileView" class="cmr-mobile-card-list">
            <button v-for="(row,i) in form.fittings" :key="i" type="button" class="cmr-mobile-card" @click="openMobileSheet('fittings', i)"><span class="cmr-mobile-card-main"><b>{{ cardTitle('fittings', row) }}</b><small v-if="cardMeta('fittings', row)">{{ cardMeta('fittings', row) }}</small></span><span class="cmr-mobile-card-value">{{ cardValue('fittings', row) }}</span></button>
            <p v-if="!form.fittings.length" class="cmr-empty-inline">No fittings added yet.</p>
          </div>
          <div v-else-if="form.fittings.length" class="cmr-line-table"><table><thead><tr><template v-if="hierarchyEnabled"><th>MOC</th><th>Category</th><th>Sub Category</th><th>Class</th><th>Size</th><th class="cmr-col-wide">Fitting Item *</th></template><th v-else>Item *</th><th>Qty *</th><th>UOM</th><template v-if="!hierarchyEnabled"><th>Size</th><th>MOC</th><th>Class</th></template><th>Contractor Stock</th><th>Junction</th><th>GPS</th><th></th></tr></thead><tbody><tr v-for="(row,i) in form.fittings" :key="i"><template v-if="hierarchyEnabled"><td data-label="MOC"><select v-model="row.moc" :disabled="!!row.item_code" @change="resetExecutionItemAfterAttribute(row,'item_code','moc')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','moc',row)" :key="value">{{ value }}</option></select></td><td data-label="Category"><select v-model="row.category" :disabled="!!row.item_code" @change="resetExecutionItemAfterAttribute(row,'item_code','category')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','category',row,['moc'])" :key="value">{{ value }}</option></select></td><td data-label="Sub Category"><select v-model="row.sub_category" :disabled="!!row.item_code" @change="resetExecutionItemAfterAttribute(row,'item_code','sub_category')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','sub_category',row,['moc','category'])" :key="value">{{ value }}</option></select></td><td data-label="Class"><select v-model="row.pressure_rating" :disabled="!!row.item_code" @change="resetExecutionItemAfterAttribute(row,'item_code','pressure_rating')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','pressure_rating',row,['moc','category','sub_category'])" :key="value">{{ value }}</option></select></td><td data-label="Size"><select v-model="row.size" :disabled="!!row.item_code" @change="resetExecutionItemAfterAttribute(row,'item_code','size')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','size',row,['moc','category','sub_category','pressure_rating'])" :key="value" :value="value">{{ value }}</option></select></td><td class="cmr-col-wide" data-label="Fitting Item *"><SearchSelect v-model="row.item_code" :options="filteredExecutionItems('Fitting',row)" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search fitting…" @change="itemChanged(row)" /></td></template><td v-else data-label="Item *"><SearchSelect v-model="row.item_code" :options="options.items" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search fitting…" @change="itemChanged(row)" /></td><td data-label="Qty *"><input v-model.number="row.quantity" type="number" :min="hierarchyEnabled ? 0.001 : null" step="0.001" /></td><td data-label="UOM"><input v-model="row.uom" :readonly="hierarchyEnabled" /></td><template v-if="!hierarchyEnabled"><td data-label="Size">{{ row.size || '—' }}</td><td data-label="MOC">{{ row.moc || '—' }}</td><td data-label="Class">{{ row.pressure_rating || '—' }}</td></template><td data-label="Contractor Stock">{{ Number(row.current_stock || 0).toFixed(3) }}</td><td data-label="Junction"><input v-model="row.junction_no" /></td><td data-label="GPS"><button class="cmr-button" type="button" @click="captureRowGps(row)">{{ row.gps_latitude != null ? 'Refresh GPS' : 'Capture GPS' }}</button><small v-if="row.gps_latitude != null">{{ row.gps_latitude }}, {{ row.gps_longitude }}</small></td><td><button class="cmr-remove" type="button" @click="removeRow('fittings',i)">×</button></td></tr></tbody></table></div>
          <div v-if="hierarchyEnabled" class="cmr-section-summary"><span>Total Fitting Qty</span><strong>{{ totalFittingQty.toFixed(3) }}</strong></div>
          <div class="cmr-form-grid compact"><label class="cmr-check"><input v-model="form.restoration_required" type="checkbox" :true-value="1" :false-value="0" /><span>Road restoration required</span></label><label><span>End Cap</span><select v-model="form.end_cap"><option v-for="value in selectOptions('end_cap', ['N/A','Yes','No'])" :key="value">{{ value }}</option></select></label></div>
        </div>
      </template>
      <div v-if="pageKey === 'valves'" class="cmr-form-section">
        <div class="cmr-section-title"><span>2</span><div><b>Valve Details</b><small>Valve material, chamber and GPS location</small></div></div>
        <div class="cmr-form-grid">
          <template v-if="hierarchyEnabled"><label><span>Type</span><input value="Valve" readonly /></label>
          <label><span>MOC</span><select v-model="form.moc" :disabled="!!form.valve_item" @change="resetExecutionItemAfterAttribute(form,'valve_item','moc')"><option value="">All</option><option v-for="value in executionAttributeValues('Valve','moc',form)" :key="value">{{ value }}</option></select></label>
          <label><span>Sub Category</span><select v-model="form.sub_category" :disabled="!!form.valve_item" @change="resetExecutionItemAfterAttribute(form,'valve_item','sub_category')"><option value="">All</option><option v-for="value in executionAttributeValues('Valve','sub_category',form,['moc'])" :key="value">{{ value }}</option></select></label><label><span>Class / Specification</span><select v-model="form.pressure_rating" :disabled="!!form.valve_item" @change="resetExecutionItemAfterAttribute(form,'valve_item','pressure_rating')"><option value="">All</option><option v-for="value in executionAttributeValues('Valve','pressure_rating',form,['sub_category','moc'])" :key="value">{{ value }}</option></select></label><label><span>Size</span><select v-model="form.size" :disabled="!!form.valve_item" @change="resetExecutionItemAfterAttribute(form,'valve_item','size')"><option value="">All</option><option v-for="value in executionAttributeValues('Valve','size',form,['sub_category','moc','pressure_rating'])" :key="value" :value="value">{{ value }}</option></select></label><label><span>Valve Item *</span><SearchSelect v-model="form.valve_item" :options="filteredExecutionItems('Valve',form)" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search valve item…" @change="itemChanged(form,'valve_item')" /></label></template>
          <label v-else><span>Valve Item *</span><SearchSelect v-model="form.valve_item" :options="options.items" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search valve item…" @change="itemChanged(form,'valve_item')" /></label>
          <label><span>Quantity *</span><input v-model.number="form.quantity" type="number" min="0.001" step="0.001" /></label>
          <label><span>UOM</span><input v-model="form.uom" :readonly="hierarchyEnabled" /></label>
          <template v-if="!hierarchyEnabled"><label><span>MOC</span><input v-model="form.moc" readonly /></label><label><span>Sub Category</span><input v-model="form.sub_category" readonly /></label><label><span>Class / Specification</span><input v-model="form.pressure_rating" readonly /></label><label><span>Size</span><input v-model="form.size" readonly /></label></template>
          <label><span>Contractor Current Stock</span><input :value="Number(form.current_stock || 0).toFixed(3)" readonly /></label>
          <label><span>Chamber Size *</span><input v-model="form.chamber_size" /></label>
          <label><span>Specific Location</span><input v-model="form.specific_location" /></label>
          <template v-if="!isRaisoniValve">
            <label><span>GPS Latitude *</span><input v-model.number="form.gps_latitude" type="number" step="0.000001" /></label>
            <label><span>GPS Longitude *</span><input v-model.number="form.gps_longitude" type="number" step="0.000001" /></label>
          </template>
        </div>
        <div v-if="isRaisoniValve" class="cmr-gps-panel">
          <div class="cmr-gps-header">
            <div><b>GPS Location</b><small>Location is captured only when you click the button.</small></div>
            <button class="cmr-button primary" type="button" :disabled="gpsCapturing" @click="captureGps">{{ gpsCapturing ? 'Capturing…' : gpsButtonLabel }}</button>
          </div>
          <div class="cmr-form-grid">
            <label><span>GPS Latitude</span><input :value="form.gps_latitude ?? ''" readonly /></label>
            <label><span>GPS Longitude</span><input :value="form.gps_longitude ?? ''" readonly /></label>
            <label><span>GPS Accuracy (m)</span><input :value="gpsAccuracy ?? ''" readonly /></label>
          </div>
          <p v-if="gpsMessage" class="cmr-gps-message" :class="gpsMessageType">{{ gpsMessage }}</p>
          <p class="cmr-gps-help">GPS is optional for Save Draft and required for Save & Submit.</p>
        </div>
        <div class="cmr-section-title compact"><div><b>Valve Fittings</b><small>Optional fitting consumption from contractor stock</small></div><button class="cmr-button" type="button" @click="isMobileView ? addMobileRow('fittings',blankFitting) : addRow('fittings',blankFitting)">+ Add Fitting</button></div>
        <div v-if="isMobileView" class="cmr-mobile-card-list">
          <button v-for="(row,i) in form.fittings" :key="i" type="button" class="cmr-mobile-card" @click="openMobileSheet('fittings', i)"><span class="cmr-mobile-card-main"><b>{{ cardTitle('fittings', row) }}</b><small v-if="cardMeta('fittings', row)">{{ cardMeta('fittings', row) }}</small></span><span class="cmr-mobile-card-value">{{ cardValue('fittings', row) }}</span></button>
          <p v-if="!form.fittings.length" class="cmr-empty-inline">No fittings added yet.</p>
        </div>
        <div v-else-if="form.fittings.length" class="cmr-line-table cmr-valve-fittings-table"><table><thead><tr><template v-if="hierarchyEnabled"><th>MOC</th><th>Category</th><th>Sub Category</th><th>Class</th><th>Size</th><th class="cmr-col-wide">Fitting Item</th></template><th v-else>Item</th><th>Qty</th><th>UOM</th><template v-if="!hierarchyEnabled"><th>Size</th><th>MOC</th><th>Class</th></template><th>Current Stock</th><th></th></tr></thead><tbody><tr v-for="(row,i) in form.fittings" :key="i"><template v-if="hierarchyEnabled"><td data-label="MOC"><select v-model="row.moc" @change="resetExecutionItemAfterAttribute(row,'item_code','moc')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','moc',row)" :key="value">{{ value }}</option></select></td><td data-label="Category"><select v-model="row.category" :disabled="!!row.item_code" @change="resetExecutionItemAfterAttribute(row,'item_code','category')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','category',row,['moc'])" :key="value">{{ value }}</option></select></td><td data-label="Sub Category"><select v-model="row.sub_category" @change="resetExecutionItemAfterAttribute(row,'item_code','sub_category')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','sub_category',row,['moc','category'])" :key="value">{{ value }}</option></select></td><td data-label="Class"><select v-model="row.pressure_rating" @change="resetExecutionItemAfterAttribute(row,'item_code','pressure_rating')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','pressure_rating',row,['moc','category','sub_category'])" :key="value">{{ value }}</option></select></td><td data-label="Size"><select v-model="row.size" @change="resetExecutionItemAfterAttribute(row,'item_code','size')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','size',row,['moc','category','sub_category','pressure_rating'])" :key="value" :value="value">{{ value }}</option></select></td><td class="cmr-col-wide" data-label="Fitting Item"><SearchSelect v-model="row.item_code" :options="filteredExecutionItems('Fitting',row)" value-key="item_code" label-key="item_name" secondary-key="item_code" @change="itemChanged(row)" /></td></template><td v-else data-label="Item"><SearchSelect v-model="row.item_code" :options="options.items" value-key="item_code" label-key="item_name" secondary-key="item_code" @change="itemChanged(row)" /></td><td class="cmr-col-narrow" data-label="Qty"><input v-model.number="row.quantity" type="number" min="0.001" step="0.001" /></td><td class="cmr-col-narrow" data-label="UOM"><input v-model="row.uom" readonly /></td><template v-if="!hierarchyEnabled"><td data-label="Size">{{ row.size || '—' }}</td><td data-label="MOC">{{ row.moc || '—' }}</td><td data-label="Class">{{ row.pressure_rating || '—' }}</td></template><td data-label="Current Stock">{{ Number(row.current_stock || 0).toFixed(3) }}</td><td><button class="cmr-remove" type="button" @click="removeRow('fittings',i)">×</button></td></tr></tbody></table></div>
        <div class="cmr-section-summary"><span>Total Fitting Quantity</span><strong>{{ totalFittingQty.toFixed(3) }}</strong></div>      </div>

      <div v-if="pageKey === 'restoration'" class="cmr-form-section">
        <div class="cmr-section-title"><span>2</span><div><b>Restoration Details</b><small>Road dimensions and concrete breakup in meters</small></div></div>
        <div class="cmr-form-grid">
          <label><span>Restoration Length (m) *</span><input v-model.number="form.pipe_length" type="number" min="0.001" step="0.001" @input="keepNonNegative('pipe_length')" /></label>
          <label><span>Restoration Width (m) *</span><input v-model.number="form.pipe_width" type="number" min="0.001" step="0.001" @input="keepNonNegative('pipe_width')" /></label>
          <label><span>Restoration Type *</span><select v-model="form.restoration_type"><option v-for="value in selectOptions('restoration_type', ['CC Road','BT Road','WBM Road','Paver Block','Earthen Road','Other'])" :key="value">{{ value }}</option></select></label>
        </div>
        <div class="cmr-section-title compact"><div><b>Dismantling</b><small>Length × common restoration width × depth</small></div></div>
        <div class="cmr-form-grid"><label><span>Dismantling Length (m)</span><input v-model.number="form.dismantling_length" type="number" min="0" step="0.001" @input="keepNonNegative('dismantling_length')" /></label><label><span>Dismantling Depth (m)</span><input v-model.number="form.dismantling_depth" type="number" min="0" step="0.001" @input="keepNonNegative('dismantling_depth')" /></label><label><span>Dismantling Quantity (m³)</span><input :value="dismantlingQuantity.toFixed(3)" readonly /></label></div>
        <div class="cmr-grade-grid">
          <div v-for="grade in ['m15','m20','m30']" :key="grade">
            <b>{{ grade.toUpperCase() }}</b>
            <label><span>Length (m)</span><input v-model.number="form[`${grade}_length`]" type="number" min="0" step="0.001" @input="keepNonNegative(`${grade}_length`)" /></label>
            <label><span>Depth (m)</span><input v-model.number="form[`${grade}_depth`]" type="number" min="0" step="0.001" @input="keepNonNegative(`${grade}_depth`)" /></label>
            <label><span>Quantity (m³)</span><input :value="concreteQty(grade)" type="number" readonly /></label>
          </div>
        </div>
        <div class="cmr-section-summary"><span>Total Concrete Quantity</span><strong>{{ totalConcreteQuantity.toFixed(3) }} m³</strong></div>

        <div v-if="isRaisoniRestoration" class="cmr-gps-panel">
          <div class="cmr-gps-header">
            <div><b>From Location</b><small>Capture the restoration starting point explicitly.</small></div>
            <button class="cmr-button primary" type="button" :disabled="Boolean(restorationGpsTarget)" @click="captureRestorationGps('from')">{{ restorationGpsTarget === 'from' ? 'Capturing…' : restorationGpsButtonLabel('from') }}</button>
          </div>
          <div class="cmr-form-grid">
            <label><span>From Latitude</span><input :value="form.gps_latitude_from ?? ''" readonly /></label>
            <label><span>From Longitude</span><input :value="form.gps_longitude_from ?? ''" readonly /></label>
          </div>
          <div class="cmr-gps-header secondary">
            <div><b>To Location</b><small>Capture the restoration ending point explicitly.</small></div>
            <button class="cmr-button primary" type="button" :disabled="Boolean(restorationGpsTarget)" @click="captureRestorationGps('to')">{{ restorationGpsTarget === 'to' ? 'Capturing…' : restorationGpsButtonLabel('to') }}</button>
          </div>
          <div class="cmr-form-grid">
            <label><span>To Latitude</span><input :value="form.gps_latitude_to ?? ''" readonly /></label>
            <label><span>To Longitude</span><input :value="form.gps_longitude_to ?? ''" readonly /></label>
          </div>
          <p v-if="gpsMessage" class="cmr-gps-message" :class="gpsMessageType">{{ gpsMessage }}</p>
          <p class="cmr-gps-help">GPS is captured only from these buttons. Existing business rules do not require it for Draft or Submit.</p>
        </div>
        <div v-else class="cmr-form-grid">
          <label><span>From Latitude</span><input v-model.number="form.gps_latitude_from" type="number" /></label>
          <label><span>From Longitude</span><input v-model.number="form.gps_longitude_from" type="number" /></label>
          <label><span>To Latitude</span><input v-model.number="form.gps_latitude_to" type="number" /></label>
          <label><span>To Longitude</span><input v-model.number="form.gps_longitude_to" type="number" /></label>
        </div>
      </div>
      <div class="cmr-form-section"><div class="cmr-section-title"><span>✓</span><div><b>Remarks</b><small>Optional notes for this document</small></div></div><label class="cmr-full-field"><span>Remarks</span><textarea v-model="form.remarks" rows="3" placeholder="Enter remarks or site notes"></textarea></label></div>
    </fieldset>

    </div>
    <aside v-if="documentInfo && activeRecordName" class="cmr-form-side"><ActivityPanel :key="documentInfo.modified" :doctype="documentInfo.doctype" :name="activeRecordName" /></aside>
    </div>

    <div v-if="mobileSheet && mobileRow" class="cmr-mobile-sheet-backdrop" @click.self="closeMobileSheet">
      <div class="cmr-mobile-sheet">
        <div class="cmr-mobile-sheet-head"><b>{{ mobileSheetTitle }}</b><button type="button" class="cmr-mobile-sheet-close" @click="closeMobileSheet">×</button></div>
        <div class="cmr-mobile-sheet-body cmr-form-grid">

          <template v-if="mobileSheet.table === 'items'">
            <label><span>Type</span><select v-model="mobileRow.material_type" @change="resetItemAfterAttribute(mobileRow, 'material_type')"><option value="">All</option><option v-for="value in attributeValues('material_type',mobileRow)" :key="value">{{ value }}</option></select></label>
            <label><span>Category</span><select v-model="mobileRow.category" :disabled="!!mobileRow.item_code" @change="resetItemAfterAttribute(mobileRow, 'category')"><option value="">All</option><option v-for="value in attributeValues('category',mobileRow,['material_type'])" :key="value">{{ value }}</option></select></label><label><span>MOC</span><select v-model="mobileRow.moc" :disabled="!!mobileRow.item_code" @change="resetItemAfterAttribute(mobileRow, 'moc')"><option value="">All</option><option v-for="value in attributeValues('moc',mobileRow,['material_type','category'])" :key="value">{{ value }}</option></select></label>
            <label><span>Sub Category</span><select v-model="mobileRow.sub_category" :disabled="!!mobileRow.item_code" @change="resetItemAfterAttribute(mobileRow, 'sub_category')"><option value="">All</option><option v-for="value in attributeValues('sub_category',mobileRow,['material_type','category','moc'])" :key="value">{{ value }}</option></select></label>
            <label><span>Class</span><select v-model="mobileRow.pressure_rating" :disabled="!!mobileRow.item_code" @change="resetItemAfterAttribute(mobileRow, 'pressure_rating')"><option value="">All</option><option v-for="value in attributeValues('pressure_rating',mobileRow,['material_type','category','sub_category','moc'])" :key="value">{{ value }}</option></select></label>
            <label><span>Size</span><select v-model="mobileRow.size" :disabled="!!mobileRow.item_code" @change="resetItemAfterAttribute(mobileRow, 'size')"><option value="">All</option><option v-for="value in attributeValues('size',mobileRow,['material_type','category','sub_category','moc','pressure_rating'])" :key="value" :value="value">{{ value }}</option></select></label>
            <label><span>Qty *</span><input v-model.number="mobileRow.qty" type="number" min="0.001" step="0.001" /></label>
            <label><span>Item *</span><SearchSelect v-model="mobileRow.item_code" :options="filteredItems(mobileRow)" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search item…" create-label="Create a new Item" @change="itemChanged(mobileRow)" @create="openMaster('master-material')" /></label>
            <label v-if="pageKey === 'material-inward' && !isHandover"><span>Rate</span><input v-model.number="mobileRow.rate" type="number" min="0" step="0.01" /></label>
            <label><span>UOM</span><input v-model="mobileRow.uom" readonly /></label>
            <label v-if="isTransfer"><span>Source Stock</span><input :value="Number(mobileRow.source_stock || 0).toFixed(3)" readonly /></label>
            <label v-if="isTransfer"><span>Receiver Stock</span><input :value="Number(mobileRow.target_stock || 0).toFixed(3)" readonly /></label>
            <label v-if="pageKey === 'material-inward'"><span>Classify</span><input :value="mobileRow.consumable_type || '—'" readonly /></label>
            <label v-if="pageKey === 'material-inward' && !isHandover"><span>Amount</span><input :value="amount(mobileRow).toFixed(2)" readonly /></label>
            <div v-if="showUnloadingLocation" class="cmr-row-location"><div class="cmr-row-location-head"><b>Unloading Location (this item)</b><span class="cmr-row-location-actions"><button v-if="!isReadOnly" class="cmr-button primary" type="button" :disabled="rowLocBusy === mobileRow" @click="captureRowLocation(mobileRow)">{{ rowLocBusy === mobileRow ? 'Capturing…' : rowHasLocation(mobileRow) ? 'Refresh Location' : 'Fetch Location' }}</button><button v-if="!isReadOnly && hasUnloadingLocation" class="cmr-button" type="button" @click="copyHeaderLocationToRow(mobileRow)">Same as above</button><button v-if="!isReadOnly && rowHasAnyLocation(mobileRow)" class="cmr-button" type="button" @click="clearRowLocation(mobileRow)">Clear</button></span></div><div class="cmr-form-grid"><label><span>Latitude</span><input v-model.number="mobileRow.unloading_latitude" type="number" step="0.000001" min="-90" max="90" inputmode="decimal" placeholder="e.g. 23.179301" :readonly="isReadOnly" @input="rowLocationTyped(mobileRow)" /></label><label><span>Longitude</span><input v-model.number="mobileRow.unloading_longitude" type="number" step="0.000001" min="-180" max="180" inputmode="decimal" placeholder="e.g. 75.784912" :readonly="isReadOnly" @input="rowLocationTyped(mobileRow)" /></label><label><span>Accuracy (m)</span><input :value="mobileRow.unloading_accuracy ?? ''" placeholder="only from GPS" readonly /></label></div><p v-if="rowNote(mobileRow).text" class="cmr-gps-message" :class="rowNote(mobileRow).type">{{ rowNote(mobileRow).text }}</p><a v-if="rowHasLocation(mobileRow)" class="cmr-map-link" :href="rowMapUrl(mobileRow)" target="_blank" rel="noopener noreferrer">Open in Google Maps ↗</a></div>
          </template>

          <template v-else-if="mobileSheet.table === 'quantity_breakup'">
            <label><span>Pipe / Roll</span><SearchSelect v-model="mobileRow.item_code" :options="breakupItems" value-key="item_code" label-key="item_code" /></label>
            <label><span>Nos</span><input v-model.number="mobileRow.nos" type="number" min="0.001" step="0.001" @input="recalculateBreakup(mobileRow)" /></label>
            <label><span>Length</span><input v-model.number="mobileRow.length" type="number" min="0.001" step="0.001" @input="recalculateBreakup(mobileRow)" /></label>
            <label><span>Total Length</span><input :value="Number(mobileRow.total_length || 0).toFixed(3)" readonly /></label>
          </template>

          <template v-else-if="mobileSheet.table === 'segments'">
            <label v-if="usePipeMaster"><span>Pipe ID *</span><SearchSelect v-model="mobileRow.pipe_no" :options="pipeOptionsFor(mobileRow)" value-key="pipe_id" label-key="label" secondary-key="detail" :placeholder="form.pipeline_zone ? 'Search pipe ID...' : 'Select Pipeline Zone first'" :disabled="!form.pipeline_zone" @change="pipePicked(mobileRow)" /></label><label v-else><span>Pipe No *</span><input v-model="mobileRow.pipe_no" /></label>
            <template v-if="hierarchyEnabled">
              <label><span>Type</span><input value="Pipe" readonly /></label>
              <label><span>MOC</span><select v-model="mobileRow.moc" :disabled="pipeLocked(mobileRow)" @change="resetExecutionItemAfterAttribute(mobileRow,'pipe_item','moc')"><option value="">All</option><option v-for="value in executionAttributeValues('Pipe','moc',mobileRow)" :key="value">{{ value }}</option></select></label>
              <label><span>Sub Category</span><select v-model="mobileRow.sub_category" @change="resetExecutionItemAfterAttribute(mobileRow,'pipe_item','sub_category')"><option value="">All</option><option v-for="value in executionAttributeValues('Pipe','sub_category',mobileRow,['moc'])" :key="value">{{ value }}</option></select></label>
              <label><span>Pipe Item *</span><SearchSelect v-model="mobileRow.pipe_item" :options="filteredExecutionItems('Pipe',mobileRow)" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search pipe item…" @change="itemChanged(mobileRow,'pipe_item')" /></label>
              <label><span>Class</span><select v-model="mobileRow.pressure_rating" :disabled="pipeLocked(mobileRow)" @change="resetExecutionItemAfterAttribute(mobileRow,'pipe_item','pressure_rating')"><option value="">All</option><option v-for="value in executionAttributeValues('Pipe','pressure_rating',mobileRow,['sub_category','moc'])" :key="value">{{ value }}</option></select></label>
              <label><span>Size</span><select v-model="mobileRow.size" :disabled="pipeLocked(mobileRow)" @change="resetExecutionItemAfterAttribute(mobileRow,'pipe_item','size')"><option value="">All</option><option v-for="value in executionAttributeValues('Pipe','size',mobileRow,['sub_category','moc','pressure_rating'])" :key="value" :value="value">{{ value }}</option></select></label>
            </template>
            <label v-else><span>Pipe Item *</span><SearchSelect v-model="mobileRow.pipe_item" :options="options.items" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search pipe item…" @change="itemChanged(mobileRow,'pipe_item')" /></label>
            <label><span>Start Node</span><input v-model="mobileRow.start_node" :readonly="pipeLocked(mobileRow)" /></label>
            <label><span>End Node</span><input v-model="mobileRow.end_node" :readonly="pipeLocked(mobileRow)" /></label>
            <label><span>From</span><input v-model.number="mobileRow.chainage_from" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateSegment(mobileRow)" /></label>
            <label><span>To</span><input v-model.number="mobileRow.chainage_to" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateSegment(mobileRow)" /></label>
            <label v-if="hierarchyEnabled"><span>Chainage Length</span><input :value="Number(mobileRow.chainage_length || 0).toFixed(3)" readonly /></label>
            <label v-if="usePipeMaster"><span>Drawing Length (m)</span><input :value="Number(mobileRow.drawing_length || 0).toFixed(3)" readonly /></label><label><span>Actual Length *</span><input v-model.number="mobileRow.actual_length" type="number" :min="hierarchyEnabled ? 0.001 : null" step="0.001" /></label><label><span>As-built Length (m)</span><input v-model.number="mobileRow.as_built_length" type="number" min="0" step="0.001" /></label><label v-if="usePipeMaster"><span>From Start (GPS)</span><span class="cmr-gps-cell"><button class="cmr-button" type="button" @click="captureSegmentGps(mobileRow,'from')">{{ mobileRow.gps_latitude_from != null ? 'Refresh' : 'Capture GPS' }}</button><small v-if="mobileRow.gps_latitude_from != null">{{ mobileRow.gps_latitude_from }}, {{ mobileRow.gps_longitude_from }}</small></span></label><label v-if="usePipeMaster"><span>To End (GPS)</span><span class="cmr-gps-cell"><button class="cmr-button" type="button" @click="captureSegmentGps(mobileRow,'to')">{{ mobileRow.gps_latitude_to != null ? 'Refresh' : 'Capture GPS' }}</button><small v-if="mobileRow.gps_latitude_to != null">{{ mobileRow.gps_latitude_to }}, {{ mobileRow.gps_longitude_to }}</small></span></label>
            <template v-if="!hierarchyEnabled">
              <label><span>Size</span><input :value="mobileRow.size || '—'" readonly /></label>
              <label><span>MOC</span><input :value="mobileRow.moc || '—'" readonly /></label>
              <label><span>Class</span><input :value="mobileRow.pressure_rating || '—'" readonly /></label>
            </template>
            <label><span>Contractor Stock</span><input :value="Number(mobileRow.current_stock || 0).toFixed(3)" readonly /></label>
          </template>

          <template v-else-if="mobileSheet.table === 'excavation_details'">
            <label><span>Type</span><select v-model="mobileRow.excavation_type" @change="excavationTypePicked(mobileRow)"><option v-for="value in excavationTypes" :key="value">{{ value }}</option><option value="__new__">＋ Create a new type…</option></select></label>
            <label><span>Length</span><input v-model.number="mobileRow.length" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateExcavation(mobileRow)" /></label>
            <label><span>Width</span><input v-model.number="mobileRow.width" :readonly="hierarchyEnabled" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateExcavation(mobileRow)" /></label>
            <label><span>Calculated Depth</span><input v-model.number="mobileRow.calculated_depth" :readonly="hierarchyEnabled" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateExcavation(mobileRow)" /></label>
            <label><span>Actual Depth</span><input v-model.number="mobileRow.actual_depth" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateExcavation(mobileRow)" /></label>
            <label v-if="hierarchyEnabled"><span>Calculated Qty (m³)</span><input :value="Number(mobileRow.calculated_qty || 0).toFixed(3)" readonly /></label>
            <label v-if="hierarchyEnabled"><span>Actual Qty (m³)</span><input :value="Number(mobileRow.actual_qty || 0).toFixed(3)" readonly /></label>
          </template>

          <template v-else-if="mobileSheet.table === 'refill_details'">
            <label><span>Material</span><select v-model="mobileRow.material_type"><option v-for="value in selectOptions('refill_material', ['Murum','Excavated Earth','Metal','Stone Dust','Sand','Good Earth','Other'])" :key="value">{{ value }}</option></select></label>
            <label><span>Length</span><input v-model.number="mobileRow.length" :readonly="hierarchyEnabled" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateRefill(mobileRow)" /></label>
            <label><span>Width</span><input v-model.number="mobileRow.width" :readonly="hierarchyEnabled" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateRefill(mobileRow)" /></label>
            <label><span>Depth</span><input v-model.number="mobileRow.depth" type="number" :min="hierarchyEnabled ? 0 : null" step="0.001" @input="recalculateRefill(mobileRow)" /></label>
            <label v-if="hierarchyEnabled"><span>Quantity (m³)</span><input :value="Number(mobileRow.quantity || 0).toFixed(3)" readonly /></label>
          </template>

          <template v-else-if="mobileSheet.table === 'fittings'">
            <template v-if="hierarchyEnabled">
              <label><span>MOC</span><select v-model="mobileRow.moc" :disabled="!!mobileRow.item_code" @change="resetExecutionItemAfterAttribute(mobileRow,'item_code','moc')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','moc',mobileRow)" :key="value">{{ value }}</option></select></label>
              <label><span>Category</span><select v-model="mobileRow.category" :disabled="!!mobileRow.item_code" @change="resetExecutionItemAfterAttribute(mobileRow,'item_code','category')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','category',mobileRow,['moc'])" :key="value">{{ value }}</option></select></label>
              <label><span>Sub Category</span><select v-model="mobileRow.sub_category" :disabled="!!mobileRow.item_code" @change="resetExecutionItemAfterAttribute(mobileRow,'item_code','sub_category')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','sub_category',mobileRow,['moc','category'])" :key="value">{{ value }}</option></select></label>
              <label><span>Class</span><select v-model="mobileRow.pressure_rating" :disabled="!!mobileRow.item_code" @change="resetExecutionItemAfterAttribute(mobileRow,'item_code','pressure_rating')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','pressure_rating',mobileRow,['moc','category','sub_category'])" :key="value">{{ value }}</option></select></label>
              <label><span>Size</span><select v-model="mobileRow.size" :disabled="!!mobileRow.item_code" @change="resetExecutionItemAfterAttribute(mobileRow,'item_code','size')"><option value="">All</option><option v-for="value in executionAttributeValues('Fitting','size',mobileRow,['moc','category','sub_category','pressure_rating'])" :key="value" :value="value">{{ value }}</option></select></label>
              <label><span>Fitting Item *</span><SearchSelect v-model="mobileRow.item_code" :options="filteredExecutionItems('Fitting',mobileRow)" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search fitting…" @change="itemChanged(mobileRow)" /></label>
            </template>
            <label v-else><span>Item *</span><SearchSelect v-model="mobileRow.item_code" :options="options.items" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search fitting…" @change="itemChanged(mobileRow)" /></label>
            <label><span>Qty *</span><input v-model.number="mobileRow.quantity" type="number" :min="hierarchyEnabled ? 0.001 : null" step="0.001" /></label>
            <label><span>UOM</span><input v-model="mobileRow.uom" :readonly="hierarchyEnabled" /></label>
            <template v-if="!hierarchyEnabled">
              <label><span>Size</span><input :value="mobileRow.size || '—'" readonly /></label>
              <label><span>MOC</span><input :value="mobileRow.moc || '—'" readonly /></label>
              <label><span>Class</span><input :value="mobileRow.pressure_rating || '—'" readonly /></label>
            </template>
            <label><span>Stock</span><input :value="Number(mobileRow.current_stock || 0).toFixed(3)" readonly /></label>
            <template v-if="pageKey === 'pipe-laying'">
              <label><span>Junction</span><input v-model="mobileRow.junction_no" /></label>
              <label class="cmr-full-field"><span>GPS</span><button class="cmr-button" type="button" @click="captureRowGps(mobileRow)">{{ mobileRow.gps_latitude != null ? 'Refresh GPS' : 'Capture GPS' }}</button><small v-if="mobileRow.gps_latitude != null">{{ mobileRow.gps_latitude }}, {{ mobileRow.gps_longitude }}</small></label>
            </template>
          </template>

        </div>
        <div class="cmr-mobile-sheet-foot">
          <button type="button" class="cmr-button danger" @click="removeMobileRow">Remove</button>
          <button type="button" class="cmr-button primary" @click="closeMobileSheet">Done</button>
        </div>
      </div>
    </div>
    <div v-if="typePopup.open" style="position:fixed;inset:0;z-index:2000;background:rgba(15,23,42,.45);display:flex;align-items:center;justify-content:center;padding:16px" @click.self="typePopup.open = false">
      <div style="background:var(--bg-card,#fff);border-radius:14px;width:min(440px,100%);max-height:86vh;display:flex;flex-direction:column;box-shadow:0 20px 50px rgba(0,0,0,.3)">
        <div style="padding:16px 18px;border-bottom:1px solid #e5e7eb;display:flex;justify-content:space-between;align-items:center"><b>Excavation Types</b><button type="button" class="cmr-mobile-sheet-close" @click="typePopup.open = false">×</button></div>
        <div style="padding:10px 12px;overflow:auto;flex:1">
          <button v-for="value in excavationTypes" :key="value" type="button" style="display:block;width:100%;text-align:left;padding:10px;border:0;border-radius:8px;background:transparent;cursor:pointer" @click="pickExcavationType(value)">{{ value }}</button>
        </div>
        <div style="padding:12px 18px;border-top:1px solid #e5e7eb">
          <label><span>New type name</span><input v-model="typePopup.name" placeholder="e.g. Excavation Soft Rock" @keydown.enter.prevent="addExcavationType" /></label>
          <div v-if="typePopup.error" style="color:#b42318;font-size:12px;margin-top:6px">{{ typePopup.error }}</div>
          <div style="margin-top:10px;display:flex;gap:8px;justify-content:flex-end"><button type="button" class="cmr-button" @click="typePopup.open = false">Cancel</button><button type="button" class="cmr-button primary" :disabled="typePopup.busy" @click="addExcavationType">Add</button></div>
        </div>
      </div>
    </div>
  </section>
</template>
