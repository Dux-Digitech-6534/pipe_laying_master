<script setup>
import { computed, onMounted, ref, watch } from "vue";
import "../modern-form.css";
import SearchSelect from "../components/forms/SearchSelect.vue";
import ActivityPanel from "../components/common/ActivityPanel.vue";
import { activeProject, projectRestricted } from "../projectContext.js";

const props = defineProps({ pageKey: String, title: String, simpleMasters: Boolean, hierarchyEnabled: { type: Boolean, default: false }, recordName: { type: String, default: "" } });
const emit = defineEmits(["close", "create-master", "saved"]);
const options = ref({});
const form = ref({});
const loading = ref(true);
const saving = ref(false);
const error = ref("");
const success = ref(null);
const isEditing = computed(() => Boolean(props.recordName));
const itemNameTouched = ref(false);
const filteredWarehouses = computed(() => (options.value.warehouses || []).filter(row => !form.value.company || row.company === form.value.company));
const filteredParentWarehouses = computed(() => (options.value.parent_warehouses || []).filter(row => !form.value.company || row.company === form.value.company));
const filteredSites = computed(() => (options.value.sites || []).filter(row => !form.value.project || row.project === form.value.project));
const filteredZones = computed(() => (options.value.zones || []).filter(row => form.value.project && form.value.site && row.project === form.value.project && row.site === form.value.site));
const supplierGroupOptions = computed(() => (options.value.supplier_groups || []).filter(row => !row.contractor_category || row.name === form.value.supplier_group));
const contractorCategoryOptions = computed(() => (options.value.supplier_groups || []).filter(row => row.contractor_category || row.name === form.value.supplier_group));
const partyMoveTarget = computed(() => props.pageKey === "master-supplier" ? "Contractor" : props.pageKey === "master-contractor-party" ? "Supplier" : "");
const MASTER_DOCTYPES = { "master-project": "Project", "master-site": "CMR Site", "master-zone": "CMR Zone", "master-village": "CMR Village", "master-pipe": "CMR Pipe", "master-material": "Item", "master-contractor": "CMR Contractor Assignment", "master-supplier": "Supplier", "master-contractor-party": "Supplier", "master-store": "Warehouse", "master-attributes": "Item Attribute", "master-item-subcategory": "CMR Item Subcategory", "master-contractor-warehouse": "CMR Contractor Warehouse" };
// the three built-in attributes (MOC, Class, Material Type) are field options, not documents
const masterDoctype = computed(() => props.pageKey === "master-attributes" && ["MOC", "Class", "Material Type"].includes(props.recordName) ? "" : (MASTER_DOCTYPES[props.pageKey] || ""));

