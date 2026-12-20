# Glimmer Spark · Profils expérimentaux

[Une heure d’essais et compatibilité des modèles locaux](HEURE.md) · [Tests fonctionnels](QUALITE.md)

Expérience locale sur le GB10 pour accélérer une seule génération de code. Les modèles restent dans `/srv/models`. Aucune installation dans le service de chat. Le dépôt ne contient ni les poids ni le moteur tiers.

[Comparaison à température zéro](QUALITE.md) · [Lire les réponses côte à côte](results/comparison.html) · [Résultats sur le Spark](RESULTATS.md) · [Mesures brutes](results/)

Le modèle auxiliaire DFlash-2 calcule des suites possibles. Glimmer Turbo propose de vérifier plusieurs branches lors du même passage du modèle principal. Un seul chemin est retenu. Le reste du travail est perdu si les prédictions sont fausses.

![Exemple simplifié de vérification simultanée de plusieurs suites possibles après return.](docs/speculation.svg)

Notre changement dans `budget.hpp` choisit la largeur au cours de la génération. Il estime le gain marginal de huit candidats à partir de la probabilité d’atteindre le candidat suivant et du déclin observé sur quatre positions. Il compare ce gain à la masse de probabilité déjà couverte, pondérée par le surcoût relatif du prochain palier. Les trois surcoûts sont des hypothèses réglables, pas des constantes du GB10. La décision précède le tirage du candidat suivant. Elle ne modifie ni la distribution cible ni la règle de vérification du moteur. Des différences numériques et des tirages différents restent possibles.

Sans `SPARK_TREE_COST`, les seuils de Glimmer Turbo restent actifs. Avec `SPARK_TRACE=1`, les largeurs réellement construites et les conversions de tenseurs sont comptées. Les entrées du journal ne contiennent ni texte généré ni identifiants de tokens dans cette instrumentation.

## Utiliser les profils mono-requête depuis un Mac

```bash
cd ~/work/glimmer-spark
./spark.sh code
```

Dans un autre terminal ou un éditeur compatible OpenAI, utiliser `http://127.0.0.1:18042/v1` et le nom `glimmer`. Le serveur de laboratoire est réservé au texte et à une seule requête. Son contexte est de 65 536 tokens, entrée et sortie comprises. Le service habituel avec vision et 32 emplacements reste séparé sur 8040. Le tunnel écoute sur la boucle locale. Aucune clé n’est configurée. Fermer le lanceur avec Ctrl+C pour arrêter son unité temporaire. La durée maximale est de quatre heures.

Le fichier local `.lab/target`, ignoré par Git, contient la destination SSH du Spark. Depuis une autre copie, définir `SPARK_SSH` avec l’alias SSH approprié. Le script suppose le moteur déjà compilé dans `~/glimmer-runtime/spark-lab` sur le Spark. Il n’ouvre pas de session interactive en cas d’échec SSH.

```bash
curl -fsS http://127.0.0.1:18042/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"glimmer","messages":[{"role":"user","content":"Écris une fonction Python de recherche binaire et ses tests."}],"temperature":0,"reasoning_effort":"low","max_tokens":1024}'
```

Le mode `code` est le nouveau profil pour les retouches. Sans argument, le lanceur conserve le profil `spark` précédent. Comparer les modes en relançant avec `./spark.sh reference`, `./spark.sh turbo` ou `./spark.sh spark`. Les profils utilisent le même modèle principal Uncensored. Pour répartir automatiquement les requêtes entre plusieurs emplacements, utiliser [le mode auto](README.md).

Le profil facultatif `./spark.sh code6` utilise six warps par bloc pour les petites multiplications quantifiées. Il requiert deux compilations supplémentaires sur le Spark après `build.sh`.

```bash
python3 build_pilot.py
python3 build_tiles.py --warps 6
```

Pour du code simple que tu peux tester, `./spark.sh direct` démarre le mode expérimental de réponse immédiate. Il requiert `build_pilot.py`. Utiliser du texte simple sans appel d’outil. Les tests ont révélé des erreurs de calcul et de format JSON. Garder `code6` pour les usages plus variés.

## Corriger un fichier en local

Démarrer `./spark.sh code` depuis le dépôt sur le Mac. Dans un autre terminal, se placer à la racine du projet à modifier. La commande suivante produit un diff à relire. Elle n’écrit pas dans le fichier et ne lance pas le code généré.

