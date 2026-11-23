// Le clavier hébreu de l'application (cf. HebrewInput, HebrewKeyboard) : la touche latine → la lettre hébraïque,
// et les formes finales ; à part pour que HebrewInput.jsx n'exporte que des composants (fast refresh).

// Mapping du clavier hébreu physique français AZERTY (cf.
// instructions/keyboard/example.jpg — vrai sticker de clavier bilingue
// hébreu/AZERTY vendu dans le commerce). Contrairement au clavier QWERTY,
// AZERTY inverse physiquement A<->Q, Z<->W et M<->; : chaque lettre hébraïque
// reste donc sur la MÊME touche physique que sur un clavier hébreu/QWERTY
// standard, mais son étiquette latine change en conséquence (ex: la touche
// physique "A/Q" porte ש sur un clavier hébreu/QWERTY ; sur AZERTY cette
// même touche physique s'appelle "Q", donc q -> ש ici, pas a).
// a et z tombent sur des touches de ponctuation du clavier hébreu (/ et '),
// pas sur une lettre — comportement authentique du clavier réel, pas un
// oubli. צ/ת/ץ sont sur les touches de ponctuation ,/;/ : (accessibles
// uniquement via ces touches sur un vrai clavier, pas via une lettre a-z).
export const TRANSLIT_MAP = {
  a: "/",
  b: "נ",
  c: "ב",
  d: "ג",
  e: "ק",
  f: "כ",
  g: "ע",
  h: "י",
  i: "ן",
  j: "ח",
  k: "ל",
  l: "ך",
  m: "ף",
  n: "מ",
  o: "ם",
  p: "פ",
  q: "ש",
  r: "ר",
  s: "ד",
  t: "א",
  u: "ו",
  v: "ה",
  w: "ז",
  x: "ס",
  y: "ט",
  z: "'",
  ",": "צ",
  ";": "ת",
  ":": "ץ",
};

export const FINAL_FORMS = { כ: "ך", מ: "ם", נ: "ן", פ: "ף", צ: "ץ" };

export function finalizeWordAt(text, cursor) {
  const i = cursor - 1;
  if (i < 0) return text;
  const finalForm = FINAL_FORMS[text[i]];
  if (!finalForm) return text;
  return text.slice(0, i) + finalForm + text.slice(i + 1);
}
