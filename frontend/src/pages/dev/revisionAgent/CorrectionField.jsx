// Le champ du crayon (cf. StudentAnswer) : la transcription de la réponse de
// l'élève, à corriger à la main. Le champ grandit avec son texte ; Entrée
// envoie, Maj+Entrée va à la ligne, Échap annule.
// L'interrupteur « Clavier hébreu » (cf. demande explicite du user) déroule
// sous le champ le clavier virtuel de l'application (cf. HebrewKeyboard), et
// fait alors écrire en hébreu les touches du clavier physique, comme
// HebrewInput (disposition AZERTY, formes finales à l'espace) ; éteint, on
// écrit normalement (une question en français…). Le choix est mémorisé.

import { useEffect, useRef, useState } from "react";
import { HebrewKeyboard } from "../../../components/HebrewInput";
import { TRANSLIT_MAP, finalizeWordAt } from "../../../components/hebrewKeys";
import "../../../components/HebrewInput.css";

const KEYBOARD_KEY = "ra-correction-keyboard";

function storedKeyboard() {
  try {
    return localStorage.getItem(KEYBOARD_KEY) === "true";
  } catch {
    return false;
  }
}

// Le champ prend la hauteur de son texte.
function growField(field) {
  if (!field) return;
  field.style.height = "auto";
  field.style.height = `${field.scrollHeight}px`;
}

export default function CorrectionField({ value, onChange, onSend, onCancel }) {
  const [keyboard, setKeyboard] = useState(storedKeyboard);
  const [activeKey, setActiveKey] = useState(null);
  const fieldRef = useRef(null);
  // Les gestionnaires natifs lisent toujours la dernière valeur.
  const latest = useRef({ value, onChange, keyboard });
  useEffect(() => {
    latest.current = { value, onChange, keyboard };
  });

  useEffect(() => {
    try {
      localStorage.setItem(KEYBOARD_KEY, keyboard ? "true" : "false");
    } catch {
      // stockage indisponible : le choix n'est simplement pas mémorisé
    }
  }, [keyboard]);

  useEffect(() => growField(fieldRef.current), [value]);

  // Remplace la sélection du champ par text et y replace le curseur ; space : la lettre d'avant passe d'abord en
  // forme finale.
  const insert = (text, space = false) => {
    const field = fieldRef.current;
    const { value: current, onChange: change } = latest.current;
    const start = field?.selectionStart ?? current.length;
    const end = field?.selectionEnd ?? current.length;
    const before = space ? finalizeWordAt(current.slice(0, start), start) : current.slice(0, start);
    change(before + text + current.slice(end));
    const at = start + text.length;
    requestAnimationFrame(() => {
      if (!field) return;
      field.focus();
      field.setSelectionRange(at, at);
    });
  };

  // Clavier allumé, la frappe physique s'écrit en hébreu (cf. HebrewInput, handleBeforeInput) : un écouteur natif,
  // React ne relayant pas l'annulation de « beforeinput ».
  useEffect(() => {
    const field = fieldRef.current;
    if (!field) return undefined;
    const onBeforeInput = (e) => {
      if (!latest.current.keyboard || e.inputType !== "insertText" || !e.data || e.data.length !== 1) return;
      if (/\s/.test(e.data)) {
        e.preventDefault();
        insert(e.data, true);
        return;
      }
      const key = /^[a-zA-Z]$/.test(e.data) ? e.data.toLowerCase() : e.data;
      if (!(key in TRANSLIT_MAP)) return;
      e.preventDefault();
      insert(TRANSLIT_MAP[key]);
    };
    field.addEventListener("beforeinput", onBeforeInput, true);
    return () => field.removeEventListener("beforeinput", onBeforeInput, true);
  }, []);

  const keyOf = (e) => (e.key === " " ? " " : /^[a-zA-Z]$/.test(e.key) ? e.key.toLowerCase() : e.key);

  return (
    <div className="ra-correction">
      <div className="ra-exchange-edit">
        <textarea
          ref={fieldRef}
          rows={1}
          dir="auto"
          lang="he"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            e.stopPropagation(); // pas l'envoi du champ principal (cf. StudentAnswer, onKeyDown)
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              onSend();
              return;
            }
            if (e.key === "Escape") {
              onCancel();
              return;
            }
            const key = keyOf(e);
            if (keyboard && (key === " " || key in TRANSLIT_MAP)) setActiveKey(key);
          }}
          onKeyUp={() => setActiveKey(null)}
          onBlur={() => {
            const finalized = finalizeWordAt(value, value.length);
            if (finalized !== value) onChange(finalized);
          }}
          aria-label="Ma réponse corrigée"
          autoFocus
        />
        <button type="button" className="ra-composer-send" onClick={onSend} disabled={!value.trim()}>
          Envoyer
        </button>
      </div>
      <div className="ra-correction-toggle">
        <span>Clavier hébreu</span>
        <button
          type="button"
          className={`switch${keyboard ? " on" : ""}`}
          role="switch"
          aria-checked={keyboard}
          aria-label="Afficher/masquer le clavier hébreu"
          onMouseDown={(e) => e.preventDefault()} // le champ garde le focus
          onClick={() => setKeyboard((on) => !on)}
        >
          <span className="switch-knob" />
        </button>
      </div>
      <HebrewKeyboard visible={keyboard} activeKey={activeKey} onKey={(key) => insert(key, key === " ")} />
    </div>
  );
}
