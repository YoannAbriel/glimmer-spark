# Débit sur le GB10

Mesures du 20 décembre 2026, un seul flux de texte sur la machine de l’utilisateur. Aucun autre modèle n’a servi les requêtes de test. Les appels passent par la boucle locale sur le Spark, hors réseau du Mac. Modèle principal AtomicChat Uncensored Q4_K_M, assistant Meta INT4, cache KV f16, fenêtre de 65 536 tokens, lot de 1 536, Flash Attention, effort de raisonnement low.

## Profil code et vérification de blocs

Comparaison directe du 20 décembre sur le même moteur recompilé, avec les mêmes poids et le même cache. Le profil `spark` conserve la configuration précédente du lanceur. Le profil `code` active les blocs de reprise du contexte et la variante CUDA. Les résultats comprennent un passage par profil et par tâche. Les durées totales incluent le traitement de l’entrée, hors démarrage et échauffement. Les tokens de raisonnement sont comptés dans les débits.

### Modifications d’un fichier fourni

| Fichier | Spark, tok/s | Code, tok/s | Spark, durée | Code, durée |
|---|---:|---:|---:|---:|
| validate.py | 198,9 | 319,5 | 5,31 s | 3,71 s |
| budget.hpp | 150,9 | 202,1 | 4,65 s | 3,70 s |
| report.py | 171,8 | 189,5 | 4,17 s | 4,06 s |
| Total | | | 14,13 s | 11,47 s |

Trois réécritures complètes avec deux ou trois remplacements littéraux imposés par fichier. Après retrait des balises et des blancs extérieurs, les six sorties correspondent exactement au résultat demandé. Chaque paire a aussi la même empreinte du contenu visible. Le gain cumulé de temps est de 18,8 %. Les nombres de tokens internes peuvent varier. Sur report.py, le profil code produit 595 tokens au lieu de 560, ce qui réduit le gain de temps. Ce troisième fichier n’a pas servi à choisir la largeur.

Le débit élevé vient des passages inchangés que le modèle principal peut valider en bloc. Le profil précédent exploitait déjà les passages répétés dans l’arbre. Le nouveau peut se passer de l’auxiliaire lors de ces étapes. Ces tests ne mesurent ni la conception d’un correctif, ni le temps de compilation. Pour des substitutions littérales connues, un remplacement déterministe suffit en pratique.

### Essai depuis le Mac

Avec `edit.py`, même instruction en anglais pour ajouter le signe moins unaire à l’interpréteur de validate.py sans toucher à la négation logique. Une requête par profil, serveur chargé, code en premier. Le temps va de l’envoi au diff prêt, réseau compris. Le profil code donne 4,14 s à 318,4 tokens/s contre 5,99 s à 194,9 tokens/s pour spark. Le diff de deux lignes était identique. Il a passé `git apply --check`. Après relecture, il a été appliqué à une copie isolée et testé sur cinq expressions. Le fichier de travail est resté inchangé.

```bash
python3 edit.py validate.py "In expression(), implement support for unary minus (ast.USub) on the operand by applying Python's unary minus to the result of visit, next to ast.Not. Keep the existing logical negation behavior. No other edits." > proposition.diff
git apply --check proposition.diff
```

### Génération nouvelle

| Tâche | Tokens | Spark, tok/s | Code, tok/s |
|---|---:|---:|---:|
| Rust, tampon circulaire | 384 | 46,1 | 50,8 |
| Python, file concurrente | 384 | 30,4 | 30,9 |
| Python, tri de fichiers | 384 | 42,1 | 43,2 |
| TypeScript, métadonnées | 384 | 56,7 | 59,2 |
| Rust, tampon circulaire | 1 024 | 59,3 | 72,4 |
| Python, file concurrente | 1 024 | 39,3 | 45,5 |

Sur les deux réponses longues, le profil code a été testé en premier. Le temps cumulé passe de 44,11 à 37,44 s, soit 15,1 % de moins. Aucun passage copié dans ces deux réponses. Un test CPU du petit modèle de contrôle a chevauché une partie du premier appel Rust.

Sur les quatre réponses de 384 tokens, la moyenne géométrique des rapports de débit augmente de 4,7 %. Le temps cumulé passe de 38,54 à 37,04 s. Une seule étape a utilisé la reprise du contexte, sur TypeScript. Les contenus générés diffèrent, même à température nulle pour certains tests. L’ordre de calcul sur le GPU peut changer les arrondis et donc la suite produite. Ces mesures combinent les effets du noyau et des textes différents. Elles n’établissent pas un gain de qualité. Les sorties chronométrées s’arrêtent au quota et ne sont pas compilées.

Les deux profils passent aussi le test JSON, 84 cas pour clamp et 801 années pour leap. Sur le petit modèle de test du moteur, la vérification de chaînes de 128 positions retrouve le même argmax que le calcul individuel sur 1 862 positions. Le test statistique de l’arbre à 16 positions passe sur 10 000 essais. Ces contrôles ne garantissent pas l’identité des réponses sur Glimmer.

[Détail des 20 appels](results/work.jsonl) · [Réponses longues](results/longer.jsonl) · [Réglage des largeurs](results/widths.jsonl) · [Variantes CUDA](results/cuda.jsonl)

Les fichiers de réglage regroupent des essais exploratoires de plusieurs configurations. Le seuil de six tokens a donné 345,6 tokens/s sur validate.py et 184,7 sur budget.hpp. Douze tokens ont donné 319,5 et 202,6 sur ce même essai. Le profil retient douze tokens et 128 positions pour limiter les reprises accidentelles. Les mesures ci-dessous correspondent à la première version, avec des passes distinctes.