function reset() {
  success.value = null; error.value = ""; itemNameTouched.value = false;
  const simple = {
    "master-project": { project_name: "" },
    "master-site": { site_name: "", project: "" },
  };
  const forms = {
    "master-project": { project_name: "", company: "", expected_start_date: new Date().toISOString().slice(0, 10), expected_end_date: "", notes: "" },
    "master-site": { site_name: "", company: "", project: "", zone: "", village: "", site_incharge: "", default_warehouse: "", address: "" },
    "master-zone": { zone_name: "", project: "", site: "", enabled: 1 },
    "master-village": { village_name: "", project: "", site: "", zone: "", enabled: 1 },
    "master-pipe": { pipeline_zone: "", pipe_id: "", project: "", diameter: 0, moc: "", pressure_rating: "", material: "", start_node: "", stop_node: "", length: 0, enabled: 1 },
    "master-material": { item_code: "", item_name: "", item_group: "Products", stock_uom: "Nos", is_stock_item: 1, custom_cmr_material_type: "", custom_cmr_sub_category: "", custom_cmr_consumable_type: "", custom_cmr_moc: "", custom_cmr_pressure_rating: "", custom_cmr_size: "", description: "" },
    "master-contractor": { contractor: "", company: "", project: "", site: "", work_type: "Multiple", from_date: new Date().toISOString().slice(0, 10), to_date: "" },
    "master-supplier": { supplier_name: "", supplier_group: "", supplier_type: "Company", mobile_no: "", email_id: "" },
    "master-contractor-party": { supplier_name: "", supplier_group: "", supplier_type: "Company", mobile_no: "", email_id: "", custom_cmr_work_order_no: "" },
    "master-store": { warehouse_name: "", company: "", parent_warehouse: "" },
    "master-attributes": { attribute_name: "", values: "" },
    "master-item-subcategory": { category: "", subcategory_name: "", enabled: 1 },
    "master-contractor-warehouse": { contractor: "", company: "", warehouse: "" },
  };
  form.value = props.simpleMasters && simple[props.pageKey] ? simple[props.pageKey] : (forms[props.pageKey] || {});
  if (activeProject.value && "project" in form.value && !form.value.project) form.value.project = activeProject.value;
}
function call(method, args = {}) { return new Promise((resolve, reject) => window.frappe.call({ method, args, callback: r => resolve(r.message), error: reject })); }
async function load() {
  try {
    options.value = await call("cmr_pipe_laying_master.api.masters.get_master_options");
    if (isEditing.value) {
      form.value = await call("cmr_pipe_laying_master.api.masters.get_master_document", { master_type: props.pageKey, record_name: props.recordName });
    } else if (!form.value.company) {
      form.value.company = options.value.companies?.[0]?.name || "";
    }
  }
  catch (e) { error.value = isEditing.value ? "Could not load the existing record. Please check permissions and try again." : "You do not have permission to manage this ERPNext master."; }
  finally { loading.value = false; }
}
watch(() => form.value.company, company => {
  for (const field of ["contractor_warehouse", "parent_warehouse"]) {
    const rows = field === "parent_warehouse" ? (options.value.parent_warehouses || []) : (options.value.warehouses || []);
    const selected = rows.find(row => row.name === form.value[field]);
    if (selected && company && selected.company !== company) form.value[field] = "";
  }
});
watch(() => form.value.item_code, code => {
  if (props.pageKey === "master-material" && !isEditing.value && !itemNameTouched.value) form.value.item_name = code;
});
function attributeOptions(key, fallback = []) {
  const configured = options.value.item_attributes?.[key] || [];
  return configured.length ? configured : fallback;
}
function selectOptions(key, fallback = []) {
  const configured = options.value.select_options?.[key] || [];
  return configured.length ? configured : fallback;
}
function subcategoryOptions(category) {
  return (options.value.item_subcategories || []).filter(row => row.enabled && (!category || row.category === category));
}
function projectChanged() { form.value.site = ""; form.value.zone = ""; }
function digitsOnly(field) { form.value[field] = (form.value[field] || "").replace(/\D/g, ""); }
function siteChanged() {
  const site = options.value.sites?.find(x => x.name === form.value.site);
  if (props.hierarchyEnabled) form.value.zone = "";
  if (site) { form.value.company = site.company; form.value.project = site.project; }
}
function moveParty() {
  const target = partyMoveTarget.value;
  const groups = (options.value.supplier_groups || []).filter(row => target === "Contractor" ? row.contractor_category : !row.contractor_category).map(row => row.name);
  window.frappe.prompt([{ fieldname: "supplier_group", label: target === "Contractor" ? "Contractor Category" : "Supplier Group", fieldtype: "Select", options: groups.join("\n"), reqd: 1 }], async values => {
    saving.value = true; error.value = "";
    try {
      const result = await call("cmr_pipe_laying_master.api.masters.change_party_type", { name: props.recordName, party_type: target, supplier_group: values.supplier_group });
      window.frappe.show_alert({ message: `${result.name} moved to ${target}`, indicator: "green" }, 6);
      emit("saved", result);
    } catch (e) { error.value = `Could not move this record to ${target}. Please check where it is already used.`; }
    finally { saving.value = false; }
  }, `Move to ${target}`, "Move");
}
async function save() {
  saving.value = true; error.value = "";
  try {
    success.value = await call("cmr_pipe_laying_master.api.masters.save_master", { master_type: props.pageKey, payload: JSON.stringify(form.value), record_name: props.recordName || "" });
    window.frappe.show_alert({ message: `${success.value.name} ${isEditing.value ? 'updated' : 'created'}`, indicator: "green" }, 6);
    emit("saved", success.value);
  }
  catch (e) { error.value = `Could not ${isEditing.value ? 'update' : 'save'} the master. Please check required values and permissions.`; }
  finally { saving.value = false; }
}
reset(); onMounted(load);
</script>

