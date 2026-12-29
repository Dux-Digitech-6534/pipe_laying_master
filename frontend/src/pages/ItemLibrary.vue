<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import PageHeader from "../components/common/PageHeader.vue";

// The Item master as an Excel-style grid: edit cells, paste from Excel, then press Save changes.
const props = defineProps({ editable: Boolean });
const emit = defineEmits(["create", "edit"]);
const API = "cmr_pipe_laying_master.api.item_library.";
const BLANK = "__blank__";
const SAVE_CHUNK = 25;

const COLUMNS = [
  { key: "item_code", label: "Item Code", width: 150, readonly: true, sort: "item_code" },
  { key: "item_name", label: "Item Name", width: 240, type: "text", sort: "item_name" },
  { key: "category", label: "Type", width: 82, type: "select", sort: "category" },
  { key: "lib_category", label: "Category", width: 110, type: "select", sort: "lib_category", blank: true },
  { key: "sub_category", label: "Sub Category", width: 165, type: "select", sort: "sub_category", blank: true },
  { key: "moc", label: "MOC", width: 112, type: "select", sort: "moc", blank: true },
  { key: "pressure_rating", label: "Class", width: 80, type: "select", sort: "pressure_rating", blank: true },
  { key: "size", label: "Size", width: 92, type: "text", sort: "size" },
  { key: "uom", label: "UOM", width: 78, type: "list", sort: "uom" },
  { key: "disabled", label: "Active", width: 58, type: "check" },
];
const GRID_MIN_WIDTH = 34 + COLUMNS.reduce((sum, column) => sum + column.width, 0);

const rows = ref([]);
const total = ref(0);
const loading = ref(false);
const saving = ref(false);
const exporting = ref(false);
const error = ref("");
const notice = ref("");
const options = ref({ categories: [], library_categories: [], sub_categories: [], mocs: [], classes: [], uoms: [] });
const filters = reactive({ search: "", category: "", lib_category: "", sub_category: "", moc: "", pressure_rating: "", status: "" });
const page = ref(0);
const pageSize = ref(100);
const sort = ref("item_name");
const direction = ref("asc");
const pending = reactive({}); // item code -> { column: new value }, only what differs from the saved item
const failures = reactive({}); // item code -> why the last save of that row was refused
const known = new Map(); // item code -> the item as last loaded or saved
const tableRef = ref(null);
let searchTimer;

function call(method, args = {}) {
  return new Promise((resolve, reject) => window.frappe.call({ method: API + method, args, callback: r => resolve(r.message), error: reject }));
}

const subCategory = computed(() => Object.fromEntries(options.value.sub_categories.map(entry => [entry.name, entry])));
const filterSubCategories = computed(() => options.value.sub_categories.filter(entry => !filters.category || entry.category === filters.category));
const changeCount = computed(() => Object.keys(pending).length);
const failureList = computed(() => Object.entries(failures));
const pages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)));
const firstRow = computed(() => (total.value ? page.value * pageSize.value + 1 : 0));
const lastRow = computed(() => Math.min(total.value, (page.value + 1) * pageSize.value));

function cell(row, key) {
  const change = pending[row.name];
  return change && key in change ? change[key] : row[key];
}
function isChanged(row, key) {
  const change = pending[row.name];
  return Boolean(change) && key in change;
}

function setCell(row, key, value) {
  const base = known.get(row.name) || row;
  const next = { ...(pending[row.name] || {}) };
  const put = (field, entry) => { if (String(entry ?? "") === String(base[field] ?? "")) delete next[field]; else next[field] = entry; };
  put(key, value);
  if (key === "category") {
    // a Sub Category belongs to one Category, so a different Category clears it
    const sub = "sub_category" in next ? next.sub_category : base.sub_category;
    if (sub && subCategory.value[sub] && subCategory.value[sub].category !== value) put("sub_category", "");
  }
  if (Object.keys(next).length) pending[row.name] = next;
  else delete pending[row.name];
  delete failures[row.name];
}

