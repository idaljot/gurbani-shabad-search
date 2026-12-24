// Overlays src/data/draft-notation.json (unreviewed notation, some of it
// containing best guesses) onto the published shabads, for class use.
//
// Kept apart from shabads.json on purpose: that file is rebuilt from the
// Google Sheet by publish-notation, and must only hold reviewed notation.
// A draft replaces the published notation of the same shabad as a whole.
// To drop a draft, delete its entry; the published version shows again.
const FIELDS = ['sthayi', 'antara', 'taal', 'tempo', 'key', 'alaap', 'notatedAt'];

export function applyDrafts(shabads, drafts) {
  const ids = new Set(shabads.map((s) => s.shabadId));
  const unknown = Object.keys(drafts).filter((id) => !ids.has(id));
  if (unknown.length) throw new Error(`Unknown shabad ID in draft-notation.json: ${unknown.join(', ')}`);

  return shabads.map((s) => {
    const draft = drafts[s.shabadId];
    if (!draft) return s;
    const merged = { ...s, draftNotes: draft.notes || [] };
    for (const f of FIELDS) merged[f] = draft[f] || null;
    return merged;
  });
}
