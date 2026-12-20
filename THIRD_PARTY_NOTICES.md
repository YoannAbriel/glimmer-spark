# Licences et provenance

La [licence MIT du projet](LICENSE) couvre les contributions originales de Glimmer Spark. Elle permet de les utiliser, de les modifier et de les redistribuer gratuitement, y compris dans un produit commercial. Conservez la mention de copyright et le texte de la licence dans toute copie ou partie substantielle du logiciel.

## Moteur et correctif

[build.sh](build.sh) récupère séparément les deux composants suivants. Les scripts locaux reprennent certains extraits pour repérer et modifier les points d’intégration du moteur.

| Composant | Apport | Version et licence |
|---|---|---|
| llama.cpp | Moteur d’inférence, serveur et primitives de calcul | [`e922afc6eaaf`](https://github.com/ggml-org/llama.cpp/tree/e922afc6eaafefa3aafe1ef5a806643171b46841) · [MIT](https://github.com/ggml-org/llama.cpp/blob/e922afc6eaafefa3aafe1ef5a806643171b46841/LICENSE) |
| Glimmer Turbo | Arbre de prédiction, échantillonnage et noyaux CUDA | [`3e5dfe8808c0`](https://github.com/NevermindNilas/glimmer-turbo/tree/3e5dfe8808c09177b22c5d15e392531f2af3c576) · [MIT](https://github.com/NevermindNilas/glimmer-turbo/blob/3e5dfe8808c09177b22c5d15e392531f2af3c576/LICENSE) |

Les deux projets emploient le même texte MIT. Leurs mentions de copyright sont reproduites ensemble ci-dessous. Joignez ces notices aux copies qui intègrent ces composants ou des parties substantielles de leur code.

```text
MIT License

Copyright (c) 2023-2026 The ggml authors
Copyright (c) 2026 The glimmer-turbo authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Dépendances installées séparément

[install.sh](install.sh) installe les dépendances Python de [requirements.txt](requirements.txt) dans un environnement local. [aiohttp](https://pypi.org/project/aiohttp/3.14.5/) est distribué sous [licence Apache 2.0](https://github.com/aio-libs/aiohttp/blob/v3.14.5/LICENSE.txt). Les dépendances transitives et les outils de compilation, dont CUDA, conservent leurs propres conditions.

Avant de distribuer un binaire, une image de conteneur ou un environnement complet, vérifiez les licences et les notices des bibliothèques effectivement embarquées, y compris celles intégrées à llama.cpp.

## Poids et résultats

Le dépôt ne contient aucun poids de modèle. Le script facultatif [fetch-control.sh](fetch-control.sh) télécharge le modèle témoin officiel de Meta identifié dans le [manifeste de Glimmer Turbo](https://github.com/NevermindNilas/glimmer-turbo/blob/3e5dfe8808c09177b22c5d15e392531f2af3c576/versions.env). Pour cette révision de [Muse Glimmer 1.5 30B GGUF](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF/blob/916bf4e6737f6e99751310a7d4c569f21da516aa/README.md), consultez la [licence Apache 2.0](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF/blob/916bf4e6737f6e99751310a7d4c569f21da516aa/LICENSE) et la [politique d’utilisation de Meta](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF/blob/916bf4e6737f6e99751310a7d4c569f21da516aa/USAGE_POLICY.md).

Pour chaque autre modèle, y compris un modèle auxiliaire ou une quantification fournie par un tiers, vérifiez les conditions de la version exacte que vous utilisez. Les noms de modèles cités dans les essais identifient les configurations testées.

Les fichiers de [résultats](results/) incluent des mesures et des exemples de réponses générées. Avant de réutiliser du code issu de ces réponses, vérifiez sa provenance et les conditions qui lui sont applicables.
