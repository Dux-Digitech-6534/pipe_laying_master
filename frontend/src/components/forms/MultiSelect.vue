<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue";

// A dropdown with checkboxes: pick several options, search them, and see the picks as removable chips.
// options: [{ value, label, secondary, note, disabled }]
const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "Select…" },
  noun: { type: String, default: "selected" },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(["update:modelValue", "change"]);
const root = ref(null);
const open = ref(false);
const query = ref("");

const selectedItems = computed(() => props.modelValue.map(value => props.options.find(option => option.value === value)).filter(Boolean));
const shown = computed(() => {
  const text = query.value.trim().toLowerCase();
  return text ? props.options.filter(option => [option.label, option.secondary, option.note].some(part => (part || "").toLowerCase().includes(text))) : props.options;
});
const pickable = computed(() => shown.value.filter(option => !option.disabled));
const allShownPicked = computed(() => pickable.value.length > 0 && pickable.value.every(option => props.modelValue.includes(option.value)));

function set(values) { emit("update:modelValue", values); emit("change", values); }
function toggle(option) {
  if (option.disabled) return;
  set(props.modelValue.includes(option.value) ? props.modelValue.filter(value => value !== option.value) : [...props.modelValue, option.value]);
}
function toggleAll() {
  const values = pickable.value.map(option => option.value);
  set(allShownPicked.value ? props.modelValue.filter(value => !values.includes(value)) : [...new Set([...props.modelValue, ...values])]);
}
function remove(value) { set(props.modelValue.filter(entry => entry !== value)); }
function outside(event) { if (open.value && root.value && !root.value.contains(event.target)) open.value = false; }
onMounted(() => document.addEventListener("mousedown", outside));
onBeforeUnmount(() => document.removeEventListener("mousedown", outside));
</script>

<template>
  <div ref="root" class="cmr-multi" :class="{ open, disabled }">
    <button type="button" class="cmr-multi-control" :disabled="disabled" :aria-expanded="open" @click="open = !open">
      <span :class="modelValue.length ? 'cmr-multi-value' : 'cmr-multi-placeholder'">{{ modelValue.length ? `${modelValue.length} ${noun}` : placeholder }}</span>
      <span class="cmr-multi-caret">▾</span>
    </button>
    <div v-if="open" class="cmr-multi-panel">
      <div class="cmr-multi-tools">
        <input v-model="query" type="search" placeholder="Search…" />
        <button type="button" class="cmr-multi-link" @click="toggleAll">{{ allShownPicked ? "Unselect all" : "Select all" }}</button>
        <button type="button" class="cmr-multi-link" @click="set([])">Clear</button>
      </div>
      <div class="cmr-multi-list">
        <label v-for="option in shown" :key="option.value" class="cmr-multi-option" :class="{ on: modelValue.includes(option.value), off: option.disabled }">
          <input type="checkbox" :checked="modelValue.includes(option.value)" :disabled="option.disabled" @change="toggle(option)" />
          <span class="cmr-multi-text"><b>{{ option.label }}</b><small>{{ option.secondary }}</small></span>
          <em v-if="option.note">{{ option.note }}</em>
        </label>
        <p v-if="!shown.length" class="cmr-multi-empty">Nothing found.</p>
      </div>
    </div>
    <div v-if="selectedItems.length" class="cmr-multi-chips">
      <span v-for="item in selectedItems" :key="item.value" class="cmr-multi-chip">{{ item.label }}<button type="button" :aria-label="`Remove ${item.label}`" @click="remove(item.value)">×</button></span>
    </div>
  </div>
</template>

<style scoped>
.cmr-multi{width:100%}
.cmr-multi-control{width:100%;min-height:36px;padding:8px 10px;display:flex;align-items:center;justify-content:space-between;gap:10px;border:1px solid #d0d5dd;border-radius:7px;background:#fff;color:#101828;font:inherit;font-size:10px;text-align:left;cursor:pointer;transition:border-color .15s,box-shadow .15s}
.cmr-multi-control:focus-visible,.cmr-multi.open .cmr-multi-control{outline:none;border-color:#3984e6;box-shadow:0 0 0 3px rgba(23,105,210,.1)}
.cmr-multi-control:disabled{background:#f9fafb;color:#98a2b3;cursor:not-allowed}
.cmr-multi-placeholder{color:#98a2b3}.cmr-multi-value{font-weight:650}.cmr-multi-caret{color:#667085;font-size:11px}
.cmr-multi-panel{margin-top:6px;border:1px solid #e4e7ec;border-radius:10px;background:#fff;box-shadow:0 8px 24px rgba(16,24,40,.08);overflow:hidden}
.cmr-multi-tools{padding:8px;display:flex;align-items:center;gap:10px;border-bottom:1px solid #eceef3}
.cmr-multi-tools input{flex:1;min-width:0}
.cmr-multi-link{border:0;background:none;color:#5c4de6;font-size:10px;font-weight:700;white-space:nowrap;cursor:pointer}.cmr-multi-link:hover{text-decoration:underline}
.cmr-multi-list{max-height:300px;overflow:auto}
.cmr-multi-option{margin:0;padding:9px 12px;display:flex;flex-direction:row;align-items:center;gap:10px;border-top:1px solid #f2f4f7;cursor:pointer;font-size:10px;font-weight:400}
.cmr-multi-option:first-child{border-top:0}.cmr-multi-option:hover{background:#faf9ff}.cmr-multi-option.on{background:#f3f1ff}.cmr-multi-option.off{opacity:.55;cursor:not-allowed}.cmr-multi-option.off:hover{background:none}
.cmr-multi-option input[type="checkbox"]{width:16px;min-width:16px;min-height:16px;height:16px;margin:0;padding:0;flex:0 0 16px;accent-color:#5c4de6}
.cmr-multi-text{min-width:0;display:flex;flex-direction:column;gap:2px}.cmr-multi-text b{color:#1d2233;font-size:10.5px;font-weight:650}.cmr-multi-text small{color:#98a2b3;font-size:9px;overflow:hidden;text-overflow:ellipsis}
.cmr-multi-option em{margin-left:auto;max-width:48%;color:#667085;font-size:9px;font-style:normal;text-align:right}
.cmr-multi-empty{margin:0;padding:18px;text-align:center;color:#98a2b3;font-size:10px}
.cmr-multi-chips{margin-top:8px;display:flex;flex-wrap:wrap;gap:6px}
.cmr-multi-chip{display:inline-flex;align-items:center;gap:4px;padding:4px 6px 4px 10px;border-radius:999px;background:#eeecfd;color:#4a3fc7;font-size:10px;font-weight:650}
.cmr-multi-chip button{border:0;background:none;color:inherit;padding:0 4px;font-size:14px;line-height:1;cursor:pointer}
@media(max-width:700px){.cmr-multi-option{flex-wrap:wrap}.cmr-multi-option em{max-width:100%;margin-left:26px;text-align:left}}
</style>
