<script setup>
import { computed, onMounted, ref } from "vue";

const props = defineProps({ doctype: { type: String, required: true }, name: { type: String, required: true } });
const LIMIT = 8;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const events = ref([]);
const tracked = ref(true);
const loading = ref(true);
const error = ref("");
const showAll = ref(false);
const visible = computed(() => showAll.value ? events.value : events.value.slice(0, LIMIT));

function call(method, args = {}) {
  return new Promise((resolve, reject) => window.frappe.call({ method, args, callback: r => resolve(r.message), error: reject }));
}
function initials(name) { return String(name || "?").split(" ").filter(Boolean).slice(0, 2).map(part => part[0]).join("").toUpperCase(); }
function when(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(String(value || ""));
  return match ? `${Number(match[3])} ${MONTHS[Number(match[2]) - 1]} ${match[1]}, ${match[4]}:${match[5]}` : String(value || "");
}
async function load() {
  loading.value = true; error.value = "";
  try {
    const result = await call("cmr_pipe_laying_master.api.activity.get_activity", { doctype: props.doctype, name: props.name });
    events.value = result.events || [];
    tracked.value = result.tracked !== false;
  } catch (e) { error.value = "Activity could not be loaded."; }
  finally { loading.value = false; }
}
onMounted(load);
</script>

<template>
  <div class="cmr-form-section act-panel">
    <div class="cmr-section-title"><span>◷</span><div><b>Activity</b><small>Who created, edited, submitted or cancelled this document</small></div></div>
    <p v-if="loading" class="act-note">Loading activity…</p>
    <p v-else-if="error" class="act-note act-error">{{ error }}</p>
    <ol v-else class="act-list">
      <li v-for="(event, index) in visible" :key="index" class="act-item" :class="`act-${event.kind}`">
        <span class="act-avatar">{{ initials(event.user_name) }}</span>
        <div class="act-body">
          <div class="act-head"><b>{{ event.user_name }}</b><span>{{ event.text }}</span><time>{{ when(event.time) }}</time></div>
          <ul v-if="event.changes && event.changes.length" class="act-changes">
            <li v-for="(change, i) in event.changes" :key="i">
              <span class="act-label">{{ change.label }}</span>
              <template v-if="change.kind === 'added'"><em class="act-add">added</em> {{ change.to }}</template>
              <template v-else-if="change.kind === 'removed'"><em class="act-del">removed</em> {{ change.from }}</template>
              <template v-else><s>{{ change.from }}</s> → <b>{{ change.to }}</b></template>
            </li>
            <li v-if="event.more" class="act-more">+ {{ event.more }} more changes</li>
          </ul>
        </div>
      </li>
    </ol>
    <button v-if="!loading && !error && events.length > LIMIT" class="cmr-button act-toggle" type="button" @click="showAll = !showAll">{{ showAll ? 'Show less' : `Show all ${events.length}` }}</button>
    <p v-if="!loading && !error && !tracked" class="act-note">Edits to this document type are recorded from now on.</p>
  </div>
</template>

<style scoped>
.act-list{list-style:none;margin:0;padding:8px 16px 12px;display:flex;flex-direction:column}
.act-item{position:relative;display:flex;gap:12px;padding:9px 0}
.act-item:not(:last-child)::after{content:"";position:absolute;left:13px;top:38px;bottom:-4px;width:1px;background:#e4e7ec}
.act-avatar{flex:0 0 28px;height:28px;border-radius:50%;display:grid;place-items:center;background:#eef2ff;color:#3730a3;font-size:9px;font-weight:700}
.act-created .act-avatar{background:#e8f4ff;color:#175cd3}.act-submitted .act-avatar{background:#e7f8f4;color:#0e796d}.act-cancelled .act-avatar{background:#fdecef;color:#b4233d}.act-edited .act-avatar{background:#fff4e5;color:#a15c00}.act-note .act-avatar,.act-comment .act-avatar,.act-attachment .act-avatar{background:#f2f4f7;color:#475467}
.act-body{flex:1;min-width:0}
.act-head{display:flex;flex-wrap:wrap;gap:3px 6px;align-items:baseline;font-size:11px;color:#475467}.act-head b{color:#101828}.act-head time{margin-left:auto;font-size:10px;color:#98a2b3;white-space:nowrap}
.act-changes{list-style:none;margin:6px 0 0;padding:0;display:flex;flex-direction:column;gap:3px;font-size:10px;color:#475467}
.act-label{margin-right:4px;color:#667085}.act-changes s{color:#98a2b3}.act-changes b{color:#101828}.act-add{color:#0e796d;font-style:normal;font-weight:700}.act-del{color:#b4233d;font-style:normal;font-weight:700}.act-more{color:#98a2b3}
.act-note{margin:0;padding:14px 16px;color:#667085;font-size:10px}.act-error{color:#b42318}.act-toggle{margin:0 16px 14px}
@media(max-width:640px){.act-head time{margin-left:0;flex-basis:100%}}
</style>
