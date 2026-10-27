import { ref } from "vue";

const STORAGE_KEY = "cmr-active-project";

function readStored() {
  try { return window.localStorage.getItem(STORAGE_KEY) || ""; } catch (e) { return ""; }
}

// The project picked in the header: it pre-fills new forms and narrows the lists. "" means All Projects.
export const activeProject = ref(readStored());
export const projectOptions = ref([]);

export function setProjectOptions(rows) {
  projectOptions.value = rows || [];
  if (activeProject.value && !projectOptions.value.some(row => row.name === activeProject.value)) activeProject.value = "";
}

export function chooseProject(name) {
  activeProject.value = name || "";
  try {
    if (name) window.localStorage.setItem(STORAGE_KEY, name);
    else window.localStorage.removeItem(STORAGE_KEY);
  } catch (e) { /* storage unavailable: the choice then lasts for this session only */ }
}
