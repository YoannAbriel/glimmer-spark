# Une heure d’essais sur le GB10

Le 20 décembre 2026, de 12 h 25 à 13 h 25 UTC. Un seul moteur expérimental à la fois, avec un emplacement texte et un contexte de 65 536 tokens. Les autres modèles passent après cette fenêtre. Toutes les entrées sont synthétiques ou issues du dépôt. Les poids et le service habituel du Spark sont restés inchangés.

## Choisir le mode

- `./spark.sh code` reste le témoin éprouvé pour les retouches.
- `./spark.sh code6` change le nombre de warps CUDA par bloc de quatre à six pour le noyau de multiplication quantifiée des petits lots. Même modèle principal Q4_K_M et même auxiliaire DFlash-2 INT4. Le résultat numérique peut varier et donc changer la suite du texte même à température nulle.
- `./spark.sh direct` est expérimental. Le modèle commence dans le canal de réponse à l’utilisateur. Cela raccourcit le travail généré et change la façon de résoudre le problème. Ce mode utilise un analyseur de texte brut et doit être réservé au texte simple, sans outils ni agents. Relire les résultats et vérifier les calculs.
- `edit.py --reuse` place la question ou l’instruction après le fichier et autorise le cache de préfixe. Voir le [guide](README.md) pour le lancement.

## Lecture d’un même fichier

Quatre questions différentes avec réponse JSON vérifiable sur `bench.py`, puis le même protocole en inversant l’ordre des deux modes. Après préchauffage, on chronomètre également la première question. Chaque mode utilise son propre serveur. Le client envoie toujours le fichier complet. Seul le calcul sur le préfixe commun peut être réutilisé.

| Séquence | Sans réutilisation | Avec réutilisation | Réponses conformes |
|---|---:|---:|---:|
| Lecture, cache testé en second | 23,84 s | 11,80 s | 8/8 |
| Lecture, cache testé en premier | 23,69 s | 11,80 s | 8/8 |
| Quatre retouches indépendantes de validate.py | 13,05 s | 11,52 s | 8/8 |

Après la première lecture, le serveur réévalue 33, 21 puis 26 tokens pour des entrées de plus de 4 500 tokens. Le coût de lecture explique le gain, qui ne traduit pas un doublement du débit de génération. La source reste identique entre les demandes. [Mesures de réutilisation](results/hour-prefix.jsonl).

## Sélection des paramètres

[58 essais courts](results/hour-screen.jsonl) avec témoins et répétitions. Python, TypeScript et Rust sur 320 tokens chacun, ou Python et TypeScript sur 192 tokens pour les essais système. Le débit global divise la somme des tokens générés par la somme des temps de décodage. La durée est la somme des temps HTTP de bout en bout, sans le chargement initial. Les sorties à quota fixe servent au réglage, elles ne sont pas évaluées comme programmes complets.

- La projection réduite du vocabulaire auxiliaire à 131 072 entrées gagne environ 1,5 %. À 8 192, le taux d’acceptation s’effondre et le débit tombe à 27,4 tok/s.
- La pondération des branches gagne jusqu’à 6 % sur ces extraits. Une profondeur de sept tokens est trop courte et les changements de taille du graphe CUDA apportent peu.
- Les essais hy01 et hy05 se terminent par une erreur HTTP 500 sur le second extrait. Les fichiers contiennent uniquement la première mesure. Les deux sorties visibles de hy03 sont vides au quota. Ces réglages sont exclus.
- Avec cinq warps, le débit passe de 48,8 à 54,4 tok/s. Six warps donnent 53,7 tok/s avec un cycle plus court, puis sept et huit warps plafonnent vers 52,6 tok/s. Les essais à cinq et six warps ont donc été vérifiés sur des réponses complètes.
- La limite de raisonnement native à 0 ou 128 tokens n’a changé aucune sortie sur cette configuration. Le premier essai de préremplissage direct avec l’analyseur d’origine a reçu une erreur HTTP 500. Les essais directs terminés utilisent explicitement l’analyseur de texte brut.

## Réponses complètes à température zéro

![code6 atteint 72,38 tok/s et termine en 70,96 secondes. Le profil direct échoue sur la médiane. Trois profils sélectionnés dans la série ci-dessous.](docs/mesures.svg)

