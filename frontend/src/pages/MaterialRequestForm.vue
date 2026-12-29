<script setup>
import { computed, onMounted, ref } from "vue";
import "../modern-form.css";
import SearchSelect from "../components/forms/SearchSelect.vue";
import ActivityPanel from "../components/common/ActivityPanel.vue";
import { activeProject } from "../projectContext.js";
import { setPrefill } from "../prefillContext.js";
import { quantityByUnit } from "../quantityTotals.js";

const props = defineProps({ recordName: { type: String, default: "" } });
const emit = defineEmits(["close", "saved", "navigate"]);
const API = "cmr_pipe_laying_master.api.material_requests";
const now = new Date();
const today = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const loading = ref(true);
const saving = ref(false);
const checking = ref(false);
const error = ref("");
const options = ref({ companies: [], projects: [], sites: [], contractors: [], items: [] });
const record = ref(null);
const activeRecordName = ref(props.recordName || "");
const storeId = ref("");
const check = ref(null);
const form = ref(blankForm());

function blankItem() { return { item_code: "", qty: 1, uom: "", material_type: "", category: "", sub_category: "", moc: "", pressure_rating: "", size: "" }; }
function blankForm() { return { request_date: today, required_by: "", company: "", project: activeProject.value || "", site: "", contractor_assignment: "", remarks: "", items: [blankItem()] }; }

const documentInfo = computed(() => record.value?._document || null);
const isDraft = computed(() => !documentInfo.value || documentInfo.value.docstatus === 0);
const isSubmitted = computed(() => documentInfo.value?.docstatus === 1);
const isClosed = computed(() => Boolean(record.value?.closed));
const canAct = computed(() => isSubmitted.value && !isClosed.value);
const showStock = computed(() => Boolean(activeRecordName.value && documentInfo.value && documentInfo.value.docstatus < 2));
const statusLabel = computed(() => record.value?.status || "Draft");
const statusKey = computed(() => record.value?.status_key || "draft");
const heading = computed(() => !activeRecordName.value ? "New Material Request" : isDraft.value ? "Edit Material Request" : "Material Request");
const stores = computed(() => record.value?.stores || []);
const filteredSites = computed(() => (options.value.sites || []).filter(row => form.value.project && row.project === form.value.project));
const filteredContractors = computed(() => (options.value.contractors || []).filter(row => form.value.project && row.project === form.value.project && (!form.value.site || row.site === form.value.site)));
const totalQty = computed(() => quantityByUnit(form.value.items));
const stockRows = computed(() => check.value?.rows || (record.value?.items || []).map(row => ({ item_code: row.item_code, item_name: row.item_name, size: row.size, uom: row.uom, requested: row.qty, issued: row.issued_qty, pending: row.pending_qty, available: null, issuable: 0, short: row.pending_qty, other_stores: [] })));
const banner = computed(() => {
  if (!canAct.value) return null;
  const pending = stockRows.value.filter(row => row.pending > 0);
  if (!pending.length) return { kind: "ok", text: "Everything requested has been issued." };
  if (!storeId.value) return { kind: "warn", text: "Select a store to check its stock." };
  const store = check.value?.warehouse_label || "the selected store";
  const short = pending.filter(row => row.short > 0);
  if (!short.length) return { kind: "ok", text: `Stock is available in ${store}. You can issue the full request.` };
  if (pending.some(row => row.issuable > 0)) return { kind: "warn", text: `${short.length} item(s) are short in ${store}. Issue what is available now, or create a Material Inward for the shortfall first.` };
  return { kind: "bad", text: `No stock in ${store} for the pending items. Create a Material Inward for the shortfall, then issue.` };
});

function call(method, args = {}) {
  return new Promise((resolve, reject) => window.frappe.call({ method, args, callback: r => resolve(r.message), error: reject }));
}
function fmt(value) { return Number(value || 0).toLocaleString("en-IN", { maximumFractionDigits: 3 }); }
function docLabel(docstatus) { return docstatus === 0 ? "Draft" : docstatus === 1 ? "Submitted" : "Cancelled"; }
function chip(row) {
  if (row.pending <= 0) return { kind: "ok", text: "Issued" };
  if (row.available === null) return { kind: "muted", text: "—" };
  if (row.short <= 0) return { kind: "ok", text: "In stock" };
  if (row.issuable > 0) return { kind: "warn", text: `Short ${fmt(row.short)}` };
  return { kind: "bad", text: "Out of stock" };
}
function confirmAction(message) {
  return new Promise(resolve => {
    if (window.frappe?.confirm) window.frappe.confirm(message, () => resolve(true), () => resolve(false));
    else resolve(window.confirm(message));
  });
}
function askReason() {
  return new Promise(resolve => {
    if (window.frappe?.prompt) window.frappe.prompt([{ fieldname: "reason", label: "Reason", fieldtype: "Small Text" }], values => resolve(values?.reason || ""), "Close Material Request", "Close");
    else resolve(window.prompt("Reason for closing this request (optional)") || "");
  });
}

