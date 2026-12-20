# Glimmer à température zéro

[Comparer les réponses côte à côte](results/comparison.html) · [Prompts](quality.py) · [Réponses visibles](results/quality.jsonl) · [Contrôles](results/scores.jsonl)

## Résultat sur le Spark

Sur ces six exercices, je garderais le profil `code` pour développer. Les trois variantes passent les mêmes contrôles et le profil code termine chaque exercice plus vite. La lisibilité varie selon la tâche. Pour le cache et la file de rendu, j’ai préféré les solutions classiques.

| Profil | Contrôles réussis | Temps des 6 réponses | Tokens générés | Décodage global |
|---|---:|---:|---:|---:|
| Modèle seul | 1 015 / 1 015 | 352,21 s | 4 290 | 12,27 tok/s |
| DFlash classique | 1 015 / 1 015 | 95,86 s | 4 331 | 46,67 tok/s |
| Profil code | 1 015 / 1 015 | 72,88 s | 4 290 | 61,50 tok/s |

Le décodage global divise la somme des tokens par la somme des temps de décodage. Sur la durée complète, le profil code gagne 24,0 % face à DFlash classique et 79,3 % face au modèle seul. Les trois profils ont fourni des réponses complètes, sans troncature. Les deux totaux de 4 290 tokens sont une coïncidence.

| Temps par demande | Modèle seul | DFlash classique | Profil code |
|---|---:|---:|---:|
| File de rendu | 44,28 s | 10,98 s | 7,77 s |
| Créneaux libres | 23,78 s | 4,64 s | 3,51 s |
| Cache LRU | 100,26 s | 31,55 s | 23,63 s |
| Planification GPU | 78,21 s | 21,79 s | 18,40 s |
| JSON | 27,64 s | 5,95 s | 4,50 s |
| Revue | 78,04 s | 20,95 s | 15,07 s |

Deux réponses sur six sont identiques caractère par caractère entre les trois profils, les créneaux libres et le JSON. Chaque profil a reproduit exactement son résultat sur la répétition des créneaux libres. Cette répétition est exclue des durées et des totaux de tests.

## Lecture des réponses

**File de rendu.** Le modèle seul donne un nom à la valeur `serial`. Le profil code accède directement à `self._jobs[key][1]`. Les deux conservent la date d’arrivée lors d’une mise à jour et départagent les priorités égales correctement. La première écriture est un peu plus explicite. DFlash classique fait mieux ici à mon avis. Il choisit d’abord le numéro d’arrivée puis écrit une seule fois dans le dictionnaire, ce qui évite la duplication.

**Créneaux libres.** Le texte du modèle seul est identique à celui du profil code. Même implémentation par tri puis balayage, mêmes réponses sur les fenêtres invalides et les itérateurs à lecture unique.

**Cache LRU.** Avantage au modèle seul pour la maintenance. Il utilise un `OrderedDict` et un tas d’expirations. Le profil code synchronise un dictionnaire et un second dictionnaire ordonné en plus du tas. Il conserve un attribut `_order` inutilisé et place l’import de `heapq` en fin de fichier. Cela fonctionne, au prix d’un état plus difficile à maintenir. DFlash classique suit la même approche que le modèle seul. Les trois bornent la croissance du tas grâce à des reconstructions périodiques.

**Planification.** Les deux versions choisissent correctement les tâches même en présence d’égalités. La fonction `better` du modèle seul explicite les trois critères. Je préfère `bisect_right` du profil code à la recherche binaire écrite à la main du modèle seul. Comme DFlash classique, le profil code écrit cependant les trois critères dans une seule longue condition. Les deux recopient des séquences partielles, avec un coût quadratique possible qui reste compatible avec la limite de 400 tâches.

**Statistiques JSON.** Le modèle seul et le profil code produisent exactement le même objet, sans explication superflue. Le cas contient une tentative ancienne qui arrive tard et des doublons à départager selon leur ordre d’arrivée.

**Revue du cache partagé.** Je préfère l’explication du profil code. Le modèle seul et le profil code décrivent le double lancement, un verrou par clé, une seconde vérification et la libération du verrou après erreur. Le modèle seul ajoute une phrase ambiguë sur l’écrasement d’un échec. Dans le code fourni, une exception de `build` empêche l’affectation pour cet appel. L’autre thread peut tout de même aboutir. Le profil code explique plus directement l’attente et la nouvelle tentative. Aucun des deux ne traite la croissance du dictionnaire des verrous, qui sortait du périmètre demandé. DFlash classique donne aussi une solution valide, avec une formule imprécise sur ce que l’échec est censé libérer dans le code initial. Les trois textes respectent la limite de 120 mots.

## Protocole

