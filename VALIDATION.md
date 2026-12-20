# Validation du lancement automatique

Essais du 20 décembre 2026 sur un NVIDIA GB10 sous Linux ARM64. Les tests suivants vérifient le fonctionnement du routeur. La compilation de contrôle était en cours pendant une partie des tests. Les durées sont indicatives.

| Essai | Résultat observé |
|---|---|
| Installation dans un dossier vide de toute compilation | Nouveau téléchargement du correctif vérifié et des sources, construction du serveur, du profil pilote et de la variante à six warps |
| Glimmer Q4, quatre requêtes en parallèle | Retouche exacte par code6, deux fonctions clamp et une fonction leap correctes par batch |
| Gemma 4 26B A4B, quatre requêtes en parallèle | Retouche exacte par lookup, trois fonctions correctes par plain |
| Glimmer Q4, 32 emplacements de 4 096 tokens | 32 réponses HTTP 200, toutes correctes, une par code6 et 31 par batch |
| Mac vers Spark avec le tunnel auto | Deux réponses JSON conformes en 5,52 et 1,72 s, puis diff conforme en 3,18 s |
| [SmolLM2 135M Instruct Q8](https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF) | Chargement, deux requêtes simultanées et flux SSE fonctionnels. Échec de la retouche et de clamp. |

Les requêtes de code utilisent les données synthétiques de [bench.py](bench.py). Chaque lot de quatre lance `edit`, `clamp`, `leap` et `clamp` à température zéro avec la graine 110. Une retouche isolée est ensuite vérifiée, puis une réponse en continu jusqu’au marqueur final. Le trafic parallèle a été envoyé depuis le Spark. Pour le test de 32 emplacements, chaque demande attend uniquement le successeur d’un entier différent entre 100 et 131. Ce test court ne mesure ni la qualité de code de 32 agents ni leur débit soutenu.

Le modèle supplémentaire SmolLM2 a été vérifié par SHA-256 avant l’essai et ne fait pas partie de la distribution. Les réponses HTTP réussies de ce modèle ne suffisent pas à valider le contenu généré. Les autres modèles GGUF restent à vérifier individuellement. Aucun test multimodal ni appel d’outil externe réel.

## Mesures antérieures

- [Comparaison du modèle seul avec DFlash et le profil code](QUALITE.md)
- [Optimisation sur une heure et compatibilité Q6, Gemma et Qwen](HEURE.md)
- [Résultats bruts](results/)

Ces mesures antérieures concernent un seul emplacement. Un débit élevé sur une retouche de fichier reflète la réutilisation de texte déjà présent dans le prompt. Il ne prédit pas la vitesse de création d’un nouveau programme.