async function load() {
  loading.value = true; error.value = "";
  try {
    options.value = await call("cmr_pipe_laying_master.api.entries.get_entry_options");
    if (activeRecordName.value) await loadRecord();
    else form.value.company = form.value.company || options.value.companies?.[0]?.name || "";
  } catch (e) { error.value = "Material Request could not be loaded. Please check permissions and connection."; }
  finally { loading.value = false; }
}
async function loadRecord() {
  const result = await call(`${API}.get_request`, { name: activeRecordName.value });
  record.value = result;
  form.value = {
    request_date: result.request_date, required_by: result.required_by || "", company: result.company, project: result.project, site: result.site || "",
    contractor_assignment: result.contractor_assignment, remarks: result.remarks || "",
    items: result.items.map(row => ({ item_code: row.item_code, qty: row.qty, uom: row.uom, material_type: row.material_type, category: (options.value.items || []).find(item => (item.item_code || item.name) === row.item_code)?.category || "", sub_category: row.sub_category, moc: row.moc, pressure_rating: row.pressure_rating, size: row.size })),
  };
  if (!storeId.value) storeId.value = result.default_store || "";
  check.value = null;
  if (result._document.docstatus < 2) await runCheck();
}
async function runCheck() {
  if (!activeRecordName.value) return;
  checking.value = true;
  try { check.value = await call(`${API}.check_stock`, { name: activeRecordName.value, warehouse: storeId.value }); }
  catch (e) { check.value = null; }
  finally { checking.value = false; }
}

function projectChanged() { form.value.site = ""; form.value.contractor_assignment = ""; }
function selectSite() {
  const site = (options.value.sites || []).find(row => row.name === form.value.site);
  form.value.contractor_assignment = "";
  if (!site) return;
  form.value.company = site.company || form.value.company;
  form.value.project = site.project || form.value.project;
}
function selectContractor() {
  const assignment = (options.value.contractors || []).find(row => row.name === form.value.contractor_assignment);
  if (!assignment) return;
  form.value.company = assignment.company || form.value.company;
  form.value.project = assignment.project || form.value.project;
  form.value.site = assignment.site || form.value.site;
}

