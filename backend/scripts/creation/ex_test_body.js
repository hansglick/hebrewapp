let n = 0, bad = [], kinds = {}, crea = 0, empty = 0;
for (let i = 0; i < S.length; i++) {
  const s = S[i];
  for (const it of [...focusItems(s), ...creationItems(s)]) {
    for (let r = 0; r < 3; r++) {
      const out = it.build(); n++;
      kinds[it.type] = (kinds[it.type] || 0) + (r === 0);
      if (/undefined|NaN|object Object/.test(out.body + (out.hint || ""))) bad.push(s.id + " " + it.type);
      if (it.next) it.next(); else delete EX.draws[it.key];
    }
  }
  EX.draws = {};
  if (CR[s.id]) { crea++; if (!drawConstruction(s).length) empty++; }
}
state.crea = true; state.index = 0; render();
console.log("énoncés", n, JSON.stringify(kinds), "problèmes", bad.length, bad.slice(0, 8));
console.log("phrases de création", crea, "sans contrainte tirée", empty);
const txt = h => String(h).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
Object.assign(EX, {sid: null, draws: {}, open: {}});
const s = S.find(x => x.id === "0.05:5");
console.log(focusItems(s).map(it => { const r = it.build(); return it.title + " :: " + txt(r.body) + " || aide: " + txt(r.hint || ""); }).join("\n"));
Object.assign(EX, {sid: null, draws: {}, open: {}});
const c = S.find(x => CR[x.id] && x.occurrences.some(o => E[o.element].type === "concept") && x.occurrences.some(o => E[o.element].type === "interrogatif"));
console.log("\n" + c.id + "\n" + [...focusItems(c), ...creationItems(c)].map(it => { const r = it.build(); return it.title + " :: " + txt(r.body) + " || aide: " + txt(r.hint || ""); }).join("\n"));