function listFor(row, key) {
  const current = cell(row, key);
  let list = [];
  if (key === "category") list = options.value.categories.map(value => ({ value, label: value }));
  else if (key === "lib_category") list = options.value.library_categories.map(value => ({ value, label: value }));
  else if (key === "moc") list = options.value.mocs.map(value => ({ value, label: value }));
  else if (key === "pressure_rating") list = options.value.classes.map(value => ({ value, label: value }));
  else if (key === "sub_category") {
    const category = cell(row, "category");
    list = options.value.sub_categories.filter(entry => entry.category === category && (entry.enabled || entry.name === current)).map(entry => ({ value: entry.name, label: entry.subcategory_name }));
  }
  if (current && !list.some(entry => entry.value === current)) list = [{ value: current, label: key === "sub_category" ? (subCategory.value[current]?.subcategory_name || current) : current }, ...list];
  return list;
}

async function loadOptions() {
  try { options.value = await call("get_item_library_options"); }
  catch (e) { error.value = "Could not load the dropdown lists. Please check permissions and connection."; }
}

let loadSeq = 0;
async function load() {
  const seq = ++loadSeq; // only the newest request may fill the grid
  loading.value = true;
  error.value = "";
  try {
    const result = await call("get_item_library", { ...filters, start: page.value * pageSize.value, page_length: pageSize.value, sort: sort.value, direction: direction.value });
    if (seq !== loadSeq) return;
    rows.value = result.records || [];
    total.value = result.total || 0;
    // keep the copy a pending edit started from, so a change made by someone else is noticed when saving
    for (const record of rows.value) if (!pending[record.name] || !known.has(record.name)) known.set(record.name, { ...record });
  } catch (e) {
    if (seq === loadSeq) error.value = "Could not load the items. Please check permissions and connection.";
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

function sortBy(column) {
  if (!column.sort) return;
  if (sort.value === column.sort) direction.value = direction.value === "asc" ? "desc" : "asc";
  else { sort.value = column.sort; direction.value = "asc"; }
  page.value = 0;
  load();
}
function go(delta) {
  const next = page.value + delta;
  if (next < 0 || next >= pages.value) return;
  page.value = next;
  load();
}
function clearFilters() {
  Object.assign(filters, { search: "", category: "", lib_category: "", sub_category: "", moc: "", pressure_rating: "", status: "" });
}

watch(() => [filters.category, filters.lib_category, filters.moc, filters.pressure_rating, filters.status, filters.sub_category, pageSize.value], () => { page.value = 0; load(); });
watch(() => filters.category, () => {
  if (filters.sub_category && subCategory.value[filters.sub_category] && filters.category && subCategory.value[filters.sub_category].category !== filters.category) filters.sub_category = "";
});
watch(() => filters.search, () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => { page.value = 0; load(); }, 300);
});

function applySaved(result) {
  const changes = pending[result.name] || {};
  const base = known.get(result.name);
  if (base) Object.assign(base, changes, { modified: result.modified });
  rows.value = rows.value.map(row => (row.name === result.name ? { ...row, ...changes, modified: result.modified } : row));
  delete pending[result.name];
  delete failures[result.name];
}

async function saveAll() {
  const names = Object.keys(pending);
  if (!names.length || saving.value) return;
  saving.value = true;
  error.value = "";
  notice.value = "";
  let saved = 0;
  let failed = 0;
  try {
    for (let index = 0; index < names.length; index += SAVE_CHUNK) {
      const chunk = names.slice(index, index + SAVE_CHUNK);
      const result = await call("save_item_library", { changes: JSON.stringify(chunk.map(name => ({ name, modified: known.get(name)?.modified || "", values: { ...pending[name] } }))) });
      for (const item of result.results) {
        if (item.ok) { applySaved(item); saved += 1; } else { failures[item.name] = item.error; failed += 1; }
      }
    }
    notice.value = `${saved} item${saved === 1 ? "" : "s"} saved.` + (failed ? ` ${failed} could not be saved - they are marked red.` : "");
    if (saved) window.frappe.show_alert({ message: `${saved} item${saved === 1 ? "" : "s"} saved`, indicator: failed ? "orange" : "green" }, 5);
  } catch (e) {
    error.value = "Saving stopped. Rows already saved are kept; the rest are still waiting - press Save changes to try again.";
  } finally {
    saving.value = false;
  }
}

