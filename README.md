# ![Glimmer Spark](docs/glimmer.svg)

**Un serveur local pour votre éditeur et vos agents de code sur NVIDIA DGX Spark.** Glimmer Spark charge un modèle de texte GGUF et expose une seule API Chat Completions. Avec Glimmer et DFlash-2 sur GB10, le modèle principal peut vérifier plusieurs tokens à la fois. Les autres modèles compatibles avec llama.cpp disposent d’un mode de reprise du texte déjà présent.

[Installation](#installer-sur-le-spark) · [Guide illustré](docs/) · [PDF en 4 pages](docs/guide.pdf) · [English quick start](QUICKSTART.md) · [Contribuer](CONTRIBUTING.md) · [Licence MIT](LICENSE)

![Sur quatre places libres, code6 reçoit la première demande et batch les trois suivantes. Une cinquième reçoit HTTP 429 si toutes les places sont prises.](docs/route.svg)

**Essayer sans GPU.** Ouvrez [docs/explorer.html](docs/explorer.html) dans votre navigateur après téléchargement. Dans l’onglet **Débit**, comparez le temps nécessaire pour écrire 1 000 tokens en solo et en groupe. Dans **Routage**, ajoutez deux demandes à l’exemple initial et libérez une place en cliquant sur son numéro.

## Installer sur le Spark

Le système testé est Linux ARM64 avec un GB10 et CUDA 13. Prévoir Python 3.11 ou plus récent avec venv et pip, le compilateur CUDA nvcc, un compilateur C++17, CMake, Ninja, Git, curl, sha256sum, flock, ss, journalctl et nvidia-smi. Utiliser un chemin sans espaces. Les autres GPU NVIDIA sont expérimentaux.

Depuis la racine du projet, exécuter sans sudo.

```bash
./install.sh --check
./install.sh
```

La première commande vérifie les outils et le GPU hors ligne. La seconde crée un environnement Python sous `.lab`, récupère les sources épinglées de llama.cpp et Glimmer Turbo, vérifie le correctif, compile les moteurs puis lance les tests Python. Elle demande une connexion Internet. Aucun poids n’est fourni ou téléchargé. Pour plusieurs cartes, définir `CUDA_VISIBLE_DEVICES` avec un seul indice numérique avant l’installation et le lancement.

## Lancer un modèle

**Avec un fichier GGUF local**, remplacer le chemin par celui d’un modèle de texte compatible avec la version de llama.cpp épinglée.

```bash
./glimmer.sh --model /chemin/vers/modele.gguf --check
./glimmer.sh --model /chemin/vers/modele.gguf
```

**Avec Glimmer et son auxiliaire DFlash-2**, placer les poids ou liens symboliques dans le même répertoire. Les noms attendus sont `fast.gguf` pour la cible Q4 ou `current.gguf` pour la cible Q6 et `draft-int4.gguf` pour l’auxiliaire correspondant. Vérifier la compatibilité de la paire avant de la lancer. Le contrôle identifie la famille et les alias, pas la provenance des poids.

```bash
export GLIMMER_MODELS=/chemin/vers/glimmer
./glimmer.sh --check
./glimmer.sh
# Pour la variante Q6, arrêter le serveur puis lancer
./glimmer.sh --model "$GLIMMER_MODELS/current.gguf"
```

Sans variable, le répertoire de Glimmer est `/srv/models/gguf/muse-glimmer`. L’option `--check` valide le plan de démarrage sans charger le modèle. Pour le client Mac avec tunnel SSH, voir plus bas.

## Envoyer une requête

Dans un second terminal, utiliser l’API texte Chat Completions. La réponse indique le moteur dans l’en-tête `X-Glimmer-Route`.

```bash
curl -q --noproxy '*' -i http://127.0.0.1:18042/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"auto","messages":[{"role":"user","content":"Écris une fonction Python qui teste si une année est bissextile."}],"temperature":0,"max_tokens":1024}'
```

- `GET /health` indique les moteurs et le nombre de requêtes actives. `GET /v1/models` annonce l’alias local, modifiable avec `--alias`. Le nom `auto` est toujours accepté.
- `POST /v1/chat/completions` accepte une réponse texte par demande, y compris en continu avec `stream: true`. Les options de fonctions et de format sont transmises au moteur. Leur respect dépend du modèle. Le serveur n’exécute aucun outil.
- Le routeur renvoie HTTP 429 et `Retry-After: 1` si tous les emplacements sont occupés. Aucune requête n’est rejouée. Limites de 4 Mio par corps JSON et 15 minutes par appel au moteur.
- Le service est réservé à une machine de confiance. Il n’offre pas d’authentification. Les ports 18042 à 18044 restent sur la boucle locale. Ne pas les exposer à Internet. Les journaux des moteurs peuvent contenir du texte privé. Arrêter avec Ctrl+C.

## Comment le moteur est choisi

| Situation | Choix du routeur |
|---|---|
| Glimmer reconnu sur GB10 avec son auxiliaire | `code6` vérifie un arbre de propositions et réutilise les passages identiques. |
| Requête Glimmer supplémentaire | `batch` utilise DFlash-2 linéaire et traite plusieurs requêtes ensemble. |
| Autre modèle ou paire absente | `lookup` propose des passages du contexte au moyen du mode natif ngram-simple. |
| Autre modèle, génération libre, outils ou JSON | `plain` est prioritaire quand un second moteur est chargé. |

Pour les modèles génériques, la détection d’une retouche cherche un bloc de code et une instruction d’édition en français ou en anglais dans le dernier message, à partir de 256 caractères. En cas d’occupation, l’autre moteur est utilisé s’il est libre. Ce sont des règles fixes. Elles ne garantissent pas le meilleur temps à chaque requête. Le mode expérimental `direct` est exclu du routage automatique après plusieurs erreurs de calcul et de JSON.

**Mémoire et concurrence.** Par défaut, le GB10 démarre quatre emplacements si la mémoire disponible dépasse ou atteint deux fois le poids du fichier plus 36 Gio. Sinon, il en démarre un. Le reste des GPU démarre avec un emplacement. À partir de deux emplacements, deux processus chargent chacun les poids. Le calcul de mémoire est indicatif. Pour les modèles lourds, commencer avec `--slots 1`. Le contexte demandé par emplacement est de 16 384 tokens et peut être plafonné par le modèle. Les deux moteurs gardent des caches distincts.

```bash
./glimmer.sh --slots 1 --ctx 65536
./glimmer.sh --slots 32 --ctx 4096
```

Ces deux commandes sont des configurations alternatives pour Glimmer. Un seul lancement à la fois. Sur GB10, le démarrage vérifie également la mémoire, l’activité GPU et celle du service utilisateur glimmer.service. Le lanceur ne modifie pas ce service et ne suspend pas les tâches après le démarrage.

## Depuis le Mac

Installer le projet sur le Spark dans `~/glimmer-runtime/spark-lab`. Depuis une copie locale avec un alias SSH déjà configuré, lancer `SPARK_SSH=mon-spark ./spark.sh auto`. Le lanceur utilise un service systemd utilisateur temporaire et un tunnel local. Si le fichier privé `.lab/target` existe, `./spark.sh auto` suffit. Le mode auto utilise les poids du chemin par défaut sur le Spark. L’alias exposé est `glimmer`. Les autres profils restent disponibles dans le [guide du laboratoire](LAB.md).

Depuis la racine du projet à modifier, le client produit un diff à relire, sans appliquer ni exécuter le résultat. L’option `--reuse` favorise les demandes répétées sur un même fichier. Le fichier entier est transmis au serveur à chaque demande.

```bash
python3 /chemin/vers/glimmer-spark/edit.py --model auto --reuse src/module.py "Traite le cas vide" > proposition.diff
git apply --check proposition.diff
```

## Quel gain pour le développement ?

![Six tâches en série sur GB10 à température zéro. Le modèle seul prend 352,21 s, DFlash classique 95,86 s et le profil code 72,88 s.](docs/classique.svg)

Ces [six exercices](QUALITE.md) comparent trois profils sur un flux unique. Ils mesurent l’attente jusqu’à la fin des réponses, hors chargement initial. La compilation et l’intégration du code restent à chronométrer séparément.

Une [autre série](HEURE.md) compare `code` et `code6`. Le débit de décodage augmente de 17,9 % mais le temps gagné se limite à 2,8 % sur ce lot. Pour comprendre cet écart et le rôle des 32 agents, voir [les schémas et les mesures](docs/).

## Validation et licence

Le [bilan de validation](VALIDATION.md) distingue les essais en parallèle, les mesures mono-requête et les limites connues. La [procédure de contribution](CONTRIBUTING.md) décrit les tests sans GPU. Pour vérifier aussi le moteur compilé sur le Spark, lancer `bash test.sh` à l’arrêt du serveur.

Les contributions originales sont sous [licence MIT](LICENSE). Les [dépendances et poids](THIRD_PARTY_NOTICES.md) conservent leurs conditions propres.
