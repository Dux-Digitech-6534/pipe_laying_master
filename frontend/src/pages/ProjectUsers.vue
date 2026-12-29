<script setup>
import { computed, onMounted, ref, watch } from "vue";
import "../modern-form.css";
import PageHeader from "../components/common/PageHeader.vue";
import SearchSelect from "../components/forms/SearchSelect.vue";
import MultiSelect from "../components/forms/MultiSelect.vue";
import { activeProject } from "../projectContext.js";

// One entry per user and project. A user with an entry sees only the projects they have; a user with none sees all.
const API = "cmr_pipe_laying_master.api.project_users.";
const view = ref("list"); // list | new | edit
const records = ref([]);
const total = ref(0);
const search = ref("");
const loading = ref(false);
const saving = ref(false);
const error = ref("");
const notice = ref("");
const options = ref({ projects: [], users: [] });
const entry = ref(null);
const form = ref({ project: "", users: [] });
let searchTimer;

function call(method, args = {}) {
  return new Promise((resolve, reject) => window.frappe.call({ method: API + method, args, callback: r => resolve(r.message), error: reject }));
}
const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;

const isEdit = computed(() => view.value === "edit");
const projectChoices = computed(() => isEdit.value ? (entry.value?.projects || []) : options.value.projects);
const userOptions = computed(() => options.value.users.map(user => {
  const here = user.projects.some(project => project.name === form.value.project);
  const others = user.projects.map(project => project.project_name).join(", ");
  return { value: user.user, label: user.full_name, secondary: user.user, disabled: here, note: here ? "Already in this project" : others ? `Also in ${others}` : "No project yet" };
}));
const canSave = computed(() => Boolean(form.value.project) && (isEdit.value ? form.value.project !== entry.value?.project : form.value.users.length > 0));

async function loadList() {
  loading.value = true;
  error.value = "";
  try {
    const result = await call("get_project_user_entries", { search: search.value, project: activeProject.value });
    records.value = result.records || [];
    total.value = result.total || 0;
  } catch (e) {
    error.value = "Could not load project users. Please check permissions and connection.";
  } finally {
    loading.value = false;
  }
}

async function openNew() {
  notice.value = "";
  error.value = "";
  view.value = "new";
  loading.value = true;
  try {
    options.value = await call("get_project_user_options");
    const preset = options.value.projects.some(project => project.name === activeProject.value) ? activeProject.value : "";
    form.value = { project: preset, users: [] };
  } catch (e) {
    error.value = "Could not load projects and users. Please check permissions and connection.";
  } finally {
    loading.value = false;
  }
}

async function openEdit(row) {
  notice.value = "";
  error.value = "";
  view.value = "edit";
  loading.value = true;
  try {
    entry.value = await call("get_project_user", { name: row.name });
    form.value = { project: entry.value.project, users: [] };
  } catch (e) {
    error.value = "Could not open this entry.";
    view.value = "list";
  } finally {
    loading.value = false;
  }
}

function backToList() {
  view.value = "list";
  error.value = "";
  loadList();
}

// users already on the newly chosen project cannot be picked again
function projectChanged() {
  const taken = new Set(options.value.users.filter(user => user.projects.some(project => project.name === form.value.project)).map(user => user.user));
  form.value.users = form.value.users.filter(user => !taken.has(user));
}

function done(message) {
  notice.value = message;
  window.frappe.show_alert({ message, indicator: "green" }, 6);
  backToList();
}

async function saveNew() {
  if (!canSave.value || saving.value) return;
  saving.value = true;
  error.value = "";
  try {
    const result = await call("add_project_users", { project: form.value.project, users: JSON.stringify(form.value.users) });
    done(`${plural(result.created.length, "user")} added to ${result.project_name}.` + (result.skipped.length ? ` ${result.skipped.length} already there.` : ""));
  } catch (e) {
    error.value = "Could not save. Please check the project and users.";
  } finally {
    saving.value = false;
  }
}

async function saveEdit() {
  if (!canSave.value || saving.value) return;
  saving.value = true;
  error.value = "";
  try {
    const result = await call("update_project_user", { name: entry.value.name, project: form.value.project });
    done(`${entry.value.full_name} moved to ${result.project_name}.`);
  } catch (e) {
    error.value = "Could not update this entry.";
  } finally {
    saving.value = false;
  }
}

function removeEntry() {
  const only = !entry.value.other_projects.length;
  const message = `Remove ${entry.value.full_name} from ${entry.value.project_name}?` + (only ? " This is their only project, so they will see all projects again." : "");
  window.frappe.confirm(message, async () => {
    saving.value = true;
    error.value = "";
    try {
      const result = await call("delete_project_user", { name: entry.value.name });
      done(`${entry.value.full_name} removed from ${entry.value.project_name}.` + (result.sees_all_projects ? " They now see all projects." : ""));
    } catch (e) {
      error.value = "Could not remove this entry.";
    } finally {
      saving.value = false;
    }
  });
}

watch(search, () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadList, 300);
});
watch(activeProject, () => { if (view.value === "list") loadList(); });
onMounted(loadList);
</script>