```bash
python3 ~/work/glimmer-spark/edit.py chemin/fichier.py "Traite aussi le cas où la liste est vide" > proposition.diff
git apply --check proposition.diff
```

Le fichier choisi est envoyé au serveur de laboratoire par le tunnel. L’outil attend un fichier texte UTF-8 avec fins de ligne LF et saut de ligne final, situé sous le dossier courant. Le modèle doit renvoyer une version complète dans un bloc de code. L’outil refuse une réponse tronquée, une syntaxe Python invalide ou un fichier modifié pendant la requête. Vérifier le diff et les tests du projet. La validation de syntaxe et `git apply --check` ne valident pas le comportement.

Pour poser plusieurs questions sur le même fichier Python, garder le serveur ouvert et utiliser `--reuse`. La partie commune du prompt passe avant la question. Le client envoie toujours le fichier entier au Spark et affiche le nombre de tokens réutilisés. Réserver ce mode à une session privée. Les changements du fichier, les requêtes intercalées et la mise en veille peuvent réduire le gain. L’option fonctionne également sur les retouches.

```bash
python3 edit.py --reuse --ask-json bench.py "Quels sont le port et la taille de contexte, dans cet ordre ?"
python3 edit.py --reuse --ask-json bench.py "Quelles sont les tâches de la suite confirm dans l’ordre ?"
python3 edit.py --reuse validate.py "Remplace uniquement depth > 20 par depth > 32" > proposition.diff
```

### Comment fonctionne le profil code

- Le moteur cherche une séquence d’au moins douze tokens identiques déjà présente dans l’entrée. Il propose alors jusqu’à 127 tokens de la suite du texte en une fois. Ces propositions fixes ne demandent aucun tirage au modèle auxiliaire.
- Glimmer calcule toutes les positions et choisit les tokens dans l’ordre. Dès la première divergence, il rejette la fin du bloc. Après un long passage accepté, le moteur tente une fois de reprendre au même décalage dans le fichier, ce qui aide quand un mot est remplacé par un autre. Sans correspondance exploitable, l’arbre adaptatif reprend.
- `copy.hpp` limite les propositions à la place disponible dans le contexte, dans la réponse et dans le lot réservé. Les positions au-delà de 64 utilisent le calcul de masque général du moteur. Le curseur est réinitialisé pour chaque requête.
- `build_tiles.py` recompile un seul fichier CUDA à partir des commandes Ninja du moteur isolé. Une seconde bibliothèque locale traite par blocs de 16 lignes certaines projections descendantes Q4_K de dimension interne 19 968 au lieu de 32. Ce changement peut affecter les arrondis, donc le texte généré. Les poids restent intacts. Le profil `spark` garde les noyaux précédents.
- La vitesse sur un fichier presque inchangé dépend du taux de réutilisation. Les fichiers très différents, les petites réponses et les tâches de conception ne bénéficient pas du même raccourci. Mesurer aussi le temps de lecture du prompt.

## Reproduire les essais sur le Spark

Le dossier de travail sur la machine est `~/glimmer-runtime/spark-lab`. Adapter ce chemin à l’emplacement du clone. Lancer les commandes sur le Spark via des tâches utilisateur détachées. Une seule tâche de mesure à la fois.

Cette expérience utilise les outils suivants sur le Spark avec un GB10 sous Linux ARM64, CUDA 13 avec nvcc, GCC, Ninja, CMake, Git, Python 3.11 ou plus récent, curl et les utilitaires système Ubuntu. La compilation cible la capacité de calcul détectée, sm_121 sur GB10. Elle crée aussi la variante CUDA dans `.lab/tiles`. Les deux sources sont verrouillées dans `build.sh`. La modification locale s’applique dans `.lab/engine` seulement.

```bash
cd ~/glimmer-runtime/spark-lab
systemd-run --user --collect --unit=spark-build --working-directory="$PWD" bash install.sh
journalctl --user -u spark-build -f
```

Après compilation, choisir une opération à la fois. Les tests logiques seuls tournent aussi sur le Mac avec `bash test.sh` en l’absence de dossier de compilation Linux.