function attributeValues(field, row, priorFields = []) {
  const values = (options.value.items || [])
    .filter(item => priorFields.every(key => !row[key] || String(item[key] || "") === String(row[key])))
    .map(item => item[field])
    .filter(value => value !== null && value !== undefined && value !== "");
  return [...new Set(values.map(String))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
}
function filteredItems(row) {
  return (options.value.items || []).filter(item => ["material_type", "category", "sub_category", "moc", "pressure_rating", "size"].every(key => !row[key] || String(item[key] || "") === String(row[key])));
}
function clearItem(row) { row.item_code = ""; row.uom = ""; }
// Once Type / Sub Category / MOC / Class / Size leave exactly one item, the Item fills in by itself.
const ITEM_CASCADE = ["material_type", "category", "moc", "sub_category", "pressure_rating", "size"];
function resetItem(row, changedField = "") {
  clearItem(row);
  // a new Type makes the earlier Sub Category / MOC / Class / Size choices stale
  if (changedField === "material_type") ["category", "moc", "sub_category", "pressure_rating", "size"].forEach(field => { row[field] = ""; });
  else if (ITEM_CASCADE.indexOf(changedField) > 0) {
    // a later choice that is no longer one of the narrowed options (a Size after a new Sub Category, say) is cleared
    const start = ITEM_CASCADE.indexOf(changedField);
    ITEM_CASCADE.slice(start + 1).forEach((field, index) => {
      if (row[field] && !attributeValues(field, row, ITEM_CASCADE.slice(0, start + 1 + index)).includes(String(row[field]))) row[field] = "";
    });
  }
  const matches = filteredItems(row);
  if (matches.length !== 1) return;
  row.item_code = matches[0].item_code || matches[0].name;
  itemChanged(row);
}
function itemChanged(row) {
  const item = (options.value.items || []).find(entry => (entry.item_code || entry.name) === row.item_code);
  if (!item) return;
  if (form.value.items.some(other => other !== row && other.item_code === row.item_code)) {
    window.frappe.show_alert({ message: "This item is already in the request. Increase its quantity instead.", indicator: "orange" }, 6);
    clearItem(row);
    return;
  }
  row.uom = item.stock_uom || row.uom;
  row.material_type = item.material_type || row.material_type;
  row.category = item.category || "";
  row.sub_category = item.sub_category || "";
  row.moc = item.moc || "";
  row.pressure_rating = item.pressure_rating || "";
  row.size = item.size || "";
}
function addItem() { form.value.items.push(blankItem()); }
function removeItem(index) { if (form.value.items.length > 1) form.value.items.splice(index, 1); }

async function save(action) {
  error.value = "";
  const rows = (form.value.items || []).filter(row => row.item_code);
  if (!form.value.company || !form.value.project || !form.value.contractor_assignment) { error.value = "Please fill Project and Contractor."; return; }
  if (!rows.length || rows.some(row => !(Number(row.qty) > 0))) { error.value = "Add at least one item and enter a quantity greater than zero for every item."; return; }
  saving.value = true;
  try {
    const result = await call(`${API}.save_request`, { payload: JSON.stringify({ ...form.value, items: rows }), action, record_name: activeRecordName.value });
    window.frappe.show_alert({ message: `${result.name} ${action === "submit" ? "submitted" : "saved as Draft"}`, indicator: "green" }, 7);
    emit("saved", result);
  } catch (e) { error.value = "Material Request could not be saved. Please check the entries and permissions."; }
  finally { saving.value = false; }
}
function deleteMessage() {
  const info = documentInfo.value;
  if (info?.docstatus !== 2) return "Delete this Draft Material Request permanently?";
  const copies = info.amended_copies || [];
  return "Delete this Cancelled Material Request permanently?" + (copies.length ? ` Its amended copy ${copies.join(", ")} stays; only the link to this document is removed.` : "");
}
async function runAction(action) {
  const prompts = { delete: deleteMessage(), cancel: "Cancel this Material Request?", reopen: "Reopen this Material Request?" };
  if (prompts[action] && !await confirmAction(prompts[action])) return;
  const reason = action === "close" ? await askReason() : "";
  saving.value = true; error.value = "";
  try {
    const result = await call(`${API}.run_request_action`, { name: activeRecordName.value, action, reason });
    if (result.deleted) {
      window.frappe.show_alert({ message: `${result.name} deleted`, indicator: "green" }, 6);
      emit("saved", result);
      return;
    }
    await loadRecord();
    window.frappe.show_alert({ message: `${activeRecordName.value} ${action === "close" ? "closed" : action === "reopen" ? "reopened" : "cancelled"}`, indicator: "green" }, 6);
  } catch (e) { error.value = `Material Request ${action} could not be completed. Please check the linked documents and permissions.`; }
  finally { saving.value = false; }
}
async function startFromStock(method, pageKey, failure) {
  saving.value = true; error.value = "";
  try {
    setPrefill(pageKey, await call(`${API}.${method}`, { name: activeRecordName.value, warehouse: storeId.value }));
    emit("navigate", pageKey);
  } catch (e) { error.value = failure; }
  finally { saving.value = false; }
}
function startIssue() { return startFromStock("get_issue_prefill", "material-issue", "Material Issue could not be prepared. Please check the stock and the request status."); }
function startInward() { return startFromStock("get_inward_prefill", "material-inward", "Material Inward could not be prepared. Please check the stock and the request status."); }
function openLinked(row) { emit("navigate", row.page, row.name); }
function printDocument() {
  const query = new URLSearchParams({ doctype: "CMR Material Request", name: activeRecordName.value, format: "Standard", no_letterhead: "0", trigger_print: "1" });
  window.open(`/printview?${query.toString()}`, "_blank", "noopener");
}

onMounted(load);
</script>

<template>
  <section class="cmr-modern-form mr-form" :class="{ 'cmr-with-side': activeRecordName }">
    <div class="cmr-form-toolbar">
      <div>
        <button class="cmr-back-link" type="button" @click="emit('close')">← Back</button>
        <h2>{{ heading }}</h2>
        <p class="cmr-backend-document-label"><b v-if="activeRecordName">{{ activeRecordName }}</b><span v-if="activeRecordName"> • </span>Contractor request - stock check, issue and inward</p>
      </div>
      <div v-if="!loading" class="cmr-form-actions">
        <template v-if="isDraft">
          <button v-if="documentInfo?.can_delete" class="cmr-button danger" type="button" :disabled="saving" @click="runAction('delete')">Delete</button>
          <button v-if="!documentInfo || documentInfo.can_write" class="cmr-button" type="button" :disabled="saving" @click="save('draft')">Save Draft</button>
          <button v-if="!documentInfo || documentInfo.can_submit" class="cmr-button primary" type="button" :disabled="saving" @click="save('submit')">{{ saving ? 'Saving…' : 'Submit Request' }}</button>
        </template>
        <template v-else>
          <button class="cmr-button" type="button" :disabled="saving" @click="printDocument">Print</button>
          <button v-if="canAct && documentInfo.can_write" class="cmr-button" type="button" :disabled="saving" @click="runAction('close')">Close Request</button>
          <button v-if="isSubmitted && isClosed && documentInfo.can_write" class="cmr-button" type="button" :disabled="saving" @click="runAction('reopen')">Reopen</button>
          <button v-if="isSubmitted && documentInfo.can_cancel" class="cmr-button danger" type="button" :disabled="saving" @click="runAction('cancel')">Cancel</button>
          <button v-if="documentInfo.docstatus === 2 && documentInfo.can_delete" class="cmr-button danger" type="button" :disabled="saving" @click="runAction('delete')">Delete</button>
        </template>
      </div>
    </div>
    <div class="cmr-form-layout"><div class="cmr-form-main">
    <div class="cmr-native-note"><span>♦</span>A request does not move stock. Material Issue and Material Inward are created from it, and its status follows them.</div>
    <div v-if="documentInfo && record" class="cmr-document-state">
      <div><b>{{ activeRecordName }}</b><small>Material Request • Requested by {{ record.requested_by || '—' }} • Last updated {{ documentInfo.modified }}</small></div>
      <span class="mr-pill" :class="`mr-pill-${statusKey}`">{{ statusLabel }}</span>
      <p v-if="isClosed">Closed{{ record.close_reason ? ': ' + record.close_reason : '' }}</p>
    </div>
    <div v-if="loading" class="cmr-form-message">Loading request…</div>
    <div v-if="error" class="cmr-form-message error">{{ error }}</div>

    <template v-if="!loading">
      <fieldset class="cmr-document-fields" :disabled="!isDraft">
        <div class="cmr-form-section">
          <div class="cmr-section-title"><span>1</span><div><b>Request Details</b><small>Who needs the material and for which site</small></div></div>
          <div class="cmr-form-grid">
            <label><span>Request Date *</span><input v-model="form.request_date" type="date" /></label>
            <label><span>Company *</span><SearchSelect v-model="form.company" :options="options.companies" :disabled="true" placeholder="Search company…" /></label>
            <label><span>Project *</span><SearchSelect v-model="form.project" :options="options.projects" label-key="project_name" placeholder="Search project…" @change="projectChanged" /></label>
            <label><span>Site</span><SearchSelect v-model="form.site" :options="filteredSites" label-key="site_name" secondary-key="project" placeholder="Search site..." @change="selectSite" /></label>
            <label><span>Contractor *</span><SearchSelect v-model="form.contractor_assignment" :options="filteredContractors" label-key="contractor" secondary-key="name" placeholder="Search contractor…" @change="selectContractor" /></label>
            <label><span>Required By</span><input v-model="form.required_by" type="date" :min="form.request_date" /></label>
          </div>
        </div>

        <div v-if="isDraft" class="cmr-form-section">
          <div class="cmr-section-title"><span>2</span><div><b>Material Items</b><small>Items and quantities the contractor needs</small></div><button class="cmr-button" type="button" @click="addItem">+ Add Item</button></div>
          <div class="cmr-segment-cards">
            <div v-for="(row, i) in form.items" :key="i" class="cmr-segment-card">
              <div class="cmr-segment-card-head"><b>Item {{ i + 1 }}</b><button class="cmr-remove" type="button" @click="removeItem(i)">×</button></div>
              <div class="cmr-form-grid">
                <label><span>Type</span><select v-model="row.material_type" @change="resetItem(row, 'material_type')"><option value="">All</option><option v-for="value in attributeValues('material_type', row)" :key="value">{{ value }}</option></select></label>
                <label><span>Category</span><select v-model="row.category" :disabled="!!row.item_code" @change="resetItem(row, 'category')"><option value="">All</option><option v-for="value in attributeValues('category', row, ['material_type'])" :key="value">{{ value }}</option></select></label>
                <label><span>MOC</span><select v-model="row.moc" :disabled="!!row.item_code" @change="resetItem(row, 'moc')"><option value="">All</option><option v-for="value in attributeValues('moc', row, ['material_type','category'])" :key="value">{{ value }}</option></select></label>
                <label><span>Sub Category</span><select v-model="row.sub_category" :disabled="!!row.item_code" @change="resetItem(row, 'sub_category')"><option value="">All</option><option v-for="value in attributeValues('sub_category', row, ['material_type','category','moc'])" :key="value">{{ value }}</option></select></label>
                <label><span>Class</span><select v-model="row.pressure_rating" :disabled="!!row.item_code" @change="resetItem(row, 'pressure_rating')"><option value="">All</option><option v-for="value in attributeValues('pressure_rating', row, ['material_type', 'category', 'sub_category', 'moc'])" :key="value">{{ value }}</option></select></label>
                <label><span>Size</span><select v-model="row.size" :disabled="!!row.item_code" @change="resetItem(row, 'size')"><option value="">All</option><option v-for="value in attributeValues('size', row, ['material_type', 'category', 'sub_category', 'moc', 'pressure_rating'])" :key="value" :value="value">{{ value }}</option></select></label>
                <label><span>Qty *</span><input v-model.number="row.qty" type="number" min="0.001" step="0.001" /></label>
                <label><span>Item *</span><SearchSelect v-model="row.item_code" :options="filteredItems(row)" value-key="item_code" label-key="item_name" secondary-key="item_code" placeholder="Search item…" @change="itemChanged(row)" /></label>
                <label><span>UOM</span><input v-model="row.uom" readonly /></label>
              </div>
            </div>
          </div>
          <div class="cmr-section-summary"><span>Total Quantity</span><strong>{{ totalQty }}</strong></div>
        </div>
      </fieldset>

      <div v-if="showStock" class="cmr-form-section">
        <div class="cmr-section-title"><span>{{ isDraft ? 3 : 2 }}</span><div><b>Stock Check</b><small>See what the store holds for this request, then issue it or bring the shortfall in first</small></div></div>
        <div class="mr-store">
          <label><span>Check stock in store</span><SearchSelect v-model="storeId" :options="stores" value-key="name" label-key="label" placeholder="Select store…" @change="runCheck" /></label>
          <span v-if="checking" class="mr-store-hint">Checking stock…</span>
        </div>
        <div v-if="banner" class="mr-banner" :class="banner.kind">{{ banner.text }}</div>
        <div class="cmr-return-table-wrap">
          <table class="cmr-return-table mr-table">
            <thead><tr><th>Item</th><th>Size</th><th>UOM</th><th class="mr-num">Requested</th><th class="mr-num">Issued</th><th class="mr-num">Pending</th><th class="mr-num">In Store</th><th class="mr-num">Shortfall</th><th>Stock</th></tr></thead>
            <tbody>
              <tr v-for="row in stockRows" :key="row.item_code">
                <td><b>{{ row.item_name || row.item_code }}</b><small>{{ row.item_code }}</small></td>
                <td>{{ row.size || '—' }}</td>
                <td>{{ row.uom }}</td>
                <td class="mr-num">{{ fmt(row.requested) }}</td>
                <td class="mr-num">{{ fmt(row.issued) }}</td>
                <td class="mr-num"><b>{{ fmt(row.pending) }}</b></td>
                <td class="mr-num">{{ row.available === null ? '—' : fmt(row.available) }}<small v-if="row.other_stores?.length" class="mr-other">Elsewhere: {{ row.other_stores.map(entry => `${entry.label} ${fmt(entry.qty)}`).join(', ') }}</small></td>
                <td class="mr-num">{{ row.available === null || row.pending <= 0 ? '—' : fmt(row.short) }}</td>
                <td><span class="mr-chip" :class="chip(row).kind">{{ chip(row).text }}</span></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="canAct" class="mr-actions">
          <button class="cmr-button" type="button" :disabled="saving || checking || !check?.needs_inward" @click="startInward">Create Material Inward for Shortfall</button>
          <button class="cmr-button primary" type="button" :disabled="saving || checking || !check?.can_issue" @click="startIssue">Issue Material</button>
        </div>
        <p v-else-if="isDraft" class="mr-hint">Submit the request to issue material against it.</p>
      </div>

      <div v-if="record?.links?.length" class="cmr-form-section">
        <div class="cmr-section-title"><span>{{ isDraft ? 4 : 3 }}</span><div><b>Linked Documents</b><small>Material issued or received against this request</small></div></div>
        <div class="mr-links">
          <button v-for="row in record.links" :key="row.name" type="button" @click="openLinked(row)"><b>{{ row.name }}</b><span>{{ row.label }} · {{ row.date }} · {{ docLabel(row.docstatus) }}</span></button>
        </div>
      </div>

      <fieldset class="cmr-document-fields" :disabled="!isDraft">
        <div class="cmr-form-section"><div class="cmr-section-title"><span>✓</span><div><b>Remarks</b><small>Optional note for the store</small></div></div><label class="cmr-return-remarks"><span>Remarks</span><textarea v-model="form.remarks" rows="3" /></label></div>
      </fieldset>

    </template>
    </div>
    <aside v-if="!loading && activeRecordName && documentInfo" class="cmr-form-side"><ActivityPanel :key="documentInfo.modified" doctype="CMR Material Request" :name="activeRecordName" /></aside>
    </div>
  </section>
</template>

<style scoped>
.mr-store{display:flex;align-items:flex-end;gap:14px;flex-wrap:wrap;padding:14px 16px 4px}.mr-store label{display:flex;flex-direction:column;gap:6px;min-width:280px;color:#475467;font-size:9px;font-weight:600}.mr-store-hint{padding-bottom:10px;color:#667085;font-size:10px}
.mr-banner{margin:10px 16px 0;padding:10px 12px;border:1px solid;border-radius:8px;font-size:10px;font-weight:600}.mr-banner.ok{border-color:#abefc6;background:#ecfdf3;color:#067647}.mr-banner.warn{border-color:#fedf89;background:#fffaeb;color:#b54708}.mr-banner.bad{border-color:#fecdca;background:#fef3f2;color:#b42318}
.mr-table{min-width:900px}.mr-table td{font-size:11px}.mr-table td b{font-size:11px}.mr-table td small{font-size:9px}.mr-table th.mr-num,.mr-table td.mr-num{text-align:right;font-variant-numeric:tabular-nums}.mr-other{display:block;margin-top:2px;color:#667085;font-size:9px;font-weight:400}
.mr-chip{display:inline-flex;padding:3px 9px;border-radius:999px;font-size:9px;font-weight:700;white-space:nowrap}.mr-chip.ok{background:#e7f8f4;color:#0e796d}.mr-chip.warn{background:#fff4e5;color:#a15c00}.mr-chip.bad{background:#fdecef;color:#b4233d}.mr-chip.muted{background:#f2f4f7;color:#667085}
.mr-actions{display:flex;flex-wrap:wrap;justify-content:flex-end;gap:8px;padding:12px 16px;border-top:1px solid #eaecf0;background:#f8faff}.mr-hint{margin:0;padding:12px 16px;color:#667085;font-size:10px}
.mr-links{display:flex;flex-direction:column;gap:6px;padding:14px 16px}.mr-links button{display:flex;align-items:center;justify-content:space-between;gap:12px;width:100%;padding:10px 12px;border:1px solid #e4e7ec;border-radius:8px;background:#fff;text-align:left;cursor:pointer}.mr-links button:hover{background:#faf9ff}.mr-links b{color:#3730a3;font-size:11px}.mr-links span{color:#667085;font-size:10px}
.mr-pill{display:inline-flex;padding:5px 10px;border-radius:999px;font-size:9px;font-weight:750}.mr-pill-draft,.mr-pill-partly{background:#fff4e5;color:#a15c00}.mr-pill-requested{background:#eef4ff;color:#3538cd}.mr-pill-issued{background:#e7f8f4;color:#0e796d}.mr-pill-closed{background:#f2f4f7;color:#475467}.mr-pill-cancelled{background:#fdecef;color:#b4233d}
@media(max-width:640px){.mr-store label{min-width:0;width:100%}.mr-links button{flex-direction:column;align-items:flex-start;gap:3px}}
</style>
