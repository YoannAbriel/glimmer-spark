# Débit sur le GB10

Mesures du 20 décembre 2026, un seul flux de texte sur la machine de l’utilisateur. Aucun autre modèle n’a servi les requêtes de test. Les appels passent par la boucle locale sur le Spark, hors réseau du Mac. Modèle principal AtomicChat Uncensored Q4_K_M, assistant Meta INT4, cache KV f16, fenêtre de 65 536 tokens, lot de 1 536, Flash Attention, effort de raisonnement low.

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
