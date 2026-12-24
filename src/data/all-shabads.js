// What the pages should import: published shabads with class drafts applied.
import shabads from './shabads.json';
import drafts from './draft-notation.json';
import { applyDrafts } from './apply-drafts.js';

export default applyDrafts(shabads, drafts);