- Mesures du 20 décembre 2026. Même modèle principal AtomicChat Uncensored Q4_K_M sur GB10, cache KV f16, Flash Attention, 65 536 tokens de contexte, lot de 1 536, un seul flux texte. Le service habituel reste indépendant.
- `classic` lance le binaire de référence sans modèle auxiliaire. `reference` utilise le même binaire avec DFlash-2 INT4 et 7 propositions linéaires. `code` utilise le moteur dérivé, le même auxiliaire, l’arbre adaptatif, le noyau CUDA modifié et la reprise de blocs jusqu’à 128 positions à partir d’un motif de 12 tokens. Les réglages viennent des essais précédents. Aucune adaptation aux réponses de cette série.
- Une requête par exercice et par profil, dans l’ordre des fichiers de résultats. Le test de créneaux est répété en fin de série. Ordre des profils choisi pour les mesures, `code`, puis `classic`, puis `reference`. Le serveur est relancé et échauffé une fois par profil. Les requêtes sont exécutées sur la boucle locale du Spark. Les contrôles automatiques tournent sur CPU et certains ont eu lieu pendant les générations.
- Même corps JSON pour un exercice donné, vérifié par son empreinte SHA-256 et le nombre de tokens en entrée. Température 0, graine 12345, effort de raisonnement faible, cache de prompt désactivé, arrêt naturel autorisé, limite de 2 048 tokens. Les tokens de raisonnement entrent dans les durées et débits. Seul le texte visible est comparé et archivé. Les durées incluent le traitement du prompt et excluent démarrage et échauffement.
- Les colonnes de contrôles comptent des scénarios, avec une série d’opérations ou une vérification par scénario. Un échec interrompt le contrôle de la réponse concernée. La répétition et la revue en français sont exclues du total. Six prompts restent un échantillon restreint, sans preuve d’équivalence générale. Les profils diffèrent par plusieurs changements simultanés. À température nulle, un écart numérique sur deux tokens très proches peut modifier la suite de la réponse.

## Comment la qualité est contrôlée

Les quatre programmes sont pris tels quels, sans retirer des balises ni réparer les erreurs. Après lecture des sorties, le vérificateur les lance dans des conteneurs jetables Python 3.12, sans réseau, sans GPU, sans montage de fichiers de l’hôte, avec utilisateur non privilégié, système de fichiers en lecture seule et limites de temps et de mémoire. Les cas de test sont dans [cases.py](cases.py).

| Exercice | Contrôles |
|---|---|
| File de rendu | Vérification du texte hors des deux méthodes, des docstrings et de 100 séquences de 100 opérations, puis vidage de la file. |
| Créneaux | 500 scénarios avec oracle indépendant sur des minutes entières et un intervalle de 10¹² unités. Entrées invalides, itérateurs, chevauchements et non-mutation. |
| Cache LRU à expiration | 90 séquences de 150 opérations et un million de mises à jour d’une clé avec une autre clé non expirée. Seuil de diagnostic de 1 Mio d’allocations Python encore vivantes, mesurées par tracemalloc pendant la boucle. Ce test détecte une accumulation de données, sans démontrer une complexité asymptotique. |
| Planification GPU | 320 petits problèmes comparés à une recherche exhaustive, puis 400 tâches compatibles. Tous les critères de départage comptent, y compris l’ordre lexicographique des indices d’origine. |
| JSON | Objet décodé comparé à une référence calculée indépendamment. Six succès, échecs c et h, médiane 24,5 et p95 de 100. |
| Revue | Lecture qualitative de l’enchaînement des appels, de l’exclusion par clé, du parallélisme entre clés et d’une nouvelle tentative après exception. Limite de 120 mots décomptés par séparation sur les espaces. |

## Reproduire

Exécuter depuis le dépôt sur le Spark, moteur déjà compilé et GPU disponible. Choisir un nouveau nom de série pour éviter d’écraser des mesures. Attendre la fin de la première commande et relire les réponses avant l’évaluation.

```bash
systemd-run --user --collect --working-directory="$PWD" --unit=glimmer-quality python3 -u quality.py essai code classic reference
```

Pour l’évaluation, choisir une image locale de confiance avec python3 et sans volumes déclarés. Le script refuse de télécharger une image.

```bash
systemd-run --user --collect --working-directory="$PWD" --unit=glimmer-grade --property="StandardOutput=file:$PWD/.lab/essai-scores.jsonl" python3 grade.py .lab/essai.jsonl --image "$IMAGE"
```

Pour régénérer le comparateur de cette série archivée, lancer `python3 compare_quality.py` sur le Mac ou le Spark. Le rapport vérifie les empreintes des requêtes et l’appariement des contrôles avant de produire la comparaison.
