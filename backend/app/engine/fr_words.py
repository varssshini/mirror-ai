"""French words with accents that OCR often reads without them (lease, legal and common words).
fr_repair.py uses this list, plus the accented words of the document itself, to put accents back."""

ACCENTED = set("""
à où là déjà après très près dès être même fenêtre tête forêt intérêt intérêts arrêt arrêté arrêtés prêt prêts
autorité autorités nécessaire nécessaires nécessairement présente présentes présent présents présenté présentée
désigné désignée désignés désignées désigne désignent désignation société sociétés propriété propriétés propriétaire
propriétaires numéro numéros période périodes durée durées étage étages dernière dernier première premières entière
entièrement intégralité intégral intégrale été état états établi établie établis établissement également égal égale
égaux échéance échéances écrit écrite écrits élevé élevée élément éléments énergie entrée entrées équipement
équipements espèce espèces évaluation événement événements éventuel éventuelle éventuellement exécuté exécutée
exécution exécutif exécutive exigé exigée exigées réparation réparations réparer résiliation résilié résiliée
résidence résidentiel réservé réservée réserve réserves responsabilité responsabilités résultant résultat
rétroactif rétroactivement révision réduction référence références régie régi régis règlement règlements règle
règles régulier réglementation réception reçu reçue reçus reconnaît reconnaît détérioration détériorations
dépôt dépôts dépense dépenses déclaration déclare déclarent défaut défauts définition définitions défini définie
définis définies délai délais délivré délivrée demandé demandée dénommé dénommée dénommés départ dépassé
déterminé déterminée déterminés déterminées dû due dûment
accès accessoire achevé achevée acquitté acquittée additionnel additionnelle additionnels agréé agréée
aménagement aménagements aménagé aménagée amélioration améliorations année années annuité antérieur antérieure
apparaît approuvé approuvée assuré assurée assurées assurés à-dire bénéfice bénéficiaire bénéficiaires bâtiment
bâtiments câble caractère carré carrés cédé cédée cession charges ci-après ci-dessus ci-dessous ci-joint commencé
commencée complété complétée conformément considéré considérée contrôle créance créé créée cumulé cumulée
crédit dernières désormais deuxième troisième quatrième cinquième sixième septième huitième neuvième dixième
onzième douzième financière financier fiscalité frais généralité général générale généraux génie gérance gestion
hypothèque hypothèques immédiat immédiate immédiatement indemnité indemnités intérieur intérieure intégrée
juridique légal légale légaux légalement libéré libérée limité limitée locaux loué louée loués majoré majorée matériel
matériaux médiation mètre mètres modifié modifiée modifiés modifiées montré nommé nommée nommés nécessité négocié
négociée notifié notifiée obligé obligée opéré opérée opération opérations ordonné paragraphe payé payée payés
pénalité pénalités périmètre plafond portée pourcentage précédent précédente précédents précisé précisée préalable
préalablement préavis préjudice préposé préposés prévu prévue prévus prévues privilège procédure procédé procédures
proportionnelle proportionnellement prorogé prorogée prolongé prolongée prolongés prolongées qualité qualités
quantité quantités réalisé réalisée réel réelle réels réelles réputé réputée réputés rez-de-chaussée scellé
sécurité séance sérieux spécifique spécifié spécifiée stipulé stipulée succès supérieur supérieure supplémentaire
supplémentaires sûreté sûretés système systèmes taxé taxée télécopieur téléphone terminé terminée territoire tiers
titre totalité transféré transférée utilisé utilisée utilisés utilisées valeur véhicule véhicules vérifié vérifiée
zone zones ébauche épargne équivalent équivalente étendue étudié président présidente vice-président lié liée liés
liées égard égards édifice édifices réalisation lier élu élue élus mentionné mentionnée mentionnés mentionnées cité citée annexé annexée annexés annexées
""".split())
