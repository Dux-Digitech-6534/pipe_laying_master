// A Material Request hands the Issue / Inward form its starting values. The form reads them once, when it opens;
// anything left unread for more than 30 seconds is ignored so it can never pop up on a later visit.
let pending = null;

export function setPrefill(pageKey, values) {
  pending = { pageKey, values, at: Date.now() };
}

export function hasPrefill(pageKey) {
  return Boolean(pending) && pending.pageKey === pageKey && Date.now() - pending.at < 30000;
}

export function takePrefill(pageKey) {
  if (!hasPrefill(pageKey)) return null;
  const { values } = pending;
  pending = null;
  return values;
}
