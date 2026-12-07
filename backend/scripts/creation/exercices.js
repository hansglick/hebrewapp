// ===== Énoncés des exercices (user, 2026-12-07) : focus pour toutes les phrases, création pour les 1 000 phrases =====
// Aucun énoncé n'est corrigé. L'aide (mots hébreux, variantes des contraintes) n'apparaît qu'à la demande.
const PERS = [
  {k: "je", fr: "je", he: "אני", p: "je"}, {k: "tu-m", fr: "tu (masc.)", he: "אתה", p: "tu"},
  {k: "tu-f", fr: "tu (fém.)", he: "את", p: "tu"}, {k: "il", fr: "il", he: "הוא", p: "il"},
  {k: "elle", fr: "elle", he: "היא", p: "elle"}, {k: "nous", fr: "nous", he: "אנחנו", p: "nous"},
  {k: "vous-m", fr: "vous (masc.)", he: "אתם", p: "vous"}, {k: "vous-f", fr: "vous (fém.)", he: "אתן", p: "vous"},
  {k: "ils", fr: "ils", he: "הם", p: "ils"}, {k: "elles", fr: "elles", he: "הן", p: "elles"}];
const persKey = o => ["tu", "vous"].includes(o.pronom) ? `${o.pronom}-${o.genre === "féminin" ? "f" : "m"}` : o.pronom;
const pick = a => a[Math.floor(Math.random() * a.length)];
const CATS = [["conjugaison", "Conjugaison"], ["vocabulaire", "Vocabulaire"]];  // pas de contrainte de déclinaison (user)
const catOf = t => (t === "mot" || t === "verbe") ? "vocabulaire" : t;
const EX = {sid: null, draws: {}, open: {}, qtile: -1};
const draw = (key, make) => (key in EX.draws ? EX.draws[key] : (EX.draws[key] = make()));
const refsOf = o => Object.values(o.roles || {}).flat();
const tokSet = o => new Set(refsOf(o).map(r => typeof r === "number" ? r : r[0]));
const lessonPos = l => { const [c, n] = l.split(".").map(Number); return c * 100 + n; };

function marked(s, refs) {
  const rs = refs.map(r => refRange(s, r)).filter(([a]) => a >= 0).sort((x, y) => x[0] - y[0]);
  let h = "", pos = 0;
  for (const [a, b] of rs) {
    if (a < pos) continue;
    h += esc(s.he.slice(pos, a)) + `<mark>${esc(s.he.slice(a, b))}</mark>`;
    pos = b;
  }
  return `<div class="ex-he" lang="he" dir="rtl">${h + esc(s.he.slice(pos))}</div>`;
}

