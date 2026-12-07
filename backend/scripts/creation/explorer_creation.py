"""Explorateur des phrases + contraintes attribuées (user, 2026-12-07) :
python explorer_creation.py <explorer_ch0_4_vf.html> <sortie.html>
Données à jour (elements_ch0_4, sentence_data_ch0_4, fiches_video_ch0_4) ; pour les 1 000 phrases de création
(creation_questions_ch0_4.json) : la question de jeu de rôle et les contraintes attribuées (attribution_contraintes.json
de sol_attribution.py pour les concepts ; conjugaison et vocabulaire par code ; livecoach contraintes_fiches.json).
Fiche et métadonnées de l'élément choisi : seulement si la case « Fiche et métadonnées » est cochée."""
import json
import os
import sys

DATA = r"C:\projets\hebrew-app\backend\data"


def load(name):
    return json.load(open(os.path.join(DATA, name), encoding="utf-8"))


elements, sentences, fiches = load("elements_ch0_4.json"), load("sentence_data_ch0_4.json"), load("fiches_video_ch0_4.json")
Q = load("creation_questions_ch0_4.json")
A = json.load(open("attribution_contraintes.json", encoding="utf-8"))
VF = json.load(open("verbes_fr.json", encoding="utf-8"))  # sol_verbes_fr.py
C = json.load(open(r"C:\projets\livecoach\data\contraintes_fiches.json", encoding="utf-8"))
creation = {p["id"]: {"question": p.get("question", ""), "qfr": p.get("traduction", ""), "he": p["he"], "fr": p["fr"],
                      "attribution": A.get(p["id"], {}), "verbes": VF.get(p["id"], {})} for ps in Q.values() for p in ps}
# Éléments grammaticaux des questions (tag_questions.py) : tuiles de la question en expression libre guidée.
QT = load("creation_questions_tags_ch0_4.json")
for q in QT.values():
    for o in q["occurrences"]:
        k = o["element"]
        if k not in elements:  # moule jamais vu dans le cours, ou verbe sans moule relevé
            fiche = k.rsplit(":", 1)[0]
            ref = next(e for kk, e in elements.items() if kk.startswith(fiche + ":"))
            elements[k] = {**ref, "level": o["niveau"], "moule": o.get("moule", ""), "reference": False,
                           "verbes": [o.get("infinitif", "")]}
for sid, c in creation.items():
    q = QT.get(sid)
    if q:
        c["qs"] = {"id": "Q" + sid, "lesson": q["lesson"], "he": q["he"], "tokens": q["tokens"],
                   "occurrences": [{k: v for k, v in o.items() if k != "niveau"} for o in q["occurrences"]]}
used = {elements[o["element"]]["fiche"] for s in sentences.values() for o in s["occurrences"]}
contraintes = {f: c["contraintes"] for f, c in C.items() if f in used}
data = {"elements": elements, "sentences": [{"id": sid, **s} for sid, s in sentences.items()], "fiches": fiches,
        "creation": creation, "contraintes": contraintes}
payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", r"<\/")
lines = open(sys.argv[1], encoding="utf-8").read().split("\n")
i = next(k for k, l in enumerate(lines) if l.startswith('<script id="data"'))
lines[i] = f'<script id="data" type="application/json">{payload}</script>'
html = "\n".join(lines)


def rep(a, b):
    global html
    assert html.count(a) == 1, a[:80]
    html = html.replace(a, b)


rep('    <label>Leçon<select id="fLesson"></select></label>\n',
    '    <label>Leçon<select id="fLesson"></select></label>\n'
    '    <label class="check"><input type="checkbox" id="fCrea"> phrases de création seulement</label>\n'
    '    <label class="check"><input type="checkbox" id="fNone"> concept sans contrainte retenue</label>\n'
    '    <label class="check"><input type="checkbox" id="fDetail"> fiche et métadonnées</label>\n'
    '    <label class="check"><input type="checkbox" id="fAttrib"> détail des contraintes attribuées</label>\n')
rep('  <section class="card" id="card"></section>',
    '  <div id="ex"></div>\n  <section class="card crea" id="crea" hidden></section>\n'
    '  <section class="card" id="card"></section>')
