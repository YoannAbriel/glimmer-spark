# Du token à la réponse

[Retour à l’installation](../README.md) · [Guide PDF](guide.pdf) · [Simulateur](explorer.html) · [Données des essais](../results/)

Pour essayer les exemples, téléchargez `explorer.html` et ouvrez-le dans votre navigateur. Ce fichier contient tout le simulateur. Il fonctionne hors ligne sans serveur, modèle ni GPU. Depuis la racine du projet sur macOS, utilisez `open docs/explorer.html`.

## 1. Que représentent 202 tokens par seconde ?

![Six étapes de génération ordinaires donnent six tokens par réponse. Quatre réponses cumulent vingt-quatre tokens.](parallel.svg)

Un token est un fragment de texte. En décodage ordinaire, le modèle s’appuie sur les tokens précédents pour produire le suivant. Le GPU peut traiter plusieurs suites à la fois et partager une partie des lectures des poids. Chaque suite conserve son propre historique.

Supposons que le débit reste constant, avec 32 réponses actives pendant toute la mesure et un partage égal. Voici le temps de décodage d’une réponse de 1 000 tokens.

| Scénario illustratif | Débit cumulé | Débit par réponse | Temps par réponse |
|---|---:|---:|---:|
| Une demande isolée | 30 tok/s | 30 tok/s | 33,33 s |
| 32 demandes | 202 tok/s | 6,31 tok/s | 158,42 s |

Le calcul utilise les valeurs avant arrondi. Les durées excluent la lecture de l’entrée et l’attente avant traitement. Le débit cumulé réel dépend de la charge. Pour le développement, chronométrez aussi le temps jusqu’au premier token et jusqu’au passage des tests.

## 2. Comment accélérer un seul texte ?

![Après return, l’auxiliaire propose plusieurs suites. Le modèle principal valide x + 1 et rejette les autres branches.](speculation.svg)

**Anticiper la suite.** Avec Glimmer et DFlash-2, un petit modèle propose plusieurs fragments. Le modèle principal peut en valider plusieurs en un passage. Quand les propositions sont mauvaises, le travail de l’auxiliaire peut coûter plus cher que le temps gagné.

**Conserver le code intact.** Quand le modèle réécrit un fichier en modifiant quelques lignes, le moteur peut retrouver les passages inchangés dans le texte fourni et les vérifier en bloc. Le [laboratoire](../LAB.md) décrit la sélection des branches et les [essais de retouche](../RESULTATS.md) mesurent le temps gagné.

**Éviter de relire le début.** Lors de plusieurs demandes sur le même fichier, `edit.py --reuse` place la partie stable en tête. Si le moteur a encore ce préfixe en cache, il peut éviter une partie du calcul d’entrée. Le fichier voyage toujours en entier. Sur [quatre lectures consécutives](../HEURE.md), le temps cumulé est passé de 23,84 à 11,80 secondes.

## 3. Où va la demande suivante ?

![Le routeur donne la première place à code6 puis les trois autres à batch. Il refuse une nouvelle demande tant que les quatre restent actives.](route.svg)

Dans **Routage**, partez de l’exemple à quatre places. Ajoutez une demande pour remplir le moteur `batch`. Ajoutez-en une autre pour observer le refus HTTP 429. Cliquez sur la requête numéro 1 puis envoyez une nouvelle demande. Elle revient sur `code6`.

Sélectionnez **Autre GGUF** puis **Générer du texte** et **Modifier un fichier**. Le premier choix passe par `plain` et la retouche reconnue par `lookup`. Avec une seule place, seul `lookup` est chargé pour ce modèle.

Avec 32 places et Glimmer, le [test sur le Spark](../VALIDATION.md) a vérifié 32 réponses courtes, dont une sur `code6` et 31 sur `batch`. Il vérifie que les réponses arrivent et sont correctes sur cet exercice. Le débit soutenu de 32 agents de développement reste à mesurer.

## 4. Quel est le bon indicateur pour le code ?

![Le modèle seul termine les six tâches en 352,21 s, DFlash classique en 95,86 s et le profil code en 72,88 s.](classique.svg)

La [première comparaison](../QUALITE.md) mesure les six mêmes demandes à température zéro. Les profils passent les mêmes contrôles automatiques. Seules deux réponses sont identiques entre les trois profils. Ouvrez [la comparaison HTML](../results/comparison.html) localement pour lire les solutions côte à côte.

![Dans une autre série, code6 génère plus vite et produit plus de tokens. Le profil direct rate le calcul de la médiane.](mesures.svg)

Dans la [série de réglage](../HEURE.md), `code6` génère 4 901 tokens contre 4 290 pour `code`. Le débit augmente de 17,9 % mais les six réponses arrivent seulement 2,8 % plus vite. Le profil `direct` change la façon de répondre et donne 26 au lieu de 24,5 pour la médiane. Il reste exclu du routage automatique.

Les graphiques utilisent les six premières réponses de chaque série, sans la répétition de contrôle. Le débit divise le nombre total de tokens par le temps de décodage cumulé. La durée additionne les temps HTTP hors chargement du modèle. Les 1 015 contrôles concernent cinq exercices. La revue écrite fait l’objet d’une lecture séparée.

| Graphique | Réponses | Contrôles | Identifiants dans l’ordre du graphique |
|---|---|---|---|
| Modèle seul et variantes | [quality.jsonl](../results/quality.jsonl) | [scores.jsonl](../results/scores.jsonl) | `classic`, `reference`, `code` |
| Réglages | [hour-quality.jsonl](../results/hour-quality.jsonl) | [hour-scores.jsonl](../results/hour-scores.jsonl) | `ha0`, `hw6`, `hf0` et suffixe `scores` pour les contrôles |