function focusItems(s) {
  const out = [], occ = s.occurrences, type = o => (E[o.element] || {}).type;
  // Conjugaison : un énoncé par sujet ; le sujet est remplacé par une autre personne (un nom aussi).
  const groups = new Map();
  occ.filter(o => type(o) === "conjugaison").forEach(o => {
    const subj = (o.roles || {}).sujet || [];
    const g = subj.length ? JSON.stringify(subj) : "implicite:" + persKey(o);
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push(o);
  });
  [...groups.values()].forEach((os, i) => {
    const o = os[0], subj = (o.roles || {}).sujet || [], key = "conj" + i;
    const imperative = os.every(x => x.temps === "imperatif");
    const pool = PERS.filter(p => p.k !== persKey(o) && (!imperative || ["tu", "vous"].includes(p.p)));
    out.push({key, type: "conjugaison", title: "Focus conjugaison", redraw: true, build: () => {
      const p = draw(key, () => pick(pool));
      const verbs = os.flatMap(x => (x.roles || {}).verbe || []);
      const who = subj.length ? "le sujet surligné" : `le sujet sous-entendu (« ${esc(o.pronom)} »)`;
      return {body: `${marked(s, subj.length ? subj : verbs)}<p>Remplace ${who} par « ${esc(p.fr)} » et adapte la phrase.</p>`,
        hint: `« ${esc(p.fr)} » : ${heSpan(p.he)}`};
    }});
  });
  // Déclinaison : la forme déclinée prend une autre personne.
  occ.forEach((o, i) => {
    const e = E[o.element] || {};
    if (e.type !== "declinaison") return;
    const key = "decl" + i, pool = PERS.filter(p => p.k !== persKey(o));
    out.push({key, type: "declinaison", title: `Focus déclinaison · ${e.base}`, redraw: true, build: () => {
      const p = draw(key, () => pick(pool));
      return {body: `${marked(s, (o.roles || {}).forme || [])}<p>Remplace la forme surlignée par celle de « ${esc(p.fr)} ».</p>`,
        hint: `« ${esc(p.fr)} » : ${heSpan(p.he)}`};
    }});
  });
  // Question : les mots cibles déjà relevés, l'un après l'autre.
  const qs = occ.filter(o => type(o) === "interrogatif");
  if (qs.length) out.push({key: "q", type: "interrogatif", title: "Focus question", redraw: qs.length > 1,
    next: () => { EX.draws.q = (EX.draws.q + 1) % qs.length; }, build: () => {
      const o = qs[draw("q", () => 0)];
      return {body: `${marked(s, (o.roles || {}).cible || [])}<p>Pose la question dont la réponse est le passage surligné.</p>`
        + (qs.length > 1 ? `<p class="ex-note">cible ${EX.draws.q + 1} sur ${qs.length}</p>` : ""),
        hint: `${esc(o.indice || "")} ${heSpan(o.forme || "")}`};
    }});
  // Concept (user, 2026-12-07) : « Traduis la phrase » ; aide = verbes conjugués et mots de vocabulaire de la phrase.
  if (occ.some(o => type(o) === "concept")) {
    // Les mots qui font partie d'un concept de la phrase ne sont pas donnés (ce serait la réponse).
    const mine = new Set(occ.filter(o => type(o) === "concept").flatMap(o => [...tokSet(o)])), seen = new Set();
    const given = occ.filter(x => ["mot", "verbe", "conjugaison"].includes(type(x)) &&
      ![...tokSet(x)].some(t => mine.has(t))).map(x => {
      // Aide (user, 2026-12-07) : verbe = forme conjuguée · infinitif (sens) · temps ; mot = forme fléchie · forme de base.
      const ex = E[x.element], f = (x.forme || "").trim();
      if (ex.type === "conjugaison")
        return `${heSpan(f)} · ${heSpan(x.infinitif || "")} (${esc(x.traduction || "")}) · ${esc(TENSE[x.temps] || x.temps || "")}`;
      const base = ex.type === "verbe" ? withPrep(ex.he) : ex.he;
      return `${f && f !== ex.he ? heSpan(f) + " · " : ""}${heSpan(base)} (${esc(ex.fr)})`;
    }).filter(h => !seen.has(h) && seen.add(h));
    out.push({key: "conc", type: "concept", title: "Focus concept", build: () => ({
      body: `<p>Traduis la phrase :</p><p class="ex-fr">${esc(s.fr)}</p>`, hint: given.join("<br>")})});
  }
  // Vocabulaire : « Comment dit-on… ? », une fois par mot ou verbe + préposition.
  const vocab = new Set();
  occ.forEach((o, i) => {
    const e = E[o.element] || {};
    if (!["mot", "verbe"].includes(e.type) || vocab.has(o.element)) return;
    vocab.add(o.element);
    out.push({key: "voc" + i, type: e.type, title: e.type === "mot" ? "Focus vocabulaire" : "Focus verbe + préposition",
      build: () => ({body: `<p>Comment dit-on « ${esc(e.fr)} » ?</p>`})});
  });
  return out;
}

