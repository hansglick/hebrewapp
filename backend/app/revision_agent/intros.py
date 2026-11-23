"""Page « mode texte » : l'accueil du prof de chaque tâche, enregistré une fois pour toutes (cf. demande explicite du
user, scripts/build_revision_intros.py), dans les deux modes de langue : texte, traduction et voix. Au lancement d'une
séance, il est joué tout de suite (cf. TextTeacher.events), sans attendre le prof ni la synthèse de sa voix, et sans
les payer ; avec un autre modèle de voix que celui de l'enregistrement, seul son texte sert, dit à la volée.
"""

import json
import random
import wave
from functools import cache

from app.config import DATA_DIR

INTROS_DIR = DATA_DIR / "revision_intros"
INTROS_FILE = INTROS_DIR / "intros.json"  # {tâche: {mode: {"text", "french", "hebrew", "spoken", "audio"}}}
INTRO_TTS_MODEL = "gemini-3.8-flash-lite-tts"  # la voix par défaut de la page (cf. config.TTS_MODELS)
INTRO_VOICE = "Enceladus"  # la voix fixe de la page (cf. RevisionAgentScreen.VOICE)

# L'au revoir du prof, le même pour toutes les tâches (cf. demande explicite du user) : un texte fixe par mode de
# langue, enregistré avec les accueils (sous cette clé d'intros.json), joué à la fin de la séance à la place de sa
# dernière prise de parole (cf. TextTeacher.end). Une seule phrase : un seul segment (cf. session.translate_segment).
FAREWELL = "au_revoir"
FAREWELL_HEBREW = "טוֹב, אָז נִרְאֶה לִי שֶׁעָבַרְנוּ עַל הַכֹּל לְהַיּוֹם, תִּשְׁמֹר עַל עַצְמְךָ וְנִתְרָאֶה בְּקָרוֹב!"
FAREWELL_FRENCH = "Bon, eh bien, je crois qu'on a fait le tour pour aujourd'hui, porte-toi bien et à très vite !"
FAREWELL_TEXTS = {
    "he": {"text": FAREWELL_HEBREW, "french": FAREWELL_FRENCH, "hebrew": FAREWELL_HEBREW, "spoken": "he"},
    "fr": {"text": FAREWELL_FRENCH, "french": FAREWELL_FRENCH, "hebrew": FAREWELL_HEBREW, "spoken": "fr"},
}

# Les félicitations du prof après une phrase réussie (tâche « Déclinaison », page texte, cf. demande explicite du user) :
# en hébreu, écrites à la main avec leur traduction (affichées comme une réplique du prof), enregistrées avec les
# accueils (sous cette clé d'intros.json, une liste) ; l'une d'elles, tirée au hasard, est jouée à la place du prof (cf.
# DeclensionSession.judge). Chacune, une seule phrase : un seul segment (cf. session.translate_segment).
CONGRATULATIONS = "felicitations"
CONGRATULATIONS_TEXTS = [{"text": hebrew, "french": french, "hebrew": hebrew, "spoken": "he"} for hebrew, french in (
    ("כָּל הַכָּבוֹד!", "Bravo !"),
    ("מְצֻיָּן!", "Excellent !"),
    ("יוֹפִי, בְּדִיּוּק!", "Super, c'est exactement ça !"),
    ("נָכוֹן מְאוֹד!", "Très juste !"),
    ("מֻשְׁלָם!", "Parfait !"),
    ("יָפֶה מְאוֹד!", "Très bien !"),
)]


def lines(pairs) -> list[dict]:
    """Des répliques hébraïques écrites à la main avec leur traduction (affichée seulement), au format des félicitations."""
    return [{"text": hebrew, "french": french, "hebrew": hebrew, "spoken": "he"} for hebrew, french in pairs]


