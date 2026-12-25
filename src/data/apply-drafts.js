// Lays src/data/draft-notation.json (the class workbook, read by
// scripts/sync_workbook.py) over the published shabads.
//
// Kept apart from shabads.json on purpose: that file is rebuilt from the older
// form Sheet by publish-notation. When a shabad is in both, the workbook's
// version is shown. Whatever the workbook lacks (key, alaap, a whole section)
// still comes from the form, so nothing that was on the site disappears.
import first from './first-notated.json' with { type: 'json' };

export const hasNotation = (s) =>
  Boolean(s.versions || s.sthayi || s.antara || s.taal || s.key || s.alaap);

export function applyDrafts(shabads, drafts) {
  const ids = new Set(shabads.map((s) => s.shabadId));
  const unknown = Object.keys(drafts).filter((id) => !ids.has(id));
  if (unknown.length) throw new Error(`Unknown shabad ID in draft-notation.json: ${unknown.join(', ')}`);

  return shabads.map((s) => {
    const draft = drafts[s.shabadId];
    // The day a shabad first got notation. Later edits never change it.
    const firstNotated = first[s.shabadId] || (hasNotation(s) && s.notatedAt?.slice(0, 10)) || null;
    if (!draft) return { ...s, firstNotated };
    const { versions } = draft;
    const kinds = new Set(versions.flatMap((v) => v.sections.map((x) => x.kind)));
    return {
      ...s,
      firstNotated,
      versions,
      taal: versions[0].sections[0].taal,
      tempo: versions.find((v) => v.tempo)?.tempo || s.tempo || null,
      sthayi: kinds.has('sthayi') ? null : s.sthayi,
      antara: kinds.has('antara') ? null : s.antara,
      notatedAt: draft.notatedAt,
    };
  });
}

/** Shabads whose first notation came in the week ending with the newest one, newest first. */
export function recentlyAdded(records) {
  const dated = records.filter((s) => s.firstNotated).sort((a, b) => b.firstNotated.localeCompare(a.firstNotated));
  if (!dated.length) return [];
  const from = new Date(`${dated[0].firstNotated}T00:00:00Z`);
  from.setUTCDate(from.getUTCDate() - 6);
  return dated.filter((s) => s.firstNotated >= from.toISOString().slice(0, 10));
}

export const longDate = (day) => new Date(`${day}T00:00:00Z`).toLocaleDateString('en-CA', {
  year: 'numeric', month: 'long', day: 'numeric', timeZone: 'UTC',
});
