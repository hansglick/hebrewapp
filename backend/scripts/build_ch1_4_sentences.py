"""Le découpage des phrases des chapitres 1 à 4 en phrases simples (cf. demande explicite du user, 2026-11-22 : avant
le relevé des concepts et le placement des rôles), comme au chapitre 0 (scripts.build_element_data.split_sentence) :
une réplique par tiret de dialogue, une phrase par ponctuation finale ; la traduction est découpée de même.

Le nom du locuteur (« טלי: », « Tali : ») est retiré de toutes les phrases, découpées ou non, et gardé dans
« locuteur » ; seulement les noms de SPEAKERS (relevés à la main parmi les débuts « … : » du cours), pour ne pas
retirer « הפקיד שואל: » ni les lignes de conjugaison « עבר: …, הווה: … ».

Une phrase du cours qui ne se découpe pas garde son identifiant (« 1.01:3 ») ; sinon ses phrases simples sont
« 1.01:3-1 », « 1.01:3-2 »… et portent « origine » : l'identifiant de la phrase du cours. Une traduction qui ne se
découpe pas en autant de morceaux (hors HAND_FRENCH) est répétée sur chaque phrase simple et notée dans
« traduction_non_decoupee ».

Écrit data/ch1_4_sentences.json : {"phrases": {identifiant: {"lesson", "he", "fr"[, "locuteur"][, "origine"]}},
"traduction_non_decoupee": [identifiant de phrase du cours]} ; aucun autre fichier n'est modifié. Aucun appel.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_4_sentences
"""

import json
import re
import sys

from app.config import DATA_DIR
from scripts.build_element_data import FRENCH_END, FRENCH_END_LOOSE
from scripts.build_revision_phrase_analysis import HEBREW_LETTER, SENTENCE_END, TURN
from scripts.revision_scope import phrase_key

PHRASES = DATA_DIR / "item_phrase.json"
OUTPUT = DATA_DIR / "ch1_4_sentences.json"
CHAPTERS = ("1", "2", "3", "4")
SPEAKERS = {
    "טלי", "נועה", "מוכרת", "הדר", "דן", "ערן", "ישראל", "ליאור רז", "הבן", "האבא", "מזכירה", "קריינות", "החתול",
    "דור", "הבנקאי", "אורן", "רם", "יעל", "הבוס", "קריין", "עומר", "מיכל", "הרופא", "מיכאל", "אורי", "האישה",
    "איתן", "המלצרית", "רועי", "שי", "שגיא", "שרון", "הגבר", "דליה", "אביב גפן", "אילן", "אייל", "שרית", "אפרת",
    "אסתי", "כוכבה", "ראובן", "האיש", "שירה", "רן", "הפקיד", "ירון", "עלמה", "דורון", "דנה", "העובד",
}
HEBREW_SPEAKER = re.compile(r"^\s*([א-ת\"' ]{1,25}?)\s*:\s*")
FRENCH_SPEAKER = re.compile(r"^\s*[-–—]?\s*[^:\"«]{1,30}?\s?:\s*")
# Les traductions que les règles ne découpent pas (citation coupée par l'incise).
HAND_FRENCH = {"1.39:30": ["\"Pourquoi ai-je tant mangé ?\"", "a dit Stéphane, \"Je dois perdre du poids\"."]}


def speaker_of(text: str) -> tuple[str, str]:
    """(locuteur, reste) si le texte commence par un nom de SPEAKERS suivi de « : »."""
    m = HEBREW_SPEAKER.match(text)
    if m and m.group(1).strip() in SPEAKERS:
        return m.group(1).strip(), text[m.end():]
    return "", text


def utterances(hebrew: str) -> list[tuple[str, str]]:
    """(locuteur, phrase) : une réplique par tiret de dialogue, une phrase par ponctuation finale."""
    result = []
    for turn in TURN.split(hebrew):
        speaker, rest = speaker_of(turn.strip())
        pieces = []
        for s in SENTENCE_END.split(rest):
            if pieces and open_quote(pieces[-1]):  # jamais de coupure à l'intérieur d'une citation
                pieces[-1] += " " + s
            else:
                pieces.append(s)
        result += [(speaker, s.strip()) for s in pieces if HEBREW_LETTER.search(s)]
    return result


def open_quote(text: str) -> bool:
    """Une citation ouverte et pas refermée (les guillemets des sigles, צה"ל, ne comptent pas)."""
    return len(re.findall(r"(?<![א-ת])[\"”“]|[\"”“](?![א-ת])", text)) % 2 == 1


def without_speaker(fr: str) -> str:
    return FRENCH_SPEAKER.sub("", fr, count=1).strip()


def french_parts(pid: str, fr: str, parts: list[tuple[str, str]]) -> list[str] | None:
    if pid in HAND_FRENCH:
        return HAND_FRENCH[pid]
    for pattern in (FRENCH_END, FRENCH_END_LOOSE):
        pieces = [f.strip().rstrip(";").strip() for f in pattern.split(fr) if f.strip()]
        if len(pieces) == len(parts):
            # Un locuteur ouvre sa réplique : son nom n'est retiré que de la phrase qui le porte en hébreu.
            starts = [i == 0 or parts[i][0] != parts[i - 1][0] for i in range(len(parts))]
            return [without_speaker(f) if parts[i][0] and starts[i] else f for i, f in enumerate(pieces)]
    return None


def main() -> None:
    course = json.loads(PHRASES.read_text(encoding="utf-8"))
    sentences, unsplit, split, speakers = {}, [], 0, 0
    pids = sorted((f"{code}:{i}" for code, phrases in course.items() if code.split(".")[0] in CHAPTERS
                   for i in range(len(phrases))), key=phrase_key)
    for pid in pids:
        code, i = pid.split(":")
        phrase = course[code][int(i)]
        parts = utterances(phrase["hebrew"])
        speakers += any(s for s, _ in parts)
        if len(parts) < 2:
            speaker, he = parts[0] if parts else ("", phrase["hebrew"].strip())
            fr = without_speaker(phrase["french"]) if speaker else phrase["french"].strip()
            sentences[pid] = {"lesson": code, "he": he, "fr": fr, **({"locuteur": speaker} if speaker else {})}
            continue
        split += 1
        french = french_parts(pid, phrase["french"], parts)
        if french is None:
            unsplit.append(pid)
            french = [phrase["french"].strip()] * len(parts)
        for n, ((speaker, he), fr) in enumerate(zip(parts, french), 1):
            sentences[f"{pid}-{n}"] = {"lesson": code, "he": he, "fr": fr,
                                       **({"locuteur": speaker} if speaker else {}), "origine": pid}
    OUTPUT.write_text(json.dumps({"phrases": sentences, "traduction_non_decoupee": unsplit}, ensure_ascii=False,
                                 indent=1), encoding="utf-8")
    print(f"{len(pids)} phrases du cours, {split} découpées → {len(sentences)} phrases simples ; locuteur retiré : "
          f"{speakers} phrases ; traduction non découpée : {len(unsplit)} → {OUTPUT.name}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
