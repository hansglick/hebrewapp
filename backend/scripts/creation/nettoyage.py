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