# Tâche « Question », page texte (cf. demande explicite du user) : l'accueil, en hébreu seulement, en plusieurs
# versions (une tirée au hasard à chaque séance), écrit à la main avec sa traduction ; sans question finale (« tu es
# prêt ? ») : la première phrase s'affiche dès qu'il est fini (cf. QuestionSession.tick). Enregistrés sous la clé de
# la tâche, mode « he », une liste.
QUESTION_INTROS = lines((
    ("שָׁלוֹם! הַיּוֹם אֲנַחְנוּ מְתַרְגְּלִים שְׁאֵלוֹת. אֲנִי מַרְאֶה לְךָ מִשְׁפָּט, וְאַתָּה שׁוֹאֵל אֶת הַשְּׁאֵלָה "
     "שֶׁהַתְּשׁוּבָה שֶׁלָּהּ הִיא הַחֵלֶק הַמְּסֻמָּן. בּוֹא נַתְחִיל!",
     "Salut ! Aujourd'hui, on s'entraîne à poser des questions. Je te montre une phrase, et tu poses la question dont "
     "la réponse est la partie surlignée. On commence !"),
    ("שָׁלוֹם, מָה נִשְׁמַע? הַיּוֹם אַתָּה שׁוֹאֵל אֶת הַשְּׁאֵלוֹת! בְּכָל מִשְׁפָּט יֵשׁ חֵלֶק מְסֻמָּן, וְזֹאת "
     "הַתְּשׁוּבָה. אַתָּה צָרִיךְ לִמְצֹא אֶת הַשְּׁאֵלָה. אָז בּוֹא נַתְחִיל!",
     "Salut, ça va ? Aujourd'hui, c'est toi qui poses les questions ! Dans chaque phrase, une partie est surlignée : "
     "c'est la réponse. À toi de trouver la question. Allez, on commence !"),
    ("הֵי! עַכְשָׁיו מְשַׂחֲקִים הָפוּךְ: אֲנִי נוֹתֵן לְךָ אֶת הַתְּשׁוּבָה, וְאַתָּה מוֹצֵא אֶת הַשְּׁאֵלָה. הַחֵלֶק "
     "הַמְּסֻמָּן בַּמִּשְׁפָּט הוּא מָה שֶׁהַשְּׁאֵלָה שֶׁלְּךָ מְבַקֶּשֶׁת. קָדִימָה!",
     "Hé ! Maintenant, on joue à l'envers : je te donne la réponse, et toi, tu trouves la question. La partie "
     "surlignée de la phrase, c'est ce que ta question demande. C'est parti !"),
))
# Ses transitions entre deux phrases (cf. demande explicite du user) : après une question réussie, une félicitation et
# l'annonce de la phrase suivante, en une phrase ; après « Question suivante » (la phrase passée), sans félicitation.
# Jamais deux fois la même dans une séance, tant qu'il en reste (cf. QuestionSession.line).
QUESTION_SUCCESS = "question_reussie"
QUESTION_SUCCESS_TEXTS = lines((
    ("יָפֶה מְאוֹד! וּמָה עִם הַמִּשְׁפָּט הַזֶּה?", "Très bien ! Et avec cette phrase ?"),
    ("מְצֻיָּן! הִנֵּה הַמִּשְׁפָּט הַבָּא.", "Excellent ! Voici la phrase suivante."),
    ("כָּל הַכָּבוֹד! עוֹבְרִים לַמִּשְׁפָּט הַבָּא.", "Bravo ! On passe à la phrase suivante."),
    ("נָכוֹן מְאוֹד! וְעַכְשָׁיו, הַמִּשְׁפָּט הַזֶּה.", "Très juste ! Et maintenant, cette phrase-ci."),
    ("סוּפֶּר! בּוֹא נִרְאֶה אֶת הַבָּא.", "Super ! Voyons la suivante."),
    ("יוֹפִי! וּמָה תִּשְׁאַל כָּאן?", "Super ! Et ici, que demanderais-tu ?"),
    ("מֻשְׁלָם! מַמְשִׁיכִים.", "Parfait ! On continue."),
    ("טוֹב מְאוֹד! וְהִנֵּה עוֹד אֶחָד.", "Très bien ! Et en voici une autre."),
))
QUESTION_SKIP = "question_passee"
QUESTION_SKIP_TEXTS = lines((
    ("טוֹב, עוֹבְרִים לַמִּשְׁפָּט הַבָּא.", "Bon, on passe à la phrase suivante."),
    ("בְּסֵדֶר, הִנֵּה מִשְׁפָּט אַחֵר.", "D'accord, voici une autre phrase."),
    ("אוֹקֵיי, בּוֹא נְנַסֶּה אֶת הַבָּא.", "OK, essayons la suivante."),
))
# Tâche « Expression libre », page texte (cf. demande explicite du user) : comme la tâche « Question », un accueil
# en hébreu seulement, en trois versions, sans question finale (la première question est dite dès qu'il est fini).
EXPRESSION_INTROS = lines((
    ("שָׁלוֹם! הַיּוֹם אֲנַחְנוּ מְדַבְּרִים. אֲנִי שׁוֹאֵל אוֹתְךָ שְׁאֵלָה, וְאַתָּה עוֹנֶה בְּמִשְׁפָּט שָׁלֵם. "
     "בּוֹא נַתְחִיל!",
     "Salut ! Aujourd'hui, on discute. Je te pose une question, et tu réponds par une phrase complète. On commence !"),
    ("שָׁלוֹם, מָה שְׁלוֹמְךָ? הַיּוֹם אֲנִי שׁוֹאֵל וְאַתָּה עוֹנֶה. תַּעֲנֶה תָּמִיד בְּמִשְׁפָּט שָׁלֵם, וְאִם אַתָּה "
     "צָרִיךְ עֶזְרָה, יֵשׁ רֶמֶז לְיַד הַשְּׁאֵלָה. קָדִימָה!",
     "Salut, comment vas-tu ? Aujourd'hui, je pose les questions et tu réponds. Réponds toujours par une phrase "
     "complète, et si tu as besoin d'aide, il y a un indice à côté de la question. Allez !"),
    ("הֵי! בּוֹא נְדַבֵּר קְצָת בְּעִבְרִית. אֲנִי אֶשְׁאַל אוֹתְךָ כַּמָּה שְׁאֵלוֹת, וְאַתָּה תַּעֲנֶה בְּמִשְׁפָּטִים "
     "שְׁלֵמִים, אֵיךְ שֶׁאַתָּה רוֹצֶה. מַתְחִילִים!",
     "Hé ! Parlons un peu hébreu. Je vais te poser quelques questions, et tu réponds par des phrases complètes, comme "
     "tu veux. On commence !"),
))
# Ses transitions entre deux questions, comme celles de la tâche « Question », mais qui annoncent une question (pas une
# phrase) ; jamais deux fois la même dans une séance (cf. ExpressionTextSession.line).
EXPRESSION_SUCCESS = "expression_reussie"
EXPRESSION_SUCCESS_TEXTS = lines((
    ("יָפֶה מְאוֹד! וְעַכְשָׁיו, שְׁאֵלָה אַחֶרֶת.", "Très bien ! Et maintenant, une autre question."),
    ("מְצֻיָּן! הִנֵּה הַשְּׁאֵלָה הַבָּאָה.", "Excellent ! Voici la question suivante."),
    ("כָּל הַכָּבוֹד! עוֹבְרִים לַשְּׁאֵלָה הַבָּאָה.", "Bravo ! On passe à la question suivante."),
    ("נָכוֹן מְאוֹד! בּוֹא נַמְשִׁיךְ.", "Très juste ! Continuons."),
    ("סוּפֶּר! עוֹד שְׁאֵלָה.", "Super ! Encore une question."),
    ("יוֹפִי! תַּקְשִׁיב לַשְּׁאֵלָה הַבָּאָה.", "Super ! Écoute la question suivante."),
    ("מֻשְׁלָם! מַמְשִׁיכִים.", "Parfait ! On continue."),
    ("טוֹב מְאוֹד! וְהִנֵּה עוֹד אַחַת.", "Très bien ! Et en voici une autre."),
))
EXPRESSION_SKIP = "expression_passee"
EXPRESSION_SKIP_TEXTS = lines((
    ("טוֹב, עוֹבְרִים לַשְּׁאֵלָה הַבָּאָה.", "Bon, on passe à la question suivante."),
    ("בְּסֵדֶר, הִנֵּה שְׁאֵלָה אַחֶרֶת.", "D'accord, voici une autre question."),
    ("אוֹקֵיי, בּוֹא נְנַסֶּה אֶת הַבָּאָה.", "OK, essayons la suivante."),
))
# Tâche « Mot », page texte (cf. demande explicite du user) : construire une phrase sous contraintes ; un accueil en
# hébreu seulement, en trois versions, sans question finale (les premières contraintes s'affichent dès qu'il est fini).
WORD_INTROS = lines((
    ("שָׁלוֹם! הַיּוֹם אַתָּה בּוֹנֶה מִשְׁפָּטִים. עַל הַמָּסָךְ יֵשׁ מִלָּה, פֹּעַל אוֹ כְּלָל, וְאַתָּה אוֹמֵר מִשְׁפָּט "
     "מִשֶּׁלְּךָ אִתָּם. בּוֹא נַתְחִיל!",
     "Salut ! Aujourd'hui, tu construis des phrases. À l'écran, il y a un mot, un verbe ou une règle, et tu dis ta "
     "propre phrase avec eux. On commence !"),
    ("שָׁלוֹם, מָה שְׁלוֹמְךָ? הַיּוֹם נִבְנֶה מִשְׁפָּטִים. בְּכָל פַּעַם יֵשׁ עַל הַמָּסָךְ כַּמָּה מִלִּים, וְאַתָּה "
     "מִשְׁתַּמֵּשׁ בָּהֶן בְּמִשְׁפָּט אֶחָד. אִם אַתָּה צָרִיךְ עֶזְרָה, יֵשׁ רֶמֶז. קָדִימָה!",
     "Salut, comment vas-tu ? Aujourd'hui, on construit des phrases. À chaque fois, il y a quelques mots à l'écran, et "
     "tu les utilises dans une seule phrase. Si tu as besoin d'aide, il y a un indice. Allez !"),
    ("הֵי! בּוֹא נְשַׂחֵק קְצָת עִם מִלִּים. אֲנִי נוֹתֵן לְךָ מִלִּים, וְאַתָּה מַמְצִיא מִשְׁפָּט, אֵיךְ שֶׁאַתָּה "
     "רוֹצֶה. מַתְחִילִים!",
     "Hé ! Jouons un peu avec les mots. Je te donne des mots, et tu inventes une phrase, comme tu veux. On commence !"),
))
# Ses transitions : réussie, une félicitation qui annonce la phrase du cours, dite juste après (cf. demande explicite du
# user : lui ouvrir l'esprit) ; passée, l'annonce des contraintes suivantes. Jamais deux fois la même dans une séance
# (cf. WordTextSession.line).
WORD_SUCCESS = "mot_reussi"
WORD_SUCCESS_TEXTS = lines((
    ("יָפֶה מְאוֹד! הִנֵּה עוֹד מִשְׁפָּט אֶפְשָׁרִי:", "Très bien ! Voici une autre phrase possible :"),
    ("מְצֻיָּן! בַּשִּׁעוּר הָיָה הַמִּשְׁפָּט הַזֶּה:", "Excellent ! Dans le cours, il y avait cette phrase :"),
    ("כָּל הַכָּבוֹד! וְהִנֵּה דֻּגְמָה מֵהַשִּׁעוּר:", "Bravo ! Et voici un exemple du cours :"),
    ("נָכוֹן מְאוֹד! אֶפְשָׁר גַּם לְהַגִּיד כָּךְ:", "Très juste ! On peut aussi dire ceci :"),
    ("סוּפֶּר! תַּקְשִׁיב לְמִשְׁפָּט מֵהַשִּׁעוּר:", "Super ! Écoute une phrase du cours :"),
    ("מֻשְׁלָם! הִנֵּה עוֹד אֶפְשָׁרוּת:", "Parfait ! Voici une autre possibilité :"),
    ("טוֹב מְאוֹד! וּבַשִּׁעוּר אָמַרְנוּ כָּךְ:", "Très bien ! Et dans le cours, on a dit ceci :"),
    ("יוֹפִי! גַּם זֶה מִשְׁפָּט טוֹב:", "Super ! Voici aussi une bonne phrase :"),
))
WORD_SKIP = "mot_passe"
WORD_SKIP_TEXTS = lines((
    ("טוֹב, עוֹבְרִים לַמִּשְׁפָּט הַבָּא.", "Bon, on passe à la phrase suivante."),
    ("בְּסֵדֶר, הִנֵּה מִלִּים אֲחֵרוֹת.", "D'accord, voici d'autres mots."),
    ("אוֹקֵיי, בּוֹא נְנַסֶּה אֶת הַבָּא.", "OK, essayons le suivant."),
))
# Les accueils écrits à la main (tâche → ses versions, cf. intro).
WRITTEN_INTROS = {"question": QUESTION_INTROS, "expression": EXPRESSION_INTROS, "mot": WORD_INTROS}
# Les répliques enregistrées en liste (clé d'intros.json → leurs textes, cf. recorded).
RECORDED_LINES = {CONGRATULATIONS: CONGRATULATIONS_TEXTS, QUESTION_SUCCESS: QUESTION_SUCCESS_TEXTS,
                  QUESTION_SKIP: QUESTION_SKIP_TEXTS, EXPRESSION_SUCCESS: EXPRESSION_SUCCESS_TEXTS,
                  EXPRESSION_SKIP: EXPRESSION_SKIP_TEXTS, WORD_SUCCESS: WORD_SUCCESS_TEXTS, WORD_SKIP: WORD_SKIP_TEXTS}