## Quatre tâches de code

Chaque réponse est arrêtée à 384 tokens, raisonnement inclus. Les nombres sont les vitesses de décodage du serveur hors traitement de l’entrée, en tokens par seconde. La durée de la dernière ligne additionne les quatre appels complets, traitement de l’entrée inclus, hors chargement et échauffement.

| Tâche | Référence | Arbre Turbo | Arbre adaptatif |
|---|---:|---:|---:|
| Rust, tampon circulaire | 37,4 | 45,5 | 46,1 |
| Python, file concurrente | 27,1 | 33,4 | 34,3 |
| Python, tri de fichiers | 35,5 | 46,0 | 42,0 |
| TypeScript, métadonnées | 40,5 | 49,4 | 57,7 |
| Durée cumulée | 46,43 s | 37,77 s | 37,01 s |

La moyenne géométrique des rapports de débit donne +24,1 % pour l’arbre Turbo et +27,4 % pour l’arbre adaptatif face à la référence. La durée totale diminue de 20,3 % avec l’arbre adaptatif. Le gain de celui-ci sur Turbo seul est modeste et ne se retrouve pas sur toutes les tâches.

Le témoin utilise la compilation locale llama.cpp `af0cdb0a1e502a5610e4d44cb2047d27208f8c60` avec DFlash-2 linéaire limité à sept propositions. Les deux autres variantes utilisent la même compilation modifiée, avec LOOPOPT activé, SMALLOPS et DRAFTOPT désactivés. Le profil Turbo teste la règle d’arbre amont adaptée à ce matériel. Le profil Spark utilise les coefficients 0,01, 0,10 et 0,10. Le premier réglage 0,18, 0,10 et 0,09 avait perdu 2,2 % sur trois tâches de 224 tokens avec les trois groupes désactivés. Le témoin et le moteur Turbo proviennent de révisions différentes. Seul le comparatif entre les deux arbres isole le choix de croissance.

## Deux tâches longues

Même principe de mesure, cette fois à 1 024 tokens par réponse et dans l’ordre inverse pour les profils. Les graines changent par rapport au premier passage.

| Tâche | Référence | Arbre Turbo | Arbre adaptatif |
|---|---:|---:|---:|
| Rust, tampon circulaire | 49,9 | 59,6 | 59,4 |
| Python, file concurrente | 33,9 | 41,6 | 46,5 |
| Durée cumulée | 51,49 s | 42,60 s | 40,07 s |

Sur ces deux tâches, le rapport géométrique des débits est de 1,278 pour l’adaptatif face au témoin. La durée cumulée diminue de 22,2 %. L’écart de 0,2 token/s sur Rust entre les deux arbres est trop faible pour les départager. L’avantage sur Python mérite d’être mesuré à nouveau sur d’autres exemples.

## Vérifications et limites

- Les tests statistiques du moteur ont réussi sur un modèle synthétique avec 100 000 tirages à 8 positions. Avec le premier réglage adaptatif, 30 000 tirages à 16 positions ont réussi. Ce contrôle ne suffit pas à garantir l’équivalence pour le modèle complet.
- Sur les deux profils finaux, un test Python de bornage a réussi 84 cas et un test d’années bissextiles 801 cas. Les sorties correspondent à deux fonctions, chacune testée sur plusieurs valeurs. Le contrôle de tableau JSON a réussi. Le tunnel depuis le Mac a aussi servi une fonction de bornage correcte, puis le lanceur a été arrêté. Les deux profils ont donné les mêmes empreintes sur ces trois tests à arrêt naturel.
- Les sorties des tâches chronométrées sont tronquées. Les textes peuvent diverger même à température nulle selon les noyaux et l’ordre des opérations. Chaque case représente un passage après échauffement. Aucune mesure de qualité générale ni de temps de compilation d’un projet complet.
- Le réglage CUDA amont intégral a produit des erreurs HTTP 500 avec le modèle Uncensored, notamment lors d’un essai isolant SMALLOPS. DRAFTOPT seul a aussi fait chuter la vitesse. Ces modes sont exclus du lanceur.
- La conversion de poids compacte a touché 36 tenseurs de l’auxiliaire et zéro du modèle Uncensored, contre 417 du modèle principal officiel. Le fichier du témoin officiel a été retiré après vérification de son empreinte. Le compactage ne fait pas partie du profil retenu.

## Mesures brutes

```bash
python3 report.py results/paired.jsonl results/sustained.jsonl
```

Les fichiers JSONL contiennent des mesures, des compteurs et des empreintes de réponses à des requêtes synthétiques. Les consignes et graines figurent dans `bench.py`. Les moyennes de durée par cycle calculées dans `report.py` sont approximatives, le compteur incluant les derniers cycles partiels.

```bash
python3 bench.py --tag paired --suite confirm --kernels loop --cost 0.01,0.1,0.10 reference turbo spark
python3 bench.py --tag endqa --suite qa --kernels loop --cost 0.01,0.1,0.10 spark turbo
python3 bench.py --tag sustained --suite long --kernels loop --cost 0.01,0.1,0.10 spark turbo reference
```

Ces trois commandes sont les arguments des tâches de mesure sur le Spark. Utiliser de nouveaux noms de fichiers pour une répétition et des unités détachées comme dans le README.
