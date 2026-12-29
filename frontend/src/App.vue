<script setup>
import { computed, ref } from "vue";
import AppShell from "./components/layout/AppShell.vue";
import Dashboard from "./pages/Dashboard.vue";
import MasterSetup from "./pages/MasterSetup.vue";
import PlaceholderPage from "./pages/PlaceholderPage.vue";
import { setProjectOptions } from "./projectContext.js";

const props = defineProps({ bootstrap: { type: Object, default: () => ({}) } });
setProjectOptions(props.bootstrap?.projects || [], props.bootstrap?.access?.restricted);
const currentPage = ref("dashboard");
const openRecordName = ref("");
function goTo(pageKey, recordName = "") {
  currentPage.value = pageKey;
  openRecordName.value = recordName;
}
const simpleMasterSites = new Set([
  "jewipl.duxdigitech.in",
  "cmr.waterhsc.in",
  "raisonigroup.duxdigitech.in",
]);
const simpleMasters = computed(() => simpleMasterSites.has(props.bootstrap?.site));
const raisoniMasterEditing = computed(() => hierarchyMasterSites.has(props.bootstrap?.site));
const hierarchyMasterSites = new Set([
  "raisonigroup.duxdigitech.in",
  "cmr.waterhsc.in",
]);
const zoneVillageMastersVisible = computed(() => hierarchyMasterSites.has(props.bootstrap?.site));

const pages = {
  dashboard: ["Dashboard", "Project execution and material overview"],
  "material-request": ["Material Request", "Contractor material requests - check store stock, then issue or bring material inward"],
  "material-inward": ["Material Inward", "Manage received materials, suppliers and quantity breakup"],
  "material-issue": ["Material Issue", "Issue project material to stores or contractors"],
  "material-return": ["Material Return", "Record contractor material returns to project inventory"],
  "pipe-laying": ["Pipe Laying Measurement", "Capture measured pipeline execution and completion"],
  valves: ["Valve Details", "Record valve installation against registered pipe segments"],
  restoration: ["Road Restoration", "Track restoration work against pipe laying measurements"],
  "master-project": ["Project", "ERPNext Project master records"],
  "master-site": ["Site", "Site master records"],
  "master-zone": ["Zone", "Project and site-wise zone master records"],
  "master-village": ["Village", "Project, site and zone-wise village master records"],
  "master-pipe": ["Pipe", "Zone-wise pipe list: Pipe ID, diameter, MOC, nodes and length"],
  "master-material": ["Item Library", "Edit all items like an Excel sheet"],
  "master-contractor": ["Contractor at Site", "Execution contractor and site assignments"],
  "master-supplier": ["Supplier", "Material suppliers used in Material Inward"],
  "master-contractor-party": ["Contractor", "Work contractors with their category and work order no"],
  "master-store": ["Store", "Project and contractor stock locations"],
  "master-attributes": ["Material Attributes", "Reusable material specifications and UOM values"],
  "master-item-subcategory": ["Sub Category", "Category-wise item subcategory list"],
  "master-contractor-warehouse": ["Contractor Warehouse", "Maps each contractor to the warehouse holding their stock"],
  "project-users": ["Project Users", "Assign users to projects - a user sees only the projects assigned to them"],
  "pipe-register": ["Pipe Laying Register", "Submitted pipe measurements"],
  "material-movement": ["Material Movement", "Stock movement register"],
  "inward-register": ["Material Inward Register", "Every item received, with its source: Purchase or Client Handover"],
  "material-stock": ["Material Stock", "Project and contractor stock visibility"],
  "contractor-stock": ["Contractor Stock", "Material currently held by contractors"],
  "valve-register": ["Valve Register", "Submitted valve installation register"],
  "restoration-register": ["Restoration Register", "Submitted road restoration register"],
};

const pageMeta = computed(() => {
  if (!simpleMasters.value) {
    const legacy = { masters: ["Masters & Settings", "Configure master data used by CMR workflows"], "master-project": ["Project Master", "Project setup for CMR execution sites"], "master-site": ["Site Master", "Project, zone, village and store mapping"], "master-material": ["Material Item", "Pipe, fitting, valve and consumable definitions"] };
    if (legacy[currentPage.value]) return legacy[currentPage.value];
  }
  return pages[currentPage.value] || pages.dashboard;
});
const user = computed(() => props.bootstrap?.user || "Administrator");
const company = computed(() => props.bootstrap?.company || "Raisoni Group");
const financialYear = computed(() => props.bootstrap?.financial_year || "FY 26-27");
</script>

<template>
  <AppShell
    :active-page="currentPage"
    :page-title="pageMeta[0]"
    :user="user"
    :company="company"
    :financial-year="financialYear"
    :simple-masters="simpleMasters"
    :hierarchy-masters="raisoniMasterEditing" :zone-village-masters="zoneVillageMastersVisible" :access-admin="Boolean(bootstrap.access?.can_manage)"
    @navigate="goTo($event)"
  >
    <Dashboard v-if="currentPage === 'dashboard'" :user="user" :metrics="bootstrap.metrics" :recent-activity="bootstrap.recent_activity" @navigate="goTo" />
    <MasterSetup v-else-if="!simpleMasters && currentPage === 'masters'" @navigate="goTo($event)" />
    <PlaceholderPage v-else :title="pageMeta[0]" :description="pageMeta[1]" :page-key="currentPage" :simple-masters="simpleMasters" :enable-master-edit="raisoniMasterEditing" :hierarchy-enabled="raisoniMasterEditing" :open-record-name="openRecordName" @navigate="goTo" />
  </AppShell>
</template>