// Création (user, 2026-12-07). Expression libre guidée : toutes les contraintes concept retenues sont fixes ; on
// complète jusqu'à 3 en tirant entre 0 et n = 3 - (nombre de contraintes concept) contraintes parmi les autres types
// cochés, au moins 1 s'il n'y a aucune contrainte concept. Construction : 1 à 3 contraintes parmi tous les types (concept compris). Tirage pondéré par la récence (plus le
// niveau de l'élément est proche de la leçon de la phrase, plus il pèse) ; une contrainte par élément.
function constraintGroups(s) {
  return constraintsOf(s).map(r => ({e: E[r.o.element], items: r.items.filter(x => x.ok)})).filter(g => g.items.length);
}
function weightedDraw(s, groups, n) {
  const out = [], pool = groups.slice();
  const w = g => 1 / (1 + Math.max(0, lessonPos(s.lesson) - lessonPos(g.e.level || s.lesson)) / 5);
  while (out.length < n && pool.length) {
    let r = Math.random() * pool.reduce((a, g) => a + w(g), 0), k = 0;
    while (k < pool.length - 1 && (r -= w(pool[k])) > 0) k++;
    out.push(pick(pool[k].items));
    pool.splice(k, 1);
  }
  return out;
}
const others = gs => gs.filter(g => g.e.type !== "concept" && state.cats[catOf(g.e.type)]);
function drawGuided(s) {
  const gs = constraintGroups(s), fixed = gs.filter(g => g.e.type === "concept").flatMap(g => g.items);
  // 1 à 3 contraintes en tout (user, 2026-12-07) : sans contrainte concept, on en tire au moins une.
  const n = 3 - fixed.length, min = fixed.length ? 0 : 1;
  return {fixed, drawn: n < 1 ? [] : weightedDraw(s, others(gs), min + Math.floor(Math.random() * (n - min + 1)))};
}
function drawConstruction(s) {
  const gs = constraintGroups(s);
  return weightedDraw(s, [...gs.filter(g => g.e.type === "concept"), ...others(gs)], 1 + Math.floor(Math.random() * 3));
}
// Avec l'aide ouverte, la variante hébraïque apparaît sous la puce de sa contrainte.
function constraintList(list, open) {
  return list.length ? `<ul class="ex-ctr">${list.map(x => `<li>${mixed(x.c)}${open && x.v
    ? `<div class="ex-var">${mixed(x.v)}</div>` : ""}</li>`).join("")}</ul>`
    : `<p class="ex-note">Aucune contrainte dans les catégories cochées.</p>`;
}
const hasVariant = list => list.some(x => x.v);
// Question de l'expression libre guidée avec les tuiles de ses éléments grammaticaux (comme la phrase) ; un clic
// surligne l'élément dans la question (et montre sa fiche si « fiche et métadonnées » est cochée), un second l'enlève.
function questionBlock(c) {
  const q = c.qs;
  const fr = c.qfr ? `<div class="ex-qfr">${esc(c.qfr)}</div>` : "";
  if (!q) return `<div class="ex-he" lang="he" dir="rtl">${esc(c.question)}</div>${fr}`;
  const o = q.occurrences[EX.qtile];
  const tiles = q.occurrences.map((x, k) => {
    const e = E[x.element] || {};
    return `<button type="button" class="tile t-${e.type} ${k === EX.qtile ? "on" : ""}" data-qk="${k}"
      aria-pressed="${k === EX.qtile}"><span class="k">${esc(TYPE_NAME[e.type] || e.type)}</span>
      <span class="v">${mixed(tileText(q, x))}</span></button>`;
  }).join("");
  return `<div class="ex-he" lang="he" dir="rtl">${highlight(q, o)}</div>${fr}
    ${tiles ? `<div class="tiles">${tiles}</div>` : ""}${legend(q, o)}`;
}
function creationItems(s) {
  const c = CR[s.id];
  if (!c) return [];
  return [
    {key: "jdr", type: "jdr", title: "Expression libre guidée", redraw: true, build: () => {
      const d = draw("jdr", () => drawGuided(s)), list = [...d.fixed, ...d.drawn];
      return {body: `${questionBlock(c)}<p>Réponds à la question en respectant :</p>${constraintList(list, EX.open.jdr)}`,
        hint: hasVariant(list), inline: true};
    }},
    {key: "cons", type: "cons", title: "Construction", redraw: true, build: () => {
      const list = draw("cons", () => drawConstruction(s));
      return {body: `<p>Invente une phrase qui respecte :</p>${constraintList(list, EX.open.cons)}`, hint: hasVariant(list),
        inline: true};
    }},
    {key: "trad", type: "trad", title: "Traduction", build: () => ({body: `<p>Traduis en hébreu :</p><p class="ex-fr">${esc(c.fr)}</p>`})},
  ];
}

