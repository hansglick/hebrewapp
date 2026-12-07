"""Page web des questions de jeu de rôle : creation_questions_ch0_4.json (1 000 phrases) →
C:/projets/livecoach/artifacts/questions_ouvertes.html"""
import json
import sys
sys.path.insert(0, ".")
from sol_questions_ouvertes import S, label

R = json.load(open("C:/projets/hebrew-app/backend/data/creation_questions_ch0_4.json", encoding="utf-8"))
data = {}
for ch, items in R.items():
    out = []
    for p in items:
        s = S[p["id"]]
        els = {}
        for o in s["occurrences"]:
            if o["element"] not in p["elements"]:
                continue
            e = els.setdefault(o["element"], {"label": label(o), "pieces": []})
            for v in o["roles"].values():
                for x in (v if isinstance(v, list) else [v]):
                    e["pieces"].append(x if isinstance(x, list) else [x, 0, 999])
        toks = ["" if k in p.get("masque", []) else t for k, t in enumerate(s["tokens"])]
        out.append({"lesson": p["lesson"], "tokens": toks, "he": p["he"], "fr": p["fr"], "pb": p.get("probleme", ""),
                    "q": p.get("question", ""), "qfr": p.get("traduction", ""), "repris": p.get("mots_repris", []),
                    "els": list(els.values())})
    data[ch] = out

HTML = r"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Questions jeu de rôle</title>
<style>
:root{--bg:#faf9f6;--card:#fff;--ink:#222;--muted:#6b6b6b;--line:#e4e1da}
@media (prefers-color-scheme:dark){:root{--bg:#1b1b1a;--card:#252524;--ink:#eee;--muted:#a3a3a3;--line:#3a3a38}}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:24px 16px 60px}
h1{font-size:22px;margin:0 0 4px}.sub{color:var(--muted);margin:0 0 18px;font-size:14px}
select{font:inherit;padding:6px 10px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:14px 0}
.lab{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);margin:10px 0 2px}
.he{direction:rtl;text-align:right;font-size:22px;font-family:"Noto Sans Hebrew","Arial Hebrew",Arial,sans-serif}
.fr{color:var(--muted);font-size:15px}
.n{float:left;color:var(--muted);font-size:13px}
mark{border-radius:4px;padding:0 1px;color:inherit}
.leg{display:flex;flex-wrap:wrap;gap:6px 14px;margin-top:8px;font-size:14px}
.leg span{display:inline-flex;align-items:center;gap:6px}.sw{width:12px;height:12px;border-radius:3px;display:inline-block}
.warn{margin-top:8px;font-size:14px;color:#b5651d}
</style></head><body><main>
<h1>Questions de jeu de rôle</h1>
<p class="sub">1 000 phrases jugées naturelles (200 / 300 / 300 / 100 / 100) · question générée par Sol en visant d'abord le naturel · éléments grammaticaux du chapitre surlignés dans la réponse</p>
<label>Chapitre <select id="ch"></select></label> <label style="margin-left:14px"><input type="checkbox" id="pb"> seulement les phrases signalées par Sol</label> <span id="cnt" class="fr" style="margin-left:10px"></span>
<div id="list"></div>
</main>
<script>
const D = __DATA__;
const COLORS = ["rgba(230,159,0,.35)","rgba(86,180,233,.35)","rgba(0,158,115,.35)","rgba(204,121,167,.4)","rgba(213,94,0,.3)"];
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"})[c]);
const sel = document.getElementById("ch");
Object.keys(D).forEach(c => sel.add(new Option("Chapitre " + c, c)));
function tokenHtml(tok, i, els) {
  const col = new Array(tok.length).fill(-1);
  els.forEach((e, k) => e.pieces.forEach(([t, a, b]) => { if (t === i) for (let j = a; j < Math.min(b, tok.length); j++) col[j] = k; }));
  let out = "", j = 0;
  while (j < tok.length) {
    let k = j; while (k < tok.length && col[k] === col[j]) k++;
    const part = esc(tok.slice(j, k));
    out += col[j] < 0 ? part : `<mark style="background:${COLORS[col[j] % COLORS.length]}">${part}</mark>`;
    j = k;
  }
  return out;
}
function render() {
  const all = D[sel.value], only = document.getElementById("pb").checked;
  const items = all.map((p, n) => ({...p, n})).filter(p => !only || p.pb);
  document.getElementById("cnt").textContent = `${items.length} phrases sur ${all.length}, ${all.filter(p => p.pb).length} signalées`;
  document.getElementById("list").innerHTML = items.map(p => `
  <div class="card"><span class="n">${p.n + 1} · leçon ${esc(p.lesson)}</span>
    <div class="lab">Question</div><div class="he">${esc(p.q)}</div><div class="fr">${esc(p.qfr)}</div>
    <div class="lab">Phrase du cours (réponse possible)</div>
    <div class="he">${p.tokens.map((t, i) => tokenHtml(t, i, p.els)).filter(x => x).join(" ")}</div><div class="fr">${esc(p.fr)}</div>
    <div class="leg">${p.els.map((e, k) => `<span><i class="sw" style="background:${COLORS[k % COLORS.length]}"></i>${esc(e.label)}</span>`).join("")}</div>
    ${p.pb ? `<div class="warn">Signalée par Sol : ${esc(p.pb)}</div>` : ""}
    ${p.repris.length ? `<div class="warn">Mots repris dans la question : <span class="he" style="font-size:16px">${esc(p.repris.join(" · "))}</span></div>` : ""}
  </div>`).join("");
}
sel.onchange = render; document.getElementById("pb").onchange = render; render();
</script></body></html>"""
open("C:/projets/livecoach/artifacts/questions_ouvertes.html", "w", encoding="utf-8").write(
    HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False)))
print(sum(len(v) for v in data.values()), "phrases ;", sum(1 for v in data.values() for p in v if not p["els"]), "sans surlignage")
