const fs = require("fs"), vm = require("vm");
const h = fs.readFileSync("C:/projets/livecoach/artifacts/explorer_creation.html", "utf8");
const data = h.match(/<script id="data" type="application\/json">([\s\S]*?)<\/script>/)[1];
const code = [...h.matchAll(/<script(?![^>]*id="data")[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1])[0];
const els = {};
const mk = id => ({id, innerHTML: "", value: "", checked: false, disabled: false, hidden: false, className: "", textContent: "",
  addEventListener() {}, querySelectorAll() { return []; }, querySelector() { return null; }});
global.document = {getElementById: id => id === "data" ? {textContent: data} : (els[id] ||= mk(id)), addEventListener() {}};
global.localStorage = {getItem() { return null; }, setItem() {}};
vm.runInThisContext(code + "\n" + fs.readFileSync("ex_test_body.js", "utf8"));