Les mêmes six [requêtes](quality.py) sont envoyées à chaque essai avec les mêmes paramètres HTTP, y compris la graine. Les profils directs modifient le gabarit local avant génération. La répétition de la tâche des créneaux est exclue des totaux. Les 1 015 vérifications se répartissent entre 101 sur la file, 501 sur les créneaux, 91 sur le cache, 321 sur la planification et une sur le JSON. Elles ne représentent donc pas 1 015 problèmes indépendants. La revue en français est lue séparément. Les [réponses visibles](results/hour-quality.jsonl) et les [contrôles isolés](results/hour-scores.jsonl) portent le même identifiant, avec le suffixe `scores` côté contrôles.

| Profil ou essai | Contrôles | Six réponses | Quatre tâches Python | Débit global | Tokens |
|---|---:|---:|---:|---:|---:|
| code · ha0 | 1 015 | 73,00 s | 53,35 s | 61,41 | 4 290 |
| cache Q8 · hb6 | 1 015 | 78,44 s | 55,41 s | 61,78 | 4 639 |
| cinq warps · hw5 | 1 015 | 73,49 s | 51,55 s | 63,62 | 4 475 |
| code6 · hw6 | 1 015 | 70,96 s | 52,59 s | 72,38 | 4 901 |
| code6 répété · hw6re | 1 015 | 70,89 s | 52,50 s | 72,43 | 4 901 |
| six warps et blocs étroits · hw7 | 1 015 | 71,22 s | 53,11 s | 64,15 | 4 366 |
| Q6_K par paires · hwp | 925 | 65,07 s | 46,39 s | 65,97 | 4 084 |
| direct · hf0 | 1 014 | 19,47 s | 11,76 s | 85,68 | 1 439 |
| direct avec six warps · hf1 | 1 014 | 18,79 s | 11,44 s | 88,77 | 1 430 |
| direct avec cinq warps · hf2 | 1 014 | 18,73 s | 11,48 s | 88,09 | 1 413 |

Le profil code6 gagne 17,9 % en décodage et 2,8 % sur la durée totale face à code. Il produit 611 tokens de plus. Les deux passages ont donné les mêmes sept textes visibles. En revanche, sur [deux réponses de 1 024 tokens](results/hour-work.jsonl) en Rust et en français, dont la seconde à température 0,8, le temps cumulé augmente de 35,28 à 37,14 s. Sur le lot mixte de dix requêtes, il baisse de 53,59 à 49,92 s. Ces résultats ne permettent pas de conclure sur tous les dépôts, les très longs contextes ou les charges multi-utilisateurs.

Les variantes hb2 et hwp utilisent un paramètre invalide pour `dict.popitem`. Les six variantes directes hf0 à hf5 réussissent les quatre exercices Python et calculent toutes la mauvaise médiane, 26 au lieu de 24,5. La revue de hf4 dépasse aussi la limite de 120 mots. Une répétition complète de hf0 donne les mêmes sept sorties, en 19,49 s pour les six tâches. Une autre tâche JSON sous contrainte de format échoue avec hf0, après deux fonctions correctes sur 84 et 801 cas. Le fichier de mesures de cette série hfqa s’arrête donc après les deux fonctions. Éviter le mode direct pour les calculs, les sorties structurées et les appels d’outils.

Pour les deux retouches littérales de fichiers Python et C++, les temps cumulés sont de 7,30 s avec code, 7,53 s avec code6 et 4,57 s avec direct. Les contenus sont conformes après retrait des balises et des blancs extérieurs. Ces débits de copie, jusqu’à 466 tok/s, dépendent du code déjà présent dans la requête.

Le trajet complet Mac vers Spark a aussi été vérifié avec `./spark.sh code6`. Les deux premières questions du test de lecture ont reçu les bonnes réponses en 6,08 puis 1,47 s, avec 4 550 tokens réutilisés sur la seconde. Le diff de remplacement produit pour `validate.py` correspondait exactement à celui attendu et passait `git apply --check`.

## Reproduire les essais sur le Spark

