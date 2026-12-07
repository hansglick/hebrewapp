"""Restes de mise en page retirés des phrases des exercices de création (user, 2026-12-07) : nombres en toutes lettres
ou chiffres entre parenthèses, numérotation « 1) », en-têtes « Avantages : », émoticône. Les données du cours ne sont
pas touchées : id → (he, fr, indices des tokens masqués dans sentence_data)."""
NETTOYAGE = {
    "0.24:13": ("שי, בן 36, דוד בן 32 ונועה הכי קטנה בת 23.",
                "Shaï, 36 ans, David 32 ans et Noa la plus petite de 23 ans.", [3, 4, 8, 9, 15, 16]),
    "0.32:25": ("את החדר הוא מבקש בקומה גבוהה, בקומה העשירית במלון, משם הוא יכול לראות את העיר.",
                "Il demande la chambre à un étage élevé, au dixième étage de l'hôtel, d'où il peut voir la ville.", [8]),
    "0.32:16": ("ביום ראשון דוד מתחיל את השבוע.", "Le dimanche, David commence la semaine.", [2]),
    "1.23:23": ("ברבע לחמש אני עסוקה אבל אפשר להיפגש יותר מאוחר.",
                "À cinq heures moins le quart je suis occupée mais on peut se rencontrer plus tard.", [2, 3]),
    "1.34:28": ("העמלה לא יקרה, 250 שקלים לשנה.", "La commission n'est pas chère, 250 shekels par an.", [4, 5]),
    "1.17:25": ("מספר העולים בעלייה השלישית היה 35,000 עולים.",
                "Le nombre d'immigrants lors de la troisième alya était de 35 000 immigrants.", [7, 8, 9]),
    "2.08:21": ("יהיה כיף, אתה תראה!", "Ce sera amusant, tu verras !", []),
    "3.03:22": ("אתם יכולים למצוא אינספור אנשים שחולקים את הידע האקדמי שלהם וללמוד, כלומר לרכוש הרבה ידע.",
                "Vous pouvez trouver d'innombrables personnes qui partagent leurs connaissances académiques et apprendre, "
                "c'est-à-dire acquérir beaucoup de connaissances.", [0]),
    "3.03:23": ("אנחנו חושפים את החיים הפרטיים שלנו ולא תמיד יודעים איפה הגבול, כמעט הכול נחשף.",
                "Nous exposons notre vie privée et ne savons pas toujours où est la limite, presque tout est exposé.",
                [0, 1]),
    "3.03:21": ("זה מאפשר לנו לשמור על קשר ולתקשר עם משפחה וחברים שאיתם איבדנו קשר.",
                "Cela nous permet de garder le contact et de communiquer avec la famille et les amis avec qui nous avons "
                "perdu contact.", [0, 1]),
    "3.03:24": ("זה יכול לגרום לבעיות חמורות במערכת יחסים, קינאה, התמכרות לטלפון הסלולרי ואפילו חרדה.",
                "Cela peut causer de graves problèmes relationnels, de la jalousie, une addiction au téléphone portable "
                "et même de l'anxiété.", [0]),
}

# Lot 2 (user, 2026-12-07) : phrases naturelles ajoutées (--toutes), signalées par Sol à la génération des questions.
NETTOYAGE.update({
    "0.32:18": ("הוא עובד בתל אביב בקומה תשיעית בבניין חדש במרכז העיר.",
                "Il travaille à Tel Aviv au neuvième étage dans un nouveau bâtiment au centre-ville.", [6]),
    "0.32:22": ("זה הביקור השני שלו בעיר.", "C'est sa deuxième visite dans la ville.", [3]),
    "0.24:15": ("סבא שלמה בן 72 וסבתא חנה בת 68.", "Grand-père Shlomo a 72 ans et grand-mère Hannah a 68 ans.",
                [4, 5, 10, 11]),
    "1.17:26": ("בתאריך ה' באייר 14 במאי 1948 קמה מדינת ישראל וחיו בארץ 600,000 יהודים.",
                "À la date du 5 Iyar, le 14 mai 1948, l'État d'Israël a été créé et 600 000 Juifs vivaient dans le pays.",
                [6, 7, 8, 9, 10, 18, 19, 20]),
    "1.17:24": ("היא למדה על העלייה הראשונה לישראל בשנת 1881, על העלייה השנייה בשנת 1904 ועל העלייה השלישית בשנת 1919"
                " אחרי מלחמת העולם הראשונה.",
                "Elle a appris sur la première alya en Israël en 1881, sur la deuxième alya en 1904 et sur la troisième "
                "alya en 1919 après la Première Guerre mondiale.", [8, 9, 10, 11, 17, 18, 19, 20, 26, 27, 28, 29, 30]),
    "1.23:25": ("כן, מתאים לי אני צריך לבטל פגישה בשבע וחצי.",
                "Oui, ça me convient, je dois annuler une réunion à sept heures et demie.", [9, 10]),
    "1.23:29-2": ("בשמונה ורבע אפשר ללכת לקולנוע לראות סרט.", "À huit heures et quart on peut aller au cinéma voir un film.",
                  [2, 3]),
    "1.23:30-2": ("יוסי גם בא, אנחנו צריכים לאסוף אותו מהבית שלו ברבע לשמונה.",
                  "Yossi vient aussi, nous devons passer le prendre chez lui à huit heures moins le quart.", [11, 12]),
    "1.39:1": ("סליחה, אני לא שמתי לב שאתה יושב פה.", "Pardon, je n'ai pas remarqué que tu étais assis ici.", []),
    "0.18:25": ("כן, חם לנו.", "Oui, nous avons chaud.", []),
    "1.09:37": ("אני מאוד אוהב את הדירה החדשה שלי!", "J'aime beaucoup mon nouvel appartement !", []),
    "2.08:19": ("לא מתוקי, מחר אהיה עסוק כל היום אבל אני מבטיח לך שמחרתיים יהיה לי הרבה זמן להיות איתך.",
                "Non mon chéri, demain je serai occupé toute la journée mais je te promets qu'après-demain j'aurai beaucoup"
                " de temps pour être avec toi.", []),
    "1.43:35": ("כן אימא את לא צריכה לדאוג לי אני כבר ילדה גדולה.",
                "Oui maman, tu n'as pas besoin de t'inquiéter pour moi, je suis déjà une grande fille.", []),
    "1.25:25-1": ("אוף שרית, ממש דאגתי!", "Ouf Sarit, je me suis vraiment inquiété !", []),
    "2.50:131": ("חתכתי את האצבע.", "Je me suis coupé le doigt.", [3, 4]),
    "2.31:10": ("מצאתי עבודה חדשה עם פחות לחץ, אולי ככה לא יהיו לי בעיות שינה ואירדם מהר יותר.",
                "J'ai trouvé un nouveau travail avec moins de pression, peut-être que comme ça je n'aurai plus de problèmes"
                " de sommeil et que je m'endormirai plus vite.", [16]),
    "2.05:15": ("בוודאי, זכרתי אתמול ואזכור גם מחר!", "Bien sûr, je m'en suis souvenu hier et je m'en souviendrai aussi demain !",
                [6, 7]),
    "2.11:17": ("את מכירה אותם יותר טוב ממני.", "Tu les connais mieux que moi.", [0, 1]),
})
# Phrases coupées ou en suspens, exclues (naturelle = False dans tri_naturel.json).
EXCLUES_LOT2 = {"1.09:23": "phrase coupée, guillemet non refermé", "2.03:7": "phrase en suspens (deux-points final)",
                "2.32:18": "phrase elliptique", "4.04:31": "phrase en suspens (points de suspension)"}
