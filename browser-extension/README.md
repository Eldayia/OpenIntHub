# Extension navigateur OpenINT Hub

Extension compagnon d’OpenINT Hub pour Firefox et pour Chrome, Chromium et
leurs dérivés (Edge, Brave…) : un bouton dans la barre d’outils propose la
page en cours au catalogue, sans quitter la page. Le dossier contient aussi
un bookmarklet qui s’en passe d’extension ([Bookmarklet](#bookmarklet)).

L’extension ne lit ni le contenu ni le DOM des pages : seulement l’URL et le
titre de l’onglet actif, au moment où vous cliquez. Ce qu’elle envoie est ce
que vous voyez dans son formulaire, et cela ne part que vers votre hub.

## Fonctionnalités

- Un clic sur le bouton « Envoyer vers OpenINT Hub » ouvre une fenêtre où le
  nom et l’URL de la page sont pré-remplis (nom modifiable, 255 caractères au
  plus).
- Champs facultatifs : catégorie (slug), tags (séparés par des virgules) et
  notes pour le relecteur. Les 20 derniers slugs de catégorie sont proposés à
  la saisie.
- « Envoyer » crée une suggestion en attente de revue : rien n’entre dans le
  catalogue avant qu’un administrateur ne l’accepte. La requête part du
  script d’arrière-plan, elle survit à la fermeture de la fenêtre.
- En retour : un lien vers la file des suggestions (`/suggestions`) ; si l’URL
  correspond déjà à une source du catalogue, un avertissement « doublon
  potentiel » et un lien vers la source existante.
- Seules les pages `http(s)` sont acceptées ; les autres (`about:`,
  `chrome://`, `file:`…) sont refusées.
- Les erreurs s’affichent en français, avec la marche à suivre : jeton
  invalide, expiré ou révoqué, droits insuffisants, quota atteint, hub
  injoignable, autorisation du navigateur retirée. Après un échec, le
  formulaire reste affiché pour réessayer.

## Build

```sh
./build.sh
```

- `dist/firefox/` : manifeste v2 (Gecko).
- `dist/chromium/` : manifeste v3.

Le script ne compile rien : il copie `src/` et ajoute le manifeste de chaque
cible. Il lui faut un shell POSIX (`sh`) et les commandes `cp`, `mkdir`, `rm`,
`grep` et `sort` ; ni Node, ni empaqueteur. Il s’arrête au premier fichier
manquant, avant de toucher au `dist/` précédent, puis vérifie que chaque
manifeste ne référence que des fichiers présents dans le paquet. `dist/` n’est
pas suivi par git.

## Installation

### Firefox

1. Lancer `./build.sh`.
2. Ouvrir `about:debugging`, puis « Ce Firefox » (This Firefox).
3. « Charger un module complémentaire temporaire » (Load Temporary Add-on) et
   choisir `dist/firefox/manifest.json`.

Firefox 112 ou plus récent. L’extension est temporaire : elle disparaît à la
fermeture du navigateur, et après chaque rebuild il faut cliquer sur
« Recharger ». Une installation durable demande une extension signée par
Mozilla (auto-distribution via AMO, par exemple `web-ext build` puis
`web-ext sign`) ; ce n’est pas couvert ici.

### Chrome, Chromium et dérivés

1. Lancer `./build.sh`.
2. Ouvrir `chrome://extensions` et activer le « Mode développeur » (Developer
   mode).
3. « Charger l’extension non empaquetée » (Load unpacked) et choisir le dossier
   `dist/chromium`.

Chrome 103 ou plus récent. Le dossier doit rester en place : l’extension le
relit à chaque démarrage. Après un rebuild, cliquer sur « Recharger » sur la
carte de l’extension.

## Configuration (page d’options)

La page d’options s’ouvre d’elle-même à la première installation ; ensuite,
par le bouton « Options » de la fenêtre ou par la fiche de l’extension dans le
gestionnaire de modules du navigateur.

1. **Adresse du hub** : l’origine de l’interface web, par exemple
   `https://osint.example.com`, sans `/api` (un `/api` ou `/api/v1` final est
   retiré automatiquement). L’API est servie par cette même adresse : le
   serveur SvelteKit transmet `/api/*` au backend.
2. **Jeton API** : à créer dans le hub, « Paramètres > Jetons API », avec les
   droits « Suggestions : lecture » et « Suggestions : écriture » (il faut les
   deux). Un jeton commence par `oit_`.
3. **Tester la connexion** : vérifie que le hub répond (`/api/v1/health`), puis
   que le jeton est accepté (`/api/v1/submissions`).
4. **Enregistrer** : l’adresse et le jeton sont stockés dans `storage.local`.

À chaque test ou enregistrement, le navigateur demande (une seule fois)
l’autorisation d’accéder à l’origine du hub : c’est la seule que l’extension
puisse contacter. Quand l’adresse du hub change, l’autorisation de l’ancienne
origine est libérée. Si cette autorisation est retirée depuis le gestionnaire
d’extensions, la fenêtre signale « Autorisation refusée » : rouvrir les
options et enregistrer à nouveau.

## Utilisation

1. Ouvrir une page `http(s)` et cliquer sur le bouton OpenINT Hub.
2. Vérifier le nom ; renseigner si besoin la catégorie (slug, par exemple
   `moteurs-de-recherche`), les tags et les notes.
3. « Envoyer ». La suggestion attend alors la revue d’un administrateur dans
   le hub.

## Permissions

| Permission          | Usage                                                                                                   |
| ------------------- | ------------------------------------------------------------------------------------------------------- |
| `storage`           | Adresse du hub, jeton API et historique des catégories, dans `storage.local` (jamais `storage.sync`).    |
| `activeTab`         | À l’ouverture de la fenêtre : URL et titre de l’onglet actif. Rien d’autre.                             |
| Hôtes optionnels    | `https://*/*` et `http://*/*`, déclarés optionnels dans le manifeste. À l’exécution, l’extension ne demande que le motif de l’origine du hub (`https://osint.example.com/*`), depuis un clic dans les options. |

Pas de script de contenu, pas de lecture du DOM, pas de code distant : la CSP
des pages d’extension est `script-src 'self'; object-src 'none'`. Le manifeste
Firefox déclare qu’aucune donnée n’est collectée
(`data_collection_permissions`).

## Sécurité

- **Le jeton reste dans le navigateur.** Il est stocké dans `storage.local`,
  en clair dans le profil du navigateur (comme tout secret d’extension) :
  quiconque lit le profil peut le lire. Il est effacé à la désinstallation et
  n’est jamais synchronisé.
- **Il n’est envoyé qu’au hub.** Dans un en-tête `Authorization: Bearer`, vers
  l’origine configurée uniquement. Les cookies du hub ne sont jamais joints
  (`credentials: 'omit'`).
- **Un jeton dédié.** Créez-le pour l’extension, avec les seuls deux droits
  « Suggestions » : il se révoque depuis le hub sans gêner aucun autre client.
- **HTTPS fortement recommandé.** En HTTP simple, le jeton et les suggestions
  circulent en clair et peuvent être lus ou modifiés en chemin. L’HTTP n’a de
  sens que pour un hub de test, sur un réseau de confiance.

## Icônes

`src/icons/icon.svg` est la source (le même dessin que
`frontend/static/favicon.svg`) ; la fenêtre et la page d’options l’utilisent
tel quel. Les manifestes pointent vers ses exports PNG (16, 32, 48, 96 et
128 px), parce que Chromium n’utilise pas les icônes SVG. Après modification du
SVG, régénérer les PNG avec `rsvg-convert` :

```sh
for size in 16 32 48 96 128; do
	rsvg-convert -w "$size" -h "$size" src/icons/icon.svg -o "src/icons/icon-$size.png"
done
```

## Bookmarklet

`bookmarklet.js` propose la page en cours sans installer l’extension : il
envoie son URL et son titre comme suggestion (`POST /api/v1/submissions`) et
affiche le résultat dans une boîte de dialogue. Pas de catégorie, de tags ni
de notes. Sans permission d’hôte, il se soumet aux règles du web ordinaire :
lisez les limites ci-dessous avant de l’utiliser.

### Installation

1. Dans `bookmarklet.js`, remplacer les deux valeurs `CHANGE ME` : `hubUrl`
   (l’origine qui sert `/api/v1`, par exemple `https://osint.example.com`) et
   `apiToken` (un jeton avec les droits « Suggestions : lecture » et
   « Suggestions : écriture »).
2. Créer un signet dont l’URL est `javascript:` suivi de tout le fichier sur
   une seule ligne. Le champ du signet ne garde pas les sauts de ligne : le
   fichier ne contient que des commentaires de bloc et un point-virgule à la
   fin de chaque instruction, pour que la copie en une ligne reste valide.
3. Sur une page `http(s)`, cliquer sur le signet.

### Trois limites, à connaître avant

1. **Il faut `OPENINT_CORS_ORIGINS` côté hub.** La requête part du site
   visité, pas du hub : le backend n’ajoute d’en-têtes CORS que pour les
   origines listées dans cette variable, une liste exacte (schéma, hôte et
   port) de chaque site depuis lequel le bookmarklet sera utilisé, par exemple
   `https://github.com,https://www.bing.com`. Si l’origine de la page courante
   n’y figure pas, le navigateur bloque la réponse et le bookmarklet affiche
   « Requête impossible ». Avec Compose, la variable doit être ajoutée à
   l’ancre `x-backend-env` de `compose.yaml` pour parvenir au service
   `openint-api` (voir `.env.example`). Gardez cette liste courte : ce sont
   les sites que vous autorisez à appeler votre API depuis un navigateur.
2. **Le jeton vit dans un signet.** En clair, à la portée de quiconque accède
   à vos signets, et emporté par la synchronisation des signets si vous
   l’activez. Utilisez un jeton dédié, limité aux deux droits « Suggestions »,
   et révoquez-le depuis le hub au moindre doute.
3. **La CSP du site visité peut bloquer la requête** (`connect-src`), et le
   bookmarklet s’exécute dans le contexte de la page : un site malveillant
   peut intercepter l’appel, donc le jeton. Même message « Requête
   impossible ».

L’extension n’a aucune de ces trois limites : sa requête part du script
d’arrière-plan avec la permission d’hôte, et le jeton reste dans son stockage.
Dans les deux cas, un hub en HTTPS s’impose : depuis une page HTTPS, le
navigateur bloque les requêtes vers une adresse HTTP simple (contenu mixte).

### Messages du bookmarklet

- « Suggestion envoyée… » : la suggestion est en attente de revue.
- « …doublon potentiel » : la suggestion est enregistrée, mais l’URL
  correspond déjà à une source du catalogue.
- « Erreur 401 » ou « Erreur 403 » : jeton invalide, expiré ou révoqué, ou
  sans les droits suffisants.
- « Erreur 502 », « 503 », « 504 »… : le hub ou le proxy devant lui ne répond
  pas correctement.
- « Requête impossible… » : CORS, CSP, contenu mixte ou hub injoignable (voir
  les limites ci-dessus).
- « Seules les pages http(s) peuvent être envoyées » : la page courante n’est
  pas en `http(s)`.

## Structure du dossier

```
build.sh              build POSIX sh : dist/firefox, dist/chromium
manifests/            manifest.v2.json (Firefox), manifest.v3.json (Chromium)
src/background.js     envoie les suggestions (service worker, page d’événement)
src/common.js         réglages, permissions d’hôte, appels à l’API
src/popup/            fenêtre du bouton de la barre d’outils
src/options/          page d’options
src/icons/            icon.svg (source) et ses exports PNG
bookmarklet.js        bookmarklet (voir ci-dessus)
```

## Vérifier avant de livrer

```sh
shellcheck build.sh
python3 -m json.tool manifests/manifest.v2.json > /dev/null
python3 -m json.tool manifests/manifest.v3.json > /dev/null
./build.sh
```

Puis charger `dist/firefox` et `dist/chromium` comme ci-dessus et envoyer une
suggestion depuis une page réelle.