Le test de lecture prend comme donnée [la copie initiale de bench.py](fixtures/bench-initial.py), antérieure à l’ajustement du contrôle de contexte pour Qwen. Elle sert uniquement de texte à analyser et se trouve dans le dépôt pour reproduire le test sans historique Git. Utiliser un identifiant de sortie inédit à chaque lancement. Exécuter depuis le dépôt après la compilation de base. Les fichiers bruts restent dans `.lab`. Pour évaluer le code généré, relire les sorties et suivre la procédure isolée de [QUALITE.md](QUALITE.md).

```bash
python3 build_pilot.py
python3 build_tiles.py --warps 6
python3 quality.py reference_locale code
python3 pilot.py six_local quality --cuda warp6
python3 pilot.py direct_local quality --direct --text-only
python3 prefix.py lecture_locale --fixture fixtures/bench-initial.py
python3 prefix.py retouches_locales --edits --reverse
```

## Compatibilité sur les autres poids présents

[Mesures de compatibilité](results/hour-compat.jsonl). Après l’heure d’optimisation, chaque modèle a reçu trois requêtes texte à température zéro. On demande les carrés de 1 à 10 en JSON sans schéma, une fonction d’année bissextile vérifiée sur 801 années et une réécriture de fichier Python avec trois substitutions. Le tableau donne la durée HTTP du fichier après préchauffage. Une seule passe par couple de poids et de mode. Le nombre de tâches réussies concerne les trois demandes initiales.

| Poids locaux | Mode | Tâches réussies | Fichier sans accélération | Fichier avec le mode |
|---|---|---:|---:|---:|
| Muse Glimmer Uncensored Q4_K_M | code6 | 3/3 | non mesuré ici | 3,67 s |
| Muse Glimmer Uncensored Q6_K | code6 | 3/3 | 97,74 s | 6,50 s |
| Gemma 4 12B Q4_K_M | simple | 2/3 | 36,99 s | 3,48 s |
| Gemma 4 26B A4B UD-Q4_K_M | simple | 3/3 | 18,56 s | 2,35 s |
| Qwen3 0,6B F16 | simple | 1/3 | 5,38 s, incorrect | 0,38 s, incorrect |

DFlash-2 a été vérifié uniquement sur les deux quantifications de Glimmer. En Q6, le profil code termine la retouche en 6,53 s et direct en 3,48 s. Direct manque le JSON sur les deux quantifications. Imposer le format sur Q6 ne suffit pas à le corriger.

Pour les autres familles, `simple` utilise le mode natif `ngram-simple` du moteur sans modèle auxiliaire. `linear` propose des passages à partir du plus long suffixe dans le contexte. On vérifie dans le journal que la variante locale a bien été exécutée. Sur les deux Gemma, la variante locale prend 3,51 et 2,39 s pour la retouche. Le mode natif convient donc déjà. Les deux méthodes utilisent un seuil de dix tokens et proposent jusqu’à 96 tokens. Elles n’apportent pas de gain systématique sur des réponses nouvelles. Les empreintes de sortie sont identiques à celles du modèle seul sur les trois tâches pour les deux Gemma et Qwen.

Sur Gemma 12B, imposer un schéma de dix entiers corrige le JSON lors d’un essai séparé. Qwen échoue toujours sur cette tâche et sur le fichier. Son contexte initial a été plafonné par le moteur. Le banc a rejeté ce lancement et validé la nouvelle mesure à 40 960 tokens. La conversion F16 temporaire, créée hors réseau avec le convertisseur du moteur à partir des poids locaux, a été supprimée après les tests.

Ces contrôles concernent uniquement le texte. Les projecteurs d’image, modèles audio et autres composants multimédias n’ont pas été chargés. Aucun test à 32 requêtes simultanées dans cette série.

```bash
python3 compat.py glimmer_q6 "$GLIMMER_MODELS/current.gguf" code6 code direct plain
python3 compat.py test_local "$AUTRE_GGUF" plain linear simple
python3 compat.py test_format "$AUTRE_GGUF" linear --schema --tasks check
```

Définir `GLIMMER_MODELS` sur le répertoire des alias de Glimmer, et `AUTRE_GGUF` sur le chemin d’un modèle de texte local. Pour un modèle de contexte inférieur, ajouter par exemple `--ctx 40960` selon les capacités du modèle. Les essais utilisent des serveurs locaux temporaires et ne changent pas le service partagé.
