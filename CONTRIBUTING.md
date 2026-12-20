# Contribuer à Glimmer Spark

Pour signaler un bug, indiquez le commit, le système, la commande minimale, le résultat attendu et le résultat obtenu. Utilisez des données fictives pour le reproduire.

Pour proposer une modification, créez une branche, ajoutez un test qui reproduit le problème puis vérifiez le correctif. Dans la demande de fusion, précisez les commandes exécutées, les résultats et les environnements que vous n’avez pas pu tester.

## Vérifier une modification sur CPU

Depuis un clone neuf, avec Python 3.11 ou plus récent, Bash, un compilateur C++17 et ShellCheck, lancez les mêmes vérifications que la CI Linux.

```bash
python3 -m venv .lab/ci
source .lab/ci/bin/activate
python3 -m pip install -r requirements.txt
shellcheck -- ./*.sh
bash test.sh
```

Cette suite ne demande aucun poids ni accès distant. Pour isoler les tests Python, lancez `python3 -m unittest discover -v`. Placez les nouveaux tests dans un fichier `test_*.py`. Les tests réseau doivent utiliser la boucle locale et des données synthétiques.

Si `.lab/build` existe, `test.sh` vérifie aussi le moteur compilé. Consultez le [guide d’installation](README.md) pour les essais GPU.

## Documenter un gain de vitesse

- Indiquez le modèle, la quantification, le GPU, les versions du moteur et de CUDA, le profil, le contexte et le nombre de requêtes simultanées.
- Comparez avec un témoin sur le même matériel. Gardez les mêmes requêtes, la même graine et les mêmes limites. Pour comparer la qualité, fixez la température à zéro et vérifiez les réponses, y compris les erreurs et les troncatures.
- Après préchauffage, répétez les mesures. Rapportez le temps total, les tokens générés et le débit. Séparez le texte neuf des retouches et signalez les préfixes réutilisés. En parallèle, distinguez le débit cumulé de la latence par requête.
- Conservez les échecs dans le bilan. Les [tests de qualité](QUALITE.md) et le [rapport d’essais](HEURE.md) illustrent cette méthode.

## Protéger les données et les machines

Gardez les poids, les journaux bruts, les clés, les fichiers privés et les coordonnées des serveurs hors du dépôt. Relisez les sorties et `git diff --cached` avant de publier. Vérifiez aussi les traces jointes aux tickets.

Relisez le code généré avant tout essai. Utilisez un environnement jetable sans réseau, sans privilèges ni accès aux fichiers de l’hôte, comme dans la [procédure d’évaluation](QUALITE.md).

Pour une vulnérabilité, contactez les responsables en privé. Utilisez le signalement privé de GitHub s’il est activé. Évitez de publier des détails exploitables dans un ticket ou une demande de fusion.

## Licence

En soumettant une contribution, vous acceptez sa diffusion sous [licence MIT](LICENSE) et confirmez que vous disposez des droits nécessaires. Citez les sources externes et conservez leurs mentions de licence. Les [composants tiers](THIRD_PARTY_NOTICES.md) gardent leurs conditions propres.

## Mettre à jour les schémas

Les fichiers SVG de [docs](docs/) sont autonomes. Conservez les textes alternatifs, les variantes anglaises de `route` et `parallel`, et les références aux données des essais. Ouvrez [guide.html](docs/guide.html) depuis une copie locale et imprimez les quatre pages au format PDF, avec les arrière-plans activés, sans marges ni en-têtes. Vérifiez le résultat avant de remplacer `docs/guide.pdf`.

Si les priorités de [router.py](router.py) changent, vérifiez aussi le [simulateur](docs/explorer.html). Essayez un emplacement, quatre puis 32, les deux familles de modèles, la saturation et le retour d’une place libre.