```bash
systemd-run --user --collect --unit=spark-test --working-directory="$PWD" bash test.sh
systemd-run --user --collect --unit=spark-work --working-directory="$PWD" python3 -u bench.py --tag mesures --suite work --kernels loop --cost 0.01,0.10,0.10 spark code
systemd-run --user --collect --unit=spark-compare --working-directory="$PWD" python3 -u bench.py --suite screen --tag essai reference t8 t16 turbo spark
systemd-run --user --collect --unit=spark-long --working-directory="$PWD" python3 -u bench.py --tag longues --suite long --kernels loop --cost 0.01,0.10,0.10 code spark
python3 report.py .lab/essai.jsonl
```

Le modèle principal doit être accessible sous `fast.gguf` et le petit modèle de Meta sous `draft-int4.gguf` dans `/srv/models/gguf/muse-glimmer`. On peut remplacer ce répertoire avec `GLIMMER_MODELS`. Le témoin `reference` utilise `../build/bin/llama-server` ou le chemin défini par `GLIMMER_BASE`. L’option `--official` nécessite le fichier facultatif `trials/spark-lab-control.gguf`. Le script facultatif `fetch-control.sh` récupère ce témoin de 15,69 Go après vérification de l’empreinte SHA-256. Le script de compilation n’installe aucun poids.

Un identifiant de mesure correspond à un fichier JSONL. Choisir un nouvel identifiant à chaque exécution. Les sorties chronométrées sont de taille imposée et comptent les tokens de raisonnement. Les mesures enregistrent le temps total, la vitesse de décodage donnée par le serveur, une empreinte du texte visible et la largeur des arbres. Les journaux bruts du moteur restent dans `.lab`. Les tests de correction utilisent un arrêt naturel. Les deux petites fonctions générées sont évaluées par un interpréteur restreint qui refuse les opérations inconnues. Aucune exécution libre de code généré.

## Profils de mesure

- `reference` utilise le moteur de référence du Spark avec 7 propositions linéaires. Il emploie le même auxiliaire INT4 que les candidats. Un seul emplacement, sans vision, comme sur les autres profils. Il ne reproduit donc pas l’intégralité du service utilisateur.
- `chain` et `deep` utilisent le moteur dérivé avec une chaîne de 7 et 15 propositions.
- `t8`, `t16` et `t24` fixent le nombre de positions vérifiées, racine comprise.
- `turbo` reprend le réglage de croissance du projet Glimmer Turbo. Le profil de noyaux CUDA et la précision du cache sont des options indépendantes.
- `spark` active notre règle. `--cost 0.01,0.10,0.10` ajuste le seuil de croissance aux paliers de 8, 16 et 24 positions.
- `--kernels safe` désactive les groupes expérimentaux SMALLOPS, DRAFTOPT et LOOPOPT. `--kernels loop` conserve les optimisations de boucle. Les autres modes servent au diagnostic et peuvent produire du texte incohérent. Le lanceur interactif ne les propose pas.
- `--pack` autorise la conversion compacte sur le GPU intégré CUDA et force le chargement mmap pour rendre les données accessibles au contrôle des blocs. La conversion n’a lieu que si les facteurs de quantification sont uniformes et si le backend accepte le tenseur. Option expérimentale désactivée par défaut. `--kv q8_0` modifie la précision du cache. Le réglage courant est f16.

Les contrôles de charge reposent sur systemd utilisateur, journalctl, la mémoire disponible et nvidia-smi. Une mesure s’arrête si le service principal génère pendant le test. Le serveur de laboratoire lancé manuellement ne se retire pas automatiquement si le chat est utilisé en parallèle. Sa mise en veille intervient après trois minutes d’inactivité.

## Provenance

Voir les [notices des composants tiers](THIRD_PARTY_NOTICES.md) pour les deux dépendances externes sous licence MIT. [Glimmer Turbo](https://github.com/NevermindNilas/glimmer-turbo/tree/3e5dfe8808c09177b22c5d15e392531f2af3c576) fournit l’arbre, l’échantillonnage et les noyaux CUDA. [llama.cpp](https://github.com/ggml-org/llama.cpp/tree/e922afc6eaafefa3aafe1ef5a806643171b46841) fournit le moteur. Les modifications locales portent sur le choix de largeur, les passages repris du contexte, la géométrie des blocs CUDA, la détection du GPU intégré, l’instrumentation et les tests. Ce projet ne revendique pas les implémentations amont. Les résultats publiés pour une RTX 3090 ne s’appliquent pas directement au GB10.