function card(it) {
  const r = it.build(), open = EX.open[it.key];
  return `<article class="ex t-${it.type}"><header><h4>${esc(it.title)}</h4><span class="ex-btns">
    ${r.hint ? `<button type="button" data-act="hint" data-key="${it.key}">${open ? "Masquer l'aide" : "Aide"}</button>` : ""}
    ${it.redraw ? `<button type="button" data-act="redraw" data-key="${it.key}">Nouvelle question</button>` : ""}</span></header>
    ${r.body}${r.hint && open && !r.inline ? `<div class="ex-hint">${r.hint}</div>` : ""}</article>`;
}
function renderExercises(s) {
  if (EX.sid !== s.id) Object.assign(EX, {sid: s.id, draws: {}, open: {}, qtile: -1});
  const focus = focusItems(s), crea = creationItems(s);
  EX.items = Object.fromEntries([...focus, ...crea].map(it => [it.key, it]));
  const avail = new Set((crea.length ? constraintsOf(s) : []).filter(r => r.items.some(x => x.ok)).map(r => catOf(E[r.o.element].type)));
  $("ex").innerHTML = `<section class="card exs"><div class="panel-title">Focus</div>
      <div class="ex-grid">${focus.map(card).join("") || '<p class="empty">Aucun élément.</p>'}</div></section>` +
    (crea.length ? `<section class="card exs"><div class="panel-title">Création</div>
      <div class="ex-cats">Tirer les contraintes parmi : ${CATS.map(([k, n]) => `<label class="${avail.has(k) ? "" : "off"}">
        <input type="checkbox" data-cat="${k}" ${state.cats[k] ? "checked" : ""}> ${n}</label>`).join("")}</div>
      <div class="ex-grid">${crea.map(card).join("")}</div></section>` : "");
}
document.addEventListener("click", ev => {
  const t = ev.target.closest("#ex button[data-qk]");
  if (t) {
    const s = S[filtered()[state.index]], k = +t.dataset.qk;
    EX.qtile = EX.qtile === k ? -1 : k;
    renderExercises(s);
    if (state.detail) { const q = CR[s.id].qs; renderCard(EX.qtile < 0 ? s.occurrences[state.tile] : q.occurrences[EX.qtile], EX.qtile < 0 ? s : q); }
    return;
  }
  const b = ev.target.closest("#ex button[data-act]");
  if (!b) return;
  const it = EX.items[b.dataset.key];
  if (b.dataset.act === "hint") EX.open[it.key] = !EX.open[it.key];
  else if (it.next) it.next();
  else { delete EX.draws[it.key]; EX.open[it.key] = false; }
  renderExercises(S[filtered()[state.index]]);
});
document.addEventListener("change", ev => {
  const c = ev.target.closest("#ex input[data-cat]");
  if (!c) return;
  state.cats[c.dataset.cat] = c.checked;
  delete EX.draws.jdr; delete EX.draws.cons;
  save();
  renderExercises(S[filtered()[state.index]]);
});
