<script setup>
import { computed, onMounted, ref, watch } from "vue";
import PageHeader from "../components/common/PageHeader.vue";
import { activeProject } from "../projectContext.js";

const props = defineProps({ pageKey: String, title: String, description: String });
const records = ref([]);
const total = ref(0);
const search = ref("");
const source = ref("");
const loading = ref(false);
const error = ref("");
let searchTimer;

const ACTIVE_STATUSES = ["Approved", "Completed", "Submitted"];

const columns = computed(() => ({
  "pipe-register": [
    { key: "name", label: "Document" },
    { key: "project", label: "Project" },
    { key: "site", label: "Site" },
    { key: "laying_date", label: "Date" },
    { key: "type_of_work", label: "Type of Work" },
    { key: "contractor_assignment", label: "Contractor" },
    { key: "status", label: "Status", status: true },
  ],
  "material-movement": [
    { key: "name", label: "Document" },
    { key: "stock_entry_type", label: "Movement Type" },
    { key: "custom_cmr_site", label: "Site" },
    { key: "item_code", label: "Item Code" },
    { key: "item_name", label: "Item Name" },
    { key: "qty", label: "Quantity", number: true },
    { key: "uom", label: "UOM" },
    { key: "from_warehouse", label: "From Store" },
    { key: "to_warehouse", label: "To Store" },
    { key: "posting_date", label: "Date" },
  ],
  "material-stock": [
    { key: "item_code", label: "Item Code" },
    { key: "item_name", label: "Item Name" },
    { key: "warehouse", label: "Store" },
    { key: "actual_qty", label: "Quantity", number: true },
    { key: "stock_uom", label: "UOM" },
    { key: "purchase_qty", label: "Received · Purchase", number: true },
    { key: "handover_qty", label: "Received · Handover", number: true },
  ],
  "inward-register": [
    { key: "name", label: "Document" },
    { key: "posting_date", label: "Date" },
    { key: "receipt_source", label: "Source" },
    { key: "supplier", label: "Party" },
    { key: "custom_cmr_site", label: "Site" },
    { key: "warehouse", label: "Store" },
    { key: "item_code", label: "Item Code" },
    { key: "item_name", label: "Item Name" },
    { key: "qty", label: "Quantity", number: true },
    { key: "uom", label: "UOM" },
    { key: "unloading_location", label: "Unloading Location", map: true },
  ],
  "contractor-stock": [
    { key: "item_code", label: "Item Code" },
    { key: "item_name", label: "Item Name" },
    { key: "warehouse", label: "Contractor Store" },
    { key: "actual_qty", label: "Quantity", number: true },
    { key: "stock_uom", label: "UOM" },
  ],
  "valve-register": [
    { key: "name", label: "Document" },
    { key: "project", label: "Project" },
    { key: "site", label: "Site" },
    { key: "installation_date", label: "Date" },
    { key: "valve_item", label: "Valve Item" },
    { key: "quantity", label: "Quantity", number: true },
    { key: "status", label: "Status", status: true },
  ],
  "restoration-register": [
    { key: "name", label: "Document" },
    { key: "project", label: "Project" },
    { key: "site", label: "Site" },
    { key: "restoration_date", label: "Date" },
    { key: "restoration_type", label: "Restoration Type" },
    { key: "status", label: "Status", status: true },
  ],
}[props.pageKey] || []));

function call(method, args = {}) {
  return new Promise((resolve, reject) => window.frappe.call({ method, args, callback: r => resolve(r.message), error: reject }));
}

async function load(append = false) {
  loading.value = true;
  error.value = "";
  try {
    const result = await call("cmr_pipe_laying_master.api.entries.get_report_records", {
      report_type: props.pageKey,
      project: activeProject.value,
      search: search.value,
      source: source.value,
      start: append ? records.value.length : 0,
      page_length: 50,
    });
    records.value = append ? [...records.value, ...(result.records || [])] : (result.records || []);
    total.value = result.total || 0;
  } catch (e) {
    error.value = "Could not load records. Please check permissions and connection.";
  } finally {
    loading.value = false;
  }
}

watch([search, source], () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => load(false), 300);
});
watch(() => props.pageKey, () => { search.value = ""; source.value = ""; load(false); });
watch(activeProject, () => load(false));
onMounted(() => load(false));
</script>