rep(".empty { color: var(--muted); }",
    """.empty { color: var(--muted); }
.filters label.check { display: flex; align-items: center; gap: 6px; font-size: 13px; color: var(--fg); }
.crea h3 { font-size: 13px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); margin: 0; }
.crea .q { font-size: 19px; }
.crea ul { margin: 0; padding-left: 0; list-style: none; display: grid; gap: 8px; }
.crea li { border-left: 3px solid var(--c, var(--line)); padding: 2px 0 2px 10px; }
.crea .src { font-size: 12px; color: var(--muted); }
.crea .ok::before { content: "✓ "; color: var(--mot); font-weight: 600; }
.crea .no { color: var(--muted); text-decoration: line-through; text-decoration-color: var(--line); }
.crea .var { font-size: 13px; color: var(--muted); margin-left: 18px; }
.crea .none { color: var(--prep); font-size: 13px; }""")
rep('const state = {chap: "", type: "", elem: "", lesson: "", index: 0, tile: 0};',
    'const state = {chap: "", type: "", elem: "", lesson: "", index: 0, tile: 0, crea: false, none: false, detail: false,\n'
    '  attrib: false, cats: {}};\n'
    'const CR = D.creation, CT = D.contraintes;\n'
    '// Un concept de phrase de création dont Sol n\'a retenu aucune contrainte de la fiche.\n'
    'const noneIn = s => CR[s.id] && s.occurrences.some(o => E[o.element].type === "concept" && (CT[E[o.element].fiche] || []).length\n'
    '  && (CR[s.id].attribution[o.element] || []).length === 0);')
rep("""  return S.map((s, i) => i).filter(i => inChap(i) && (!state.lesson || S[i].lesson === state.lesson) &&
    (!state.type || S[i].occurrences.some(matches)));""",
    """  return S.map((s, i) => i).filter(i => inChap(i) && (!state.lesson || S[i].lesson === state.lesson) &&
    (!state.type || S[i].occurrences.some(matches)) && (!state.crea || CR[S[i].id]) && (!state.none || noneIn(S[i])));""")
rep("  renderCard(o, s);\n  save();\n}",
    "  renderExercises(s);\n  if (state.attrib) renderCrea(s); else $(\"crea\").hidden = true;\n  if (state.detail) renderCard(o, s); else { $(\"card\").hidden = true; $(\"fiche\").hidden = true; }\n"
    "  save();\n}\n" + r"""
// Contraintes attribuées à une phrase de création : une rubrique par élément qui a des contraintes.
// Verbe + préposition du vocabulaire (« לגור ב ») écrit « לגור + ב־ » : maqaf après une préposition d'une lettre ;
// את (complément d'objet direct) n'est pas indiqué (user, 2026-12-07).
function withPrep(he) {
  const [inf, ...rest] = he.trim().split(/\s+/), p = rest.join(" ");
  if (!p || p === "את") return inf;
  return `${inf} + ${p}${/(^|\s)[בלמכ]$/.test(p) ? "־" : ""}`;
}
function constraintsOf(s) {
  const out = [], seen = new Set(), at = (CR[s.id] || {}).attribution || {};
  for (const o of s.occurrences) {
    const e = E[o.element] || {};
    if (seen.has(o.element)) continue;
    seen.add(o.element);
    if (e.type === "mot") { out.push({o, src: "vocabulaire (code)", items: [{c: `Utilise le mot « ${e.fr} »`, v: `Utilise le mot ${e.he}`, ok: true}]}); continue; }
    if (e.type === "verbe") { out.push({o, src: "vocabulaire (code)", items: [{c: `Utilise le verbe « ${e.fr} »`, v: `Utilise le verbe ${withPrep(e.he)}`, ok: true}]}); continue; }
    const list = CT[e.fiche] || [];
    if (!list.length) continue;
    if (e.type === "conjugaison") {  // variante : le ou les verbes de la phrase, à l'infinitif (user, 2026-12-07)
      // et le verbe en français à l'infinitif dans la contrainte du temps (user, 2026-12-07)
      const verbs = new Map(s.occurrences.filter(x => x.element === o.element && x.infinitif)
        .map(x => [x.infinitif, ((CR[s.id] || {}).verbes || {})[x.infinitif] || (x.traduction || "").split(/[,;]/)[0].trim()]));
      // le verbe + préposition du vocabulaire de la phrase, s'il y en a un pour ce verbe, donne la préposition
      const prep = new Map(s.occurrences.filter(x => (E[x.element] || {}).type === "verbe")
        .map(x => [E[x.element].he.trim().split(/\s+/)[0], withPrep(E[x.element].he)]));
      const items = [];
      for (const c of list) for (const [he, fr] of verbs) items.push({ok: true, v: `Utilise le verbe ${prep.get(he) || he}`,
        c: c.consigne.startsWith("Utilise le temps") && fr ? `${c.consigne} avec le verbe « ${fr} »` : c.consigne});
      out.push({o, src: "conjugaison (code)", items});
      continue;
    }
    const kept = at[o.element] || [];
    out.push({o, src: "concept (Sol)", items: list.map((c, k) => ({c: c.consigne, v: c.variante, ok: kept.includes(k)})), none: !kept.length});
  }
  return out;
}
function renderCrea(s) {
  const box = $("crea"), c = CR[s.id];
  if (!c) { box.hidden = true; return; }
  box.hidden = false;
  const rows = constraintsOf(s).map(r => {
    const e = E[r.o.element];
    return `<li class="t-${e.type}" style="border-left-color:var(--c)"><div class="src">${esc(r.src)} · ${mixed(label(r.o.element))}</div>
      ${r.items.map(x => `<div class="${x.ok ? "ok" : "no"}">${mixed(x.c)}</div>${x.v && x.ok ? `<div class="var">${mixed(x.v)}</div>` : ""}`).join("")}
      ${r.none ? `<div class="none">Aucune contrainte de la fiche retenue pour cette phrase.</div>` : ""}</li>`;
  }).join("");
  box.innerHTML = `<div class="panel-title">Détail de l'attribution des contraintes</div>
    ${c.he !== s.he ? `<div class="fr">Phrase nettoyée pour la création : ${heSpan(c.he)}</div>` : ""}
    <ul>${rows || '<li class="empty">Aucune contrainte.</li>'}</ul>`;
}""")
rep('$("fLesson").addEventListener("change", () => { state.lesson = $("fLesson").value; reset(); });',
    '$("fLesson").addEventListener("change", () => { state.lesson = $("fLesson").value; reset(); });\n'
    '$("fCrea").checked = state.crea; $("fNone").checked = state.none; $("fDetail").checked = state.detail;\n'
    '$("fCrea").addEventListener("change", () => { state.crea = $("fCrea").checked; reset(); });\n'
    '$("fNone").addEventListener("change", () => { state.none = $("fNone").checked; reset(); });\n'
    '$("fDetail").addEventListener("change", () => { state.detail = $("fDetail").checked; render(); });\n'
    '$("fAttrib").checked = state.attrib;\n'
    '$("fAttrib").addEventListener("change", () => { state.attrib = $("fAttrib").checked; render(); });')