function discard() {
  window.frappe.confirm(`Discard the unsaved changes in ${changeCount.value} row${changeCount.value === 1 ? "" : "s"}?`, () => {
    for (const name of Object.keys(pending)) delete pending[name];
    for (const name of Object.keys(failures)) delete failures[name];
    notice.value = "";
  });
}

function leaveGrid(action) {
  if (!changeCount.value) return action();
  window.frappe.confirm(`${changeCount.value} row${changeCount.value === 1 ? " has" : "s have"} unsaved changes. Leaving this grid discards them. Continue?`, action);
}
const openRow = row => props.editable && leaveGrid(() => emit("edit", row.name));
const newItem = () => leaveGrid(() => emit("create"));

// ---- keyboard: Enter / arrows move between cells, Ctrl+D fills down
function focusCell(r, c) {
  const element = tableRef.value?.querySelector(`[data-r="${r}"][data-c="${c}"]`);
  if (!element) return;
  element.focus();
  if (element.select && element.type === "text") element.select();
}
function onKeydown(event) {
  const target = event.target;
  if (target.dataset?.r === undefined) return;
  const r = Number(target.dataset.r);
  const c = Number(target.dataset.c);
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "d") {
    event.preventDefault();
    const above = rows.value[r - 1];
    const row = rows.value[r];
    if (above && row && props.editable) setCell(row, COLUMNS[c].key, cell(above, COLUMNS[c].key));
    return;
  }
  const textual = target.tagName === "INPUT" && target.type === "text";
  if (event.key === "Enter") { event.preventDefault(); focusCell(r + (event.shiftKey ? -1 : 1), c); }
  else if (textual && (event.key === "ArrowDown" || event.key === "ArrowUp")) { event.preventDefault(); focusCell(r + (event.key === "ArrowDown" ? 1 : -1), c); }
}

// ---- paste cells copied from Excel: they fill down and right from the selected cell
function coerce(row, column, raw) {
  const text = raw.trim();
  if (column.type === "text") return { value: text };
  if (column.type === "check") {
    if (/^(yes|true|1|active|y)$/i.test(text)) return { value: 0 };
    if (/^(no|false|0|disabled|inactive|n)$/i.test(text)) return { value: 1 };
    return { skip: true };
  }
  if (column.key === "uom") {
    const match = options.value.uoms.find(value => value.toLowerCase() === text.toLowerCase());
    return match ? { value: match } : { skip: true };
  }
  if (!text) return column.blank ? { value: "" } : { skip: true };
  const match = listFor(row, column.key).find(entry => entry.label.toLowerCase() === text.toLowerCase() || entry.value.toLowerCase() === text.toLowerCase());
  return match ? { value: match.value } : { skip: true };
}
function applyBlock(r0, c0, lines) {
  const editable = COLUMNS.map((column, index) => ({ column, index })).filter(entry => !entry.column.readonly);
  const start = editable.findIndex(entry => entry.index >= c0);
  let done = 0;
  let beyond = 0;
  const skipped = [];
  lines.forEach((values, offset) => {
    const row = rows.value[r0 + offset];
    if (!row) { beyond += 1; return; }
    values.forEach((raw, j) => {
      const target = editable[start + j];
      if (!target) return;
      const result = coerce(row, target.column, raw);
      if (result.skip) { skipped.push(`${row.name} - ${target.column.label} "${raw.trim()}"`); return; }
      setCell(row, target.column.key, result.value);
      done += 1;
    });
  });
  notice.value = `Pasted ${done} cell${done === 1 ? "" : "s"}.` + (skipped.length ? ` ${skipped.length} skipped because the value is not in the list: ${skipped.slice(0, 3).join("; ")}${skipped.length > 3 ? "..." : ""}.` : "") + (beyond ? ` ${beyond} pasted row${beyond === 1 ? " was" : "s were"} below this page and ignored.` : "");
}
function onPaste(event) {
  const target = event.target;
  if (target.dataset?.r === undefined || !props.editable) return;
  const text = (event.clipboardData?.getData("text") || "").replace(/\r/g, "").replace(/\n+$/, "");
  if (!text.includes("\t") && !text.includes("\n")) return; // one value: the normal paste
  event.preventDefault();
  applyBlock(Number(target.dataset.r), Number(target.dataset.c), text.split("\n").map(line => line.split("\t")));
}