<template>
  <section class="cmr-master-list-page">
    <PageHeader :title="title" :description="description" />
    <div class="cmr-master-list-toolbar">
      <div class="cmr-master-search"><span>⌕</span><input v-model="search" :placeholder="`Search ${title.toLowerCase()}...`" /></div>
      <select v-if="pageKey === 'inward-register'" v-model="source" class="cmr-source-filter" aria-label="Receipt source"><option value="">All Sources</option><option value="Purchase">Purchase</option><option value="Client Handover">Client Handover</option></select>
      <span class="cmr-record-count">{{ total }} records</span>
    </div>
    <p v-if="pageKey === 'material-stock'" class="cmr-report-note">Quantity is what the store holds now. Received · Purchase and Received · Handover are everything that came into the store by each source (after supplier returns), so they add up to the total received, not to today's stock.</p>
    <div v-if="error" class="cmr-form-message error">{{ error }}</div>
    <section class="cmr-master-table-card">
      <table class="cmr-master-table">
        <thead><tr><th>#</th><th v-for="column in columns" :key="column.key">{{ column.label }}</th></tr></thead>
        <tbody>
          <tr v-for="(row, index) in records" :key="row.row_key || row.name || `${row.item_code}-${row.warehouse}`">
            <td class="cmr-row-number">{{ index + 1 }}</td>
            <td v-for="column in columns" :key="column.key">
              <span v-if="column.status" class="cmr-status-pill" :class="{ disabled: !ACTIVE_STATUSES.includes(row[column.key]) }">{{ row[column.key] || '—' }}</span>
              <a v-else-if="column.map && row[column.key]" class="cmr-map-link" :href="`https://www.google.com/maps?q=${row[column.key]}`" target="_blank" rel="noopener noreferrer">Map ↗</a>
              <span v-else :class="{ 'cmr-primary-cell': column === columns[0], 'cmr-source-handover': column.key === 'receipt_source' && row.receipt_source === 'Client Handover' }">{{ column.number ? Number(row[column.key] || 0).toFixed(2) : (row[column.key] || '—') }}</span>
            </td>
          </tr>
          <tr v-if="!loading && !records.length"><td :colspan="columns.length + 1" class="cmr-empty-records">No {{ title.toLowerCase() }} records found.</td></tr>
        </tbody>
      </table>
      <div v-if="loading" class="cmr-list-loading">Loading records…</div>
      <div v-if="!loading && records.length < total" class="cmr-load-more"><button class="cmr-button" type="button" @click="load(true)">Load More</button></div>
    </section>
  </section>
</template>

<style scoped>
.cmr-master-list-page{max-width:1180px;margin:0 auto 36px}.cmr-master-list-toolbar{margin-bottom:12px;padding:12px;display:flex;align-items:center;gap:12px;border:1px solid var(--dux-color-border-default,#e4e7ec);border-radius:12px;background:#fff}.cmr-master-search{position:relative;flex:1}.cmr-master-search span{position:absolute;left:13px;top:50%;transform:translateY(-50%);color:#8b94a7}.cmr-master-search input{width:100%;height:42px;padding:0 14px 0 36px;border:1px solid #d7dce5;border-radius:10px;outline:none;color:#151827;background:#fff}.cmr-master-search input:focus{border-color:#5c4de6;box-shadow:0 0 0 3px rgba(92,77,230,.12)}.cmr-record-count{white-space:nowrap;color:#667085;font-size:11px}.cmr-master-table-card{overflow:hidden;border:1px solid #e4e7ec;border-radius:14px;background:#fff;box-shadow:0 8px 24px rgba(16,24,40,.05)}.cmr-master-table{width:100%;border-collapse:collapse}.cmr-master-table th{padding:12px 16px;background:#f8f8fb;color:#7b8497;font-size:9px;font-weight:700;text-align:left;text-transform:uppercase;letter-spacing:.05em}.cmr-master-table td{padding:13px 16px;border-top:1px solid #eceef3;color:#475467;font-size:11px}.cmr-master-table tbody tr:hover{background:#faf9ff}.cmr-row-number{width:54px;color:#98a2b3!important}.cmr-primary-cell{color:#1d2233;font-weight:650}.cmr-map-link{color:#3730a3;font-weight:700;text-decoration:none}.cmr-map-link:hover{text-decoration:underline}.cmr-source-handover{color:#a15c00;font-weight:700}.cmr-source-filter{height:42px;min-width:145px;padding:0 12px;border:1px solid #d7dce5;border-radius:10px;outline:none;background:#fff;color:#151827}.cmr-source-filter:focus{border-color:#5c4de6;box-shadow:0 0 0 3px rgba(92,77,230,.12)}.cmr-report-note{margin:0 0 12px;padding:9px 12px;border:1px solid #e4e7ec;border-radius:10px;background:#fcfcfd;color:#667085;font-size:10px}.cmr-status-pill{display:inline-flex;padding:4px 9px;border-radius:999px;background:#e7f8f4;color:#0e796d;font-size:9px;font-weight:700}.cmr-status-pill.disabled{background:#f2f4f7;color:#667085}.cmr-empty-records,.cmr-list-loading{text-align:center!important;padding:44px!important;color:#98a2b3!important}.cmr-list-loading,.cmr-load-more{padding:14px;text-align:center;border-top:1px solid #eceef3}.cmr-form-message{margin-bottom:12px}@media(max-width:700px){.cmr-master-list-toolbar{align-items:stretch;flex-direction:column}.cmr-master-table-card{overflow:auto}.cmr-master-table{min-width:680px}}
</style>