<template>
  <section class="cmr-modern-form cmr-master-form" :class="{ 'cmr-with-side': isEditing && masterDoctype }">
    <div class="cmr-form-toolbar"><div><button class="cmr-back-link" type="button" @click="emit('close')">← Back</button><h2>{{ isEditing ? 'Edit' : 'New' }} {{ title }}</h2><p class="cmr-backend-document-label">Master setup - ERPNext backend</p></div><div class="cmr-form-actions"><button v-if="isEditing && partyMoveTarget" class="cmr-button" type="button" :disabled="saving" @click="moveParty">Move to {{ partyMoveTarget }}</button><button class="cmr-button" type="button" @click="emit('close')">Cancel</button><button class="cmr-button primary" type="button" :disabled="saving" @click="save">{{ saving ? 'Saving…' : isEditing ? 'Update' : 'Save' }}</button></div></div>
    <div class="cmr-form-layout"><div class="cmr-form-main">
    <div class="cmr-native-note"><span>♢</span>This form stays inside Pipe Laying and saves to the connected ERPNext master.</div>
    <div v-if="loading" class="cmr-form-message">Loading master data…</div><div v-if="error" class="cmr-form-message error">{{ error }}</div><div v-if="success" class="cmr-form-message success cmr-document-result"><b>{{ success.name }}</b> successfully {{ isEditing ? 'updated' : 'created' }}.</div>
    <div v-if="!loading" class="cmr-form-section"><div class="cmr-section-title"><span>1</span><div><b>{{ title }} Details</b><small>Required master information</small></div></div><div class="cmr-form-grid">
      <template v-if="pageKey === 'master-project' && simpleMasters"><label><span>Project Name *</span><input v-model="form.project_name" autofocus /></label></template>
      <template v-else-if="pageKey === 'master-project'"><label><span>Project Name *</span><input v-model="form.project_name" /></label><label><span>Company *</span><SearchSelect v-model="form.company" :options="options.companies" placeholder="Search company…" :disabled="true" /></label><label><span>Start Date</span><input v-model="form.expected_start_date" type="date" /></label><label><span>Expected End Date</span><input v-model="form.expected_end_date" type="date" /></label></template>
      <template v-if="pageKey === 'master-site' && simpleMasters"><label><span>Site Name *</span><input v-model="form.site_name" autofocus /></label><label v-if="hierarchyEnabled"><span>Project *</span><SearchSelect v-model="form.project" :options="options.projects" label-key="project_name" placeholder="Search project..." :create-label="projectRestricted ? '' : 'Create a new Project'" @create="emit('create-master', 'master-project')" /></label></template>
      <template v-else-if="pageKey === 'master-site'"><label><span>Site Name *</span><input v-model="form.site_name" /></label><label><span>Company *</span><SearchSelect v-model="form.company" :options="options.companies" placeholder="Search company…" :disabled="true" /></label><label><span>Project *</span><SearchSelect v-model="form.project" :options="options.projects" label-key="project_name" placeholder="Search project…" :create-label="projectRestricted ? '' : 'Create a new Project'" @create="emit('create-master', 'master-project')" /></label><label><span>Zone / Cluster</span><input v-model="form.zone" /></label><label><span>Village</span><input v-model="form.village" /></label><label><span>Site Incharge</span><SearchSelect v-model="form.site_incharge" :options="options.users" label-key="full_name" placeholder="Search site incharge…" /></label><label><span>Default Store</span><SearchSelect v-model="form.default_warehouse" :options="filteredWarehouses" label-key="warehouse_name" placeholder="Search store…" /></label></template>
      <template v-if="pageKey === 'master-zone'"><label><span>Zone Name *</span><input v-model="form.zone_name" autofocus /></label><label><span>Project *</span><SearchSelect v-model="form.project" :options="options.projects" label-key="project_name" placeholder="Search project..." @change="projectChanged" /></label><label><span>Site *</span><SearchSelect v-model="form.site" :options="filteredSites" label-key="site_name" secondary-key="project" placeholder="Search site..." @change="siteChanged" /></label><label class="cmr-check"><input v-model="form.enabled" type="checkbox" :true-value="1" :false-value="0" /><span>Enabled</span></label></template>
      <template v-if="pageKey === 'master-village'"><label><span>Village Name *</span><input v-model="form.village_name" autofocus /></label><label><span>Project *</span><SearchSelect v-model="form.project" :options="options.projects" label-key="project_name" placeholder="Search project..." @change="projectChanged" /></label><label><span>Site *</span><SearchSelect v-model="form.site" :options="filteredSites" label-key="site_name" secondary-key="project" placeholder="Search site..." @change="siteChanged" /></label><label><span>Zone *</span><SearchSelect v-model="form.zone" :options="filteredZones" label-key="zone_name" secondary-key="site" placeholder="Search zone..." /></label><label class="cmr-check"><input v-model="form.enabled" type="checkbox" :true-value="1" :false-value="0" /><span>Enabled</span></label></template>
      <template v-if="pageKey === 'master-pipe'"><label><span>Project *</span><SearchSelect v-model="form.project" :options="options.projects" label-key="project_name" placeholder="Search project..." /></label><label><span>Pipeline Zone *</span><input v-model="form.pipeline_zone" list="cmr-pipeline-zones" autofocus placeholder="e.g. CWPM from WTP" /><datalist id="cmr-pipeline-zones"><option v-for="row in (options.pipeline_zones || []).filter(z => !form.project || z.project === form.project)" :key="row.name" :value="row.name" /></datalist></label><label><span>Pipe ID *</span><input v-model="form.pipe_id" placeholder="e.g. P-12" /></label><label><span>Diameter (mm)</span><input v-model.number="form.diameter" type="number" min="0" step="any" /></label><label><span>MOC</span><input v-model="form.moc" placeholder="e.g. DI" /></label><label><span>Class</span><input v-model="form.pressure_rating" placeholder="e.g. K9" /></label><label><span>Start Node</span><input v-model="form.start_node" /></label><label><span>Stop Node</span><input v-model="form.stop_node" /></label><label><span>Length (m)</span><input v-model.number="form.length" type="number" min="0" step="any" /></label><label class="cmr-check"><input v-model="form.enabled" type="checkbox" :true-value="1" :false-value="0" /><span>Enabled</span></label></template>
      <template v-if="pageKey === 'master-material'"><label><span>Category</span><select v-model="form.custom_cmr_material_type" @change="form.custom_cmr_sub_category = ''"><option value="">Select</option><option v-for="value in selectOptions('item_material_type',['Pipe','Fitting','Valve','Other'])" :key="value">{{ value }}</option></select></label><label><span>Sub Category</span><SearchSelect v-model="form.custom_cmr_sub_category" :options="subcategoryOptions(form.custom_cmr_material_type)" label-key="subcategory_name" placeholder="Search sub category…" create-label="Create a new Subcategory" @create="emit('create-master', 'master-item-subcategory')" /></label><label><span>Classify</span><select v-model="form.custom_cmr_consumable_type"><option value="">Select</option><option v-for="value in selectOptions('consumable_type', ['Consumable','Non-Consumable'])" :key="value">{{ value }}</option></select></label><label><span>Item Code *</span><input v-model="form.item_code" :disabled="isEditing" /></label><label><span>Item Name *</span><input v-model="form.item_name" @input="itemNameTouched = true" /></label><label><span>Item Group *</span><SearchSelect v-model="form.item_group" :options="options.item_groups" placeholder="Search item group…" /></label><label><span>Stock UOM *</span><SearchSelect v-model="form.stock_uom" :options="options.uoms" placeholder="Search UOM…" /></label><label><span>MOC</span><select v-model="form.custom_cmr_moc"><option value="">Select</option><option v-for="value in selectOptions('item_moc', attributeOptions('moc'))" :key="value">{{ value }}</option></select></label><label><span>Class</span><select v-model="form.custom_cmr_pressure_rating"><option value="">Select</option><option v-for="value in selectOptions('item_pressure_rating', attributeOptions('pressure_rating'))" :key="value">{{ value }}</option></select></label><label><span>Size</span><input v-model="form.custom_cmr_size" placeholder="e.g. 110, 90x75, 100K9" /></label><label class="cmr-check"><input v-model="form.is_stock_item" type="checkbox" :true-value="1" :false-value="0" /><span>Maintain Stock</span></label></template>
      <template v-if="pageKey === 'master-supplier'"><label><span>Supplier Name *</span><input v-model="form.supplier_name" /></label><label><span>Supplier Group *</span><SearchSelect v-model="form.supplier_group" :options="supplierGroupOptions" placeholder="Search supplier group…" /></label><label><span>Supplier Type</span><select v-model="form.supplier_type"><option v-for="value in selectOptions('supplier_type', ['Company','Individual'])" :key="value">{{ value }}</option></select></label><label><span>Mobile</span><input v-model="form.mobile_no" type="tel" inputmode="numeric" @input="digitsOnly('mobile_no')" /></label><label><span>Email</span><input v-model="form.email_id" type="email" /></label></template>
      <template v-if="pageKey === 'master-contractor-party'"><label><span>Contractor Name *</span><input v-model="form.supplier_name" /></label><label><span>Contractor Category *</span><SearchSelect v-model="form.supplier_group" :options="contractorCategoryOptions" placeholder="Search contractor category…" /></label><label><span>Contractor Type</span><select v-model="form.supplier_type"><option v-for="value in selectOptions('supplier_type', ['Company','Individual'])" :key="value">{{ value }}</option></select></label><label><span>Mobile</span><input v-model="form.mobile_no" type="tel" inputmode="numeric" @input="digitsOnly('mobile_no')" /></label><label><span>Email</span><input v-model="form.email_id" type="email" /></label><label><span>Work Order No</span><input v-model="form.custom_cmr_work_order_no" /></label></template>
      <template v-if="pageKey === 'master-store'"><label><span>Store Name *</span><input v-model="form.warehouse_name" /></label><label><span>Company *</span><SearchSelect v-model="form.company" :options="options.companies" placeholder="Search company…" :disabled="true" /></label><label><span>Parent Store *</span><SearchSelect v-model="form.parent_warehouse" :options="filteredParentWarehouses" label-key="warehouse_name" placeholder="Search parent store…" /></label></template>
      <template v-if="pageKey === 'master-contractor'"><label><span>Contractor *</span><SearchSelect v-model="form.contractor" :options="options.contractor_parties" label-key="supplier_name" placeholder="Search contractor…" create-label="Create a new Contractor" @create="emit('create-master', 'master-contractor-party')" /></label><label><span>Site *</span><SearchSelect v-model="form.site" :options="options.sites" label-key="site_name" secondary-key="project" placeholder="Search site…" @change="siteChanged" /></label><label><span>Company *</span><SearchSelect v-model="form.company" :options="options.companies" placeholder="Search company…" :disabled="true" /></label><label><span>Project *</span><SearchSelect v-model="form.project" :options="options.projects" label-key="project_name" placeholder="Search project…" :create-label="projectRestricted ? '' : 'Create a new Project'" @create="emit('create-master', 'master-project')" /></label><label><span>Work Type</span><select v-model="form.work_type"><option v-for="value in selectOptions('contractor_work_type', ['Pipe Laying','Valve Installation','Road Restoration','Multiple'])" :key="value">{{ value }}</option></select></label><label><span>From Date</span><input v-model="form.from_date" type="date" /></label><label><span>To Date</span><input v-model="form.to_date" type="date" /></label></template>
      <template v-if="pageKey === 'master-attributes'"><label><span>Attribute Name *</span><input v-model="form.attribute_name" placeholder="e.g. MOC, Class, Diameter" /></label><label><span>Values *</span><input v-model="form.values" placeholder="HDPE, DI, MS" /></label></template>
      <template v-if="pageKey === 'master-item-subcategory'"><label><span>Category *</span><select v-model="form.category"><option value="">Select</option><option v-for="value in selectOptions('item_material_type',['Pipe','Fitting','Valve','Other'])" :key="value">{{ value }}</option></select></label><label><span>Sub Category Name *</span><input v-model="form.subcategory_name" autofocus /></label><label class="cmr-check"><input v-model="form.enabled" type="checkbox" :true-value="1" :false-value="0" /><span>Enabled</span></label></template>
      <template v-if="pageKey === 'master-contractor-warehouse'"><label><span>Contractor *</span><SearchSelect v-model="form.contractor" :options="options.contractor_parties" label-key="supplier_name" placeholder="Search contractor…" :disabled="isEditing" /></label><label><span>Company *</span><SearchSelect v-model="form.company" :options="options.companies" placeholder="Search company…" :disabled="true" /></label><label><span>Warehouse</span><SearchSelect v-model="form.warehouse" :options="filteredWarehouses" label-key="warehouse_name" placeholder="Leave blank to auto-create" /></label></template>
    </div><label v-if="pageKey === 'master-material' || (!simpleMasters && ['master-project','master-site'].includes(pageKey))" class="cmr-full-field cmr-master-notes"><span>{{ pageKey === 'master-site' ? 'Address' : pageKey === 'master-material' ? 'Description' : 'Notes' }}</span><textarea v-model="form[pageKey === 'master-site' ? 'address' : pageKey === 'master-material' ? 'description' : 'notes']" rows="3"></textarea></label></div>
    </div>
    <aside v-if="isEditing && masterDoctype && !loading" class="cmr-form-side"><ActivityPanel :key="recordName" :doctype="masterDoctype" :name="recordName" /></aside>
    </div>
  </section>
</template>

<style scoped>.cmr-master-form{max-width:1050px}.cmr-master-notes{margin-top:14px}</style>