# Catégories de contraintes cochées par défaut (l'état enregistré peut ne pas les avoir).
rep('try { Object.assign(state, JSON.parse(localStorage.getItem("explorateur-ch0-4") || "{}")); } catch (e) {}',
    'try { Object.assign(state, JSON.parse(localStorage.getItem("explorateur-ch0-4") || "{}")); } catch (e) {}\n'
    'state.cats = Object.assign({conjugaison: true, vocabulaire: true, declinaison: true,'
    '}, state.cats || {});')
# Énoncés des exercices focus et création (exercices.js).
i = html.index("function renderCard(")
html = html[:i] + open("exercices.js", encoding="utf-8").read() + "\n" + html[i:]
rep(".crea h3 {", """.exs { gap: 12px; }
.ex-grid { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(min(100%, 340px), 1fr)); }
.ex { border: 1px solid var(--line); border-left: 4px solid var(--c, var(--focus)); border-radius: 8px; padding: 10px 12px;
  display: grid; gap: 6px; align-content: start; }
.ex header { display: flex; gap: 8px; align-items: center; justify-content: space-between; flex-wrap: wrap; }
.ex h4 { margin: 0; font-size: 13px; color: var(--c, var(--focus)); }
.ex p { margin: 0; }
.ex-btns { display: flex; gap: 6px; }
.ex-btns button { font: inherit; font-size: 12px; padding: 3px 8px; border-radius: 6px; border: 1px solid var(--line);
  background: var(--panel); color: var(--fg); cursor: pointer; }
.ex-he { font-family: var(--he); font-size: 20px; line-height: 1.6; }
.ex-he mark { background: var(--hl-main); color: inherit; border-radius: 3px; }
.ex-he mark.c1 { background: var(--hl-second); } .ex-he mark.c2 { background: var(--hl-third); }
.ex-he mark.c3 { background: var(--hl-fourth); }
.ex-fr { color: var(--muted); }
.ex-qfr { font-size: 12.5px; font-style: italic; color: var(--muted); margin-top: -4px; text-align: right; }
.ex-given, .ex-note { font-size: 13px; color: var(--muted); }
.ex-ctr { margin: 0; padding-left: 18px; }
.ex-var { font-size: 13.5px; color: var(--muted); }
.ex-hint { font-size: 14px; background: var(--bg); border-radius: 6px; padding: 6px 8px; }
.ex-cats { display: flex; flex-wrap: wrap; gap: 6px 14px; font-size: 13px; align-items: center; }
.ex-cats label { display: inline-flex; gap: 4px; align-items: center; }
.ex-cats label.off { color: var(--muted); opacity: .6; }
.t-jdr, .t-cons, .t-trad { --c: var(--focus); }
.crea h3 {""")
open(sys.argv[2], "w", encoding="utf-8").write(html)
print(len(sentences), "phrases,", len(creation), "de création,", len(html) // 1024, "Ko")