@cache
def intros() -> dict:
    try:
        return json.loads(INTROS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


@cache
def recording(name: str) -> bytes:
    with wave.open(str(INTROS_DIR / name), "rb") as wav:
        return wav.readframes(wav.getnframes())


def intro(task: str, language: str, tts_model: str | None, voice: str) -> dict | None:
    """L'accueil enregistré de la tâche dans ce mode de langue ({"text", "french", "hebrew", "spoken", "pcm"}, pcm :
    sa voix, None si elle n'a pas été enregistrée avec ce modèle et cette voix) ; None s'il n'y en a pas."""
    same_voice = tts_model == INTRO_TTS_MODEL and voice == INTRO_VOICE
    if task in WRITTEN_INTROS:
        # Écrit à la main, en plusieurs versions, en hébreu seulement (cf. QUESTION_INTROS) : une au hasard, sa voix
        # enregistrée si elle l'a été (sinon dite à la volée).
        entry = random.choice(WRITTEN_INTROS[task])
        done = intros().get(task, {}).get("he")
        audio = {e["text"]: e["audio"] for e in done} if isinstance(done, list) else {}
        return {**entry, "pcm": recording(audio[entry["text"]]) if same_voice and entry["text"] in audio else None}
    entry = intros().get(task, {}).get(language)
    if not entry:
        return None
    return {**entry, "pcm": recording(entry["audio"]) if same_voice else None}


def recorded(key: str, tts_model: str | None, voice: str) -> list[dict]:
    """Des répliques enregistrées en liste (cf. RECORDED_LINES : {"text", "french", "hebrew", "spoken", "pcm"}, cf.
    intro) : leur voix enregistrée si elle l'a été avec ce modèle et cette voix, sinon dites à la volée."""
    done = {entry["text"]: entry for entry in intros().get(key, [])}
    same_voice = tts_model == INTRO_TTS_MODEL and voice == INTRO_VOICE
    return [{**entry, "pcm": recording(done[entry["text"]]["audio"]) if same_voice and entry["text"] in done else None}
            for entry in RECORDED_LINES[key]]


def congratulations(tts_model: str | None, voice: str) -> list[dict]:
    """Les félicitations (cf. recorded)."""
    return recorded(CONGRATULATIONS, tts_model, voice)


def farewells(tts_model: str | None, voice: str) -> dict:
    """L'au revoir de chaque mode de langue ({mode: {"text", "french", "hebrew", "spoken", "pcm"}}, cf. intro) : sa voix
    enregistrée si elle l'a été avec ce modèle et cette voix, sinon dite à la volée."""
    recorded = intros().get(FAREWELL, {})
    same_voice = tts_model == INTRO_TTS_MODEL and voice == INTRO_VOICE
    return {mode: {**entry, "pcm": recording(recorded[mode]["audio"])
                   if same_voice and mode in recorded and recorded[mode]["text"] == entry["text"] else None}
            for mode, entry in FAREWELL_TEXTS.items()}