<template>
  <section v-if="view === 'list'" class="cmr-master-list-page">
    <PageHeader title="Project Users" description="Assign users to projects. A user with a project sees only that project; a user with no project sees all projects.">
      <template #actions><button class="cmr-button primary" type="button" @click="openNew">+ New Project User</button></template>
    </PageHeader>
    <div v-if="notice" class="cmr-form-message success">{{ notice }}</div>
    <div v-if="error" class="cmr-form-message error">{{ error }}</div>
    <div class="cmr-master-list-toolbar">
      <div class="cmr-master-search"><span>⌕</span><input v-model="search" placeholder="Search project users..." /></div>
      <span class="cmr-record-count">{{ total }} records</span>
    </div>
    <section class="cmr-master-table-card">
      <table class="cmr-master-table">
        <thead><tr><th>#</th><th>User</th><th>Project</th><th>Added</th></tr></thead>
        <tbody>
          <tr v-for="(row, index) in records" :key="row.name" class="cmr-editable-row" title="Click to edit" @click="openEdit(row)">
            <td class="cmr-row-number">{{ index + 1 }}</td>
            <td><span class="cmr-primary-cell">{{ row.full_name }}</span><small class="cmr-access-email">{{ row.user }}<template v-if="row.is_admin"> · admin, always sees all projects</template></small></td>
            <td>{{ row.project_name }}</td>
            <td>{{ row.added }}</td>
          </tr>
          <tr v-if="!loading && !records.length"><td colspan="4" class="cmr-empty-records">No project users yet. Click + New Project User to assign users to a project.</td></tr>
        </tbody>
      </table>
      <div v-if="loading" class="cmr-list-loading">Loading…</div>
    </section>
  </section>

  <section v-else class="cmr-modern-form cmr-master-form">
    <div class="cmr-form-toolbar">
      <div><button class="cmr-back-link" type="button" @click="backToList">← Back</button><h2>{{ isEdit ? "Edit" : "New" }} Project User</h2><p class="cmr-backend-document-label">Master setup - project access</p></div>
      <div class="cmr-form-actions">
        <button v-if="isEdit && entry" class="cmr-button danger" type="button" :disabled="saving" @click="removeEntry">Remove</button>
        <button class="cmr-button" type="button" @click="backToList">Cancel</button>
        <button class="cmr-button primary" type="button" :disabled="saving || loading || !canSave" @click="isEdit ? saveEdit() : saveNew()">{{ saving ? "Saving…" : isEdit ? "Update" : "Save" }}</button>
      </div>
    </div>
    <div class="cmr-native-note"><span>♢</span>{{ isEdit ? "Move this entry to another project, or remove it. Each user has a separate entry for each project." : "Choose a project, then select its users. A separate entry is created for each user, and each one can be changed or removed later." }}</div>
    <div v-if="error" class="cmr-form-message error">{{ error }}</div>
    <div v-if="loading" class="cmr-form-message">Loading…</div>
    <div v-else class="cmr-form-section">
      <div class="cmr-section-title"><span>1</span><div><b>Project Access</b><small>A user with a project sees only that project</small></div></div>
      <div class="cmr-form-grid">
        <label v-if="isEdit && entry" class="cmr-pu-field"><span>User</span><input :value="`${entry.full_name} · ${entry.user}`" disabled /></label>
        <label class="cmr-pu-field"><span>Project *</span><SearchSelect v-model="form.project" :options="projectChoices" label-key="project_name" placeholder="Search project…" @change="projectChanged" /></label>
        <div v-if="!isEdit" class="cmr-full-field cmr-pu-field cmr-pu-users"><span>Users *</span><MultiSelect v-model="form.users" :options="userOptions" :disabled="!form.project" noun="users selected" :placeholder="form.project ? 'Select users…' : 'Select a project first'" /></div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.cmr-master-list-page{max-width:1180px;margin:0 auto 36px}.cmr-master-form{max-width:1050px}.cmr-form-message{margin-bottom:12px}
.cmr-pu-field{grid-column:1/-1;max-width:640px}.cmr-pu-users{max-width:none}
.cmr-master-list-toolbar{margin-bottom:12px;padding:12px;display:flex;align-items:center;gap:12px;border:1px solid var(--dux-color-border-default,#e4e7ec);border-radius:12px;background:#fff}.cmr-master-search{position:relative;flex:1}.cmr-master-search span{position:absolute;left:13px;top:50%;transform:translateY(-50%);color:#8b94a7}.cmr-master-search input{width:100%;height:42px;padding:0 14px 0 36px;border:1px solid #d7dce5;border-radius:10px;outline:none;color:#151827;background:#fff}.cmr-master-search input:focus{border-color:#5c4de6;box-shadow:0 0 0 3px rgba(92,77,230,.12)}.cmr-record-count{white-space:nowrap;color:#667085;font-size:11px}
.cmr-master-table-card{overflow:hidden;border:1px solid #e4e7ec;border-radius:14px;background:#fff;box-shadow:0 8px 24px rgba(16,24,40,.05)}.cmr-master-table{width:100%;border-collapse:collapse}.cmr-master-table th{padding:12px 16px;background:#f8f8fb;color:#7b8497;font-size:9px;font-weight:700;text-align:left;text-transform:uppercase;letter-spacing:.05em}.cmr-master-table td{padding:13px 16px;border-top:1px solid #eceef3;color:#475467;font-size:11px;vertical-align:middle}.cmr-master-table tbody tr:hover{background:#faf9ff}
.cmr-editable-row{cursor:pointer}.cmr-row-number{width:54px;color:#98a2b3!important}.cmr-primary-cell{display:block;color:#1d2233;font-weight:650}.cmr-access-email{display:block;margin-top:2px;color:#98a2b3;font-size:9.5px}
.cmr-empty-records,.cmr-list-loading{text-align:center!important;padding:44px!important;color:#98a2b3!important}.cmr-list-loading{padding:14px!important;border-top:1px solid #eceef3}
@media(max-width:700px){.cmr-master-list-toolbar{align-items:stretch;flex-direction:column}.cmr-master-table-card{overflow:auto}.cmr-master-table{min-width:560px}}
</style>
