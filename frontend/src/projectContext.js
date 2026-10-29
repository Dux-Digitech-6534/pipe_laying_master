import { ref } from "vue";

const STORAGE_KEY = "cmr-active-project";

function readStored() {
  try { return window.localStorage.getItem(STORAGE_KEY) || ""; } catch (e) { return ""; }
}

// The project picked in the header: it pre-fills new forms and narrows the lists. "" means All Projects.
export const activeProject = ref(readStored());
export const projectOptions = ref([]);
// true when the signed-in user is limited to the projects assigned to them
export const projectRestricted = ref(false);

export function setProjectOptions(rows, restricted = false) {
  projectOptions.value = rows || [];
  projectRestricted.value = Boolean(restricted);
  if (activeProject.value && !projectOptions.value.some(row => row.name === activeProject.value)) activeProject.value = "";
  // a user with a single assigned project always works inside it
  if (projectRestricted.value && projectOptions.value.length === 1) activeProject.value = projectOptions.value[0].name;
}

export function chooseProject(name) {
  activeProject.value = name || "";
  try {
    if (name) window.localStorage.setItem(STORAGE_KEY, name);
    else window.localStorage.removeItem(STORAGE_KEY);
  } catch (e) { /* storage unavailable: the choice then lasts for this session only */ }
}