// ---- export what the filters show, as a CSV file Excel opens
function csvCell(value) { return `"${String(value ?? "").replace(/"/g, '""')}"`; }
async function exportCsv() {
  exporting.value = true;
  error.value = "";
  try {
    const result = await call("get_item_library", { ...filters, start: 0, page_length: 5000, sort: sort.value, direction: direction.value });
    const lines = [["Item Code", "Item Name", "Type", "Category", "Sub Category", "MOC", "Class", "Size", "UOM", "Active"]];
    for (const item of result.records) lines.push([item.name, item.item_name, item.category, item.lib_category, subCategory.value[item.sub_category]?.subcategory_name || item.sub_category, item.moc, item.pressure_rating, item.size, item.uom, item.disabled ? "No" : "Yes"]);
    const blob = new Blob(["﻿" + lines.map(line => line.map(csvCell).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `Item_Library_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 4000);
    notice.value = `${result.records.length} items exported (saved values; unsaved edits are not included).`;
  } catch (e) {
    error.value = "Could not export. Please try again.";
  } finally {
    exporting.value = false;
  }
}

function warnBeforeClosing(event) {
  if (!changeCount.value) return;
  event.preventDefault();
  event.returnValue = "";
}
onMounted(async () => {
  window.addEventListener("beforeunload", warnBeforeClosing);
  await loadOptions();
  await load();
});
onBeforeUnmount(() => window.removeEventListener("beforeunload", warnBeforeClosing));
</script>

<template>
  <section class="cmr-lib">
    <PageHeader title="Item Library" description="Edit the library like an Excel sheet: change cells (or paste them from Excel), then press Save changes.">
      <template #actions>
        <button class="cmr-button" type="button" :disabled="exporting" @click="exportCsv">{{ exporting ? "Exporting…" : "Export to Excel" }}</button>
        <button class="cmr-button primary" type="button" @click="newItem">+ New Item</button>
      </template>
    </PageHeader>
    <div v-if="notice" class="cmr-form-message success">{{ notice }}</div>
    <div v-if="error" class="cmr-form-message error">{{ error }}</div>
    <div v-if="failureList.length" class="cmr-form-message error cmr-lib-failures">
      <b>{{ failureList.length }} row{{ failureList.length === 1 ? "" : "s" }} not saved</b>
      <div v-for="[name, reason] in failureList.slice(0, 4)" :key="name"><code>{{ name }}</code> {{ reason }}</div>
      <div v-if="failureList.length > 4">…and {{ failureList.length - 4 }} more (marked red in the grid).</div>
    </div>

    <div class="cmr-lib-toolbar">
      <div class="cmr-lib-search"><span>⌕</span><input v-model="filters.search" placeholder="Search item code, name or size…" /></div>
      <select v-model="filters.category" class="cmr-lib-filter" aria-label="Type"><option value="">All types</option><option v-for="value in options.categories" :key="value" :value="value">{{ value }}</option></select>
      <select v-model="filters.lib_category" class="cmr-lib-filter" aria-label="Category"><option value="">All categories</option><option :value="BLANK">(blank)</option><option v-for="value in options.library_categories" :key="value" :value="value">{{ value }}</option></select>
      <select v-model="filters.sub_category" class="cmr-lib-filter" aria-label="Sub Category"><option value="">All sub categories</option><option :value="BLANK">(blank)</option><option v-for="entry in filterSubCategories" :key="entry.name" :value="entry.name">{{ entry.subcategory_name }}</option></select>
      <select v-model="filters.moc" class="cmr-lib-filter" aria-label="MOC"><option value="">All MOC</option><option :value="BLANK">(blank)</option><option v-for="value in options.mocs" :key="value" :value="value">{{ value }}</option></select>
      <select v-model="filters.pressure_rating" class="cmr-lib-filter" aria-label="Class"><option value="">All classes</option><option :value="BLANK">(blank)</option><option v-for="value in options.classes" :key="value" :value="value">{{ value }}</option></select>
      <select v-model="filters.status" class="cmr-lib-filter" aria-label="Status"><option value="">Active and disabled</option><option value="active">Active only</option><option value="disabled">Disabled only</option></select>
      <button class="cmr-lib-link" type="button" @click="clearFilters">Clear filters</button>
    </div>
    <p class="cmr-lib-tip">Tab, Enter and the arrow keys move between cells · Ctrl+D fills the cell above downwards · paste cells copied from Excel · changed cells stay yellow until you save.</p>

    <div v-if="changeCount" class="cmr-lib-changes">
      <b>{{ changeCount }} row{{ changeCount === 1 ? "" : "s" }} changed</b><span>not saved yet</span>
      <span class="cmr-lib-spacer"></span>
      <button class="cmr-button small" type="button" :disabled="saving" @click="discard">Discard</button>
      <button class="cmr-button primary small" type="button" :disabled="saving" @click="saveAll">{{ saving ? "Saving…" : "Save changes" }}</button>
    </div>

    <div class="cmr-lib-wrap" :class="{ busy: saving }">
      <table ref="tableRef" class="cmr-lib-grid" :style="{ minWidth: GRID_MIN_WIDTH + 'px' }" @keydown="onKeydown" @paste="onPaste">
        <colgroup><col style="width:34px" /><col v-for="column in COLUMNS" :key="column.key" :style="{ width: column.width + 'px' }" /></colgroup>
        <thead>
          <tr>
            <th class="cmr-lib-open"></th>
            <th v-for="column in COLUMNS" :key="column.key" :class="[`col-${column.key}`, { sortable: column.sort, sticky: column.key === 'item_code' }]" @click="sortBy(column)">{{ column.label }}<i v-if="sort === column.sort" class="cmr-lib-sort">{{ direction === "asc" ? "▲" : "▼" }}</i></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, r) in rows" :key="row.name" :class="{ dirty: pending[row.name], failed: failures[row.name] }" :title="failures[row.name] || ''">
            <td class="cmr-lib-open"><button v-if="editable" type="button" title="Open the full form" @click="openRow(row)">✎</button></td>
            <td v-for="(column, c) in COLUMNS" :key="column.key" :class="[`col-${column.key}`, { changed: isChanged(row, column.key), sticky: column.key === 'item_code' }]">
              <span v-if="column.readonly" class="cmr-lib-code" :title="row.name">{{ row.name }}</span>
              <input v-else-if="column.type === 'text'" type="text" :data-r="r" :data-c="c" :value="cell(row, column.key)" :disabled="!editable" @input="setCell(row, column.key, $event.target.value)" />
              <input v-else-if="column.type === 'list'" type="text" list="cmr-lib-uoms" :data-r="r" :data-c="c" :value="cell(row, column.key)" :disabled="!editable" @change="setCell(row, column.key, $event.target.value.trim())" />
              <label v-else-if="column.type === 'check'" class="cmr-lib-tick"><input type="checkbox" :data-r="r" :data-c="c" :checked="!cell(row, 'disabled')" :disabled="!editable" @change="setCell(row, 'disabled', $event.target.checked ? 0 : 1)" /></label>
              <select v-else :data-r="r" :data-c="c" :value="cell(row, column.key)" :disabled="!editable" @change="setCell(row, column.key, $event.target.value)">
                <option v-if="column.blank" value=""></option>
                <option v-for="entry in listFor(row, column.key)" :key="entry.value" :value="entry.value">{{ entry.label }}</option>
              </select>
            </td>
          </tr>
          <tr v-if="!loading && !rows.length"><td :colspan="COLUMNS.length + 1" class="cmr-lib-empty">No items match these filters.</td></tr>
        </tbody>
      </table>
      <datalist id="cmr-lib-uoms"><option v-for="value in options.uoms" :key="value" :value="value"></option></datalist>
      <div v-if="loading" class="cmr-lib-loading">Loading items…</div>
    </div>

    <div class="cmr-lib-pager">
      <span>Items {{ firstRow }}–{{ lastRow }} of {{ total }}</span>
      <span class="cmr-lib-spacer"></span>
      <label>Rows per page <select v-model.number="pageSize"><option :value="50">50</option><option :value="100">100</option><option :value="200">200</option><option :value="500">500</option></select></label>
      <button class="cmr-button small" type="button" :disabled="page === 0 || loading" @click="go(-1)">← Previous</button>
      <span>Page {{ page + 1 }} of {{ pages }}</span>
      <button class="cmr-button small" type="button" :disabled="page + 1 >= pages || loading" @click="go(1)">Next →</button>
    </div>
  </section>
</template>

<style scoped>
.cmr-lib{max-width:1560px;margin:0 auto 36px}.cmr-form-message{margin-bottom:12px}
.cmr-lib-failures b{display:block;margin-bottom:4px}.cmr-lib-failures code{padding:1px 5px;border-radius:5px;background:rgba(0,0,0,.06);font-size:9.5px}
.cmr-lib-toolbar{margin-bottom:8px;padding:10px;display:flex;flex-wrap:wrap;align-items:center;gap:8px;border:1px solid #e4e7ec;border-radius:12px;background:#fff}
.cmr-lib-search{position:relative;flex:1 1 260px;min-width:200px}.cmr-lib-search span{position:absolute;left:12px;top:50%;transform:translateY(-50%);color:#8b94a7}.cmr-lib-search input{width:100%;height:36px;padding:0 12px 0 32px;border:1px solid #d7dce5;border-radius:8px;outline:none;color:#151827;background:#fff;font-size:11px}.cmr-lib-search input:focus{border-color:#5c4de6;box-shadow:0 0 0 3px rgba(92,77,230,.12)}
.cmr-lib-filter{height:36px;max-width:170px;padding:0 8px;border:1px solid #d7dce5;border-radius:8px;background:#fff;color:#344054;font-size:11px}
.cmr-lib-link{border:0;background:none;color:#5c4de6;font-size:11px;font-weight:700;cursor:pointer;white-space:nowrap}.cmr-lib-link:hover{text-decoration:underline}
.cmr-lib-tip{margin:0 2px 10px;color:#667085;font-size:10px}
.cmr-lib-changes{position:sticky;top:0;z-index:6;margin-bottom:10px;padding:9px 14px;display:flex;align-items:center;gap:10px;border:1px solid #f1d27a;border-radius:10px;background:#fff8e1;color:#7a5b00;font-size:11px;box-shadow:0 4px 14px rgba(122,91,0,.12)}
.cmr-lib-spacer{flex:1}
.cmr-lib-wrap{position:relative;overflow:auto;max-height:calc(100vh - 380px);min-height:280px;border:1px solid #cfd4dc;border-radius:10px;background:#fff}.cmr-lib-wrap.busy{opacity:.65;pointer-events:none}
.cmr-lib-grid{width:100%;table-layout:fixed;border-collapse:separate;border-spacing:0;font-size:11px}
.cmr-lib-grid th{position:sticky;top:0;z-index:3;padding:8px;border-bottom:1px solid #cfd4dc;border-right:1px solid #dde1e8;background:#eef1f6;color:#475467;font-size:9.5px;font-weight:700;text-align:left;text-transform:uppercase;letter-spacing:.04em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;user-select:none}
.cmr-lib-grid th.sortable{cursor:pointer}.cmr-lib-grid th.sortable:hover{background:#e4e8f0}.cmr-lib-sort{margin-left:5px;font-size:8px;font-style:normal;color:#5c4de6}
.cmr-lib-grid td{height:30px;padding:0;border-bottom:1px solid #e6e9ef;border-right:1px solid #eceff4;background:#fff}
.cmr-lib-grid td.sticky,.cmr-lib-grid th.sticky{position:sticky;left:34px;z-index:2;box-shadow:1px 0 0 #d0d5dd}.cmr-lib-grid th.sticky{z-index:4}
.cmr-lib-grid .cmr-lib-open{position:sticky;left:0;z-index:2;width:34px;min-width:34px;text-align:center;background:#f8f9fb}.cmr-lib-grid th.cmr-lib-open{z-index:4;background:#eef1f6}
.cmr-lib-open button{width:34px;height:30px;border:0;background:none;color:#98a2b3;font-size:13px;cursor:pointer}.cmr-lib-open button:hover{color:#5c4de6}
.cmr-lib-code{display:block;max-width:240px;padding:0 8px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#475467;font-size:10.5px}
.cmr-lib-grid td input[type="text"],.cmr-lib-grid td select{display:block;width:100%;height:30px;min-height:0;margin:0;padding:0 8px;border:0;border-radius:0;background:transparent;color:#101828;font:inherit;font-size:11px;box-shadow:none;outline:none}
.cmr-lib-grid td input[type="text"]:focus,.cmr-lib-grid td select:focus{background:#fff;box-shadow:inset 0 0 0 2px #5c4de6}
.cmr-lib-grid td input:disabled,.cmr-lib-grid td select:disabled{color:#667085;cursor:default}
.cmr-lib-tick{display:flex;align-items:center;justify-content:center;height:30px;margin:0;cursor:pointer}.cmr-lib-tick input{width:15px;height:15px;margin:0;accent-color:#5c4de6}
.cmr-lib-grid tbody tr:hover td{background:#f8f7ff}.cmr-lib-grid tbody tr:hover td.sticky{background:#f8f7ff}
.cmr-lib-grid td.changed,.cmr-lib-grid tbody tr:hover td.changed{background:#fff3b8}
.cmr-lib-grid tr.failed td,.cmr-lib-grid tr.failed:hover td{background:#ffe9e7}.cmr-lib-grid tr.failed td.changed{background:#ffd9d5}
.col-disabled{text-align:center}
.cmr-lib-empty{padding:44px!important;text-align:center;color:#98a2b3}.cmr-lib-loading{padding:14px;text-align:center;color:#98a2b3;font-size:11px}
.cmr-lib-pager{margin-top:10px;padding:9px 12px;display:flex;flex-wrap:wrap;align-items:center;gap:10px;border:1px solid #e4e7ec;border-radius:10px;background:#fff;color:#475467;font-size:11px}.cmr-lib-pager label{display:flex;align-items:center;gap:6px}.cmr-lib-pager select{height:30px;padding:0 6px;border:1px solid #d7dce5;border-radius:7px;background:#fff;font-size:11px}
@media(max-width:700px){.cmr-lib-filter{max-width:none;flex:1 1 140px}.cmr-lib-wrap{max-height:none}}
</style>
