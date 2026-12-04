# openint - CLI d'OpenINT Hub

`openint` est l'interface en ligne de commande d'[OpenINT Hub](../README.md),
le catalogue de ressources OSINT auto-hébergé. Elle parle à l'API REST du
serveur (`/api/v1`) avec un **token API personnel** : chercher, lister,
afficher des sources, en proposer de nouvelles, déclencher des vérifications,
exporter le catalogue et consulter les statistiques.

- Python 3.11 ou plus récent, aucune dépendance système.
- Sortie humaine en français (tableaux `rich`), ou JSON avec `--json`.
- Codes de sortie stables, pensés pour les scripts.

> L'interface n'a pas encore été testée contre une instance réelle : les tests
> unitaires simulent l'API. Voir [Limites connues](#limites-connues).

## Installation

Avec [pipx](https://pipx.pypa.io) (recommandé, environnement isolé) :

```sh
# Depuis un clone du dépôt
pipx install ./cli

# Depuis Git
pipx install git+https://github.com/your-org/openint-hub.git#subdirectory=cli
```

Autrement, avec `pip` ou `uv` :

```sh
pip install ./cli
uv tool install ./cli
```

Vérifier :

```sh
openint --help
openint --version
```

## Configuration

Le CLI a besoin de deux choses : l'URL du serveur et un token API. Pour
chacune, la première valeur trouvée gagne :

1. l'option en ligne de commande (`--url`, `--token`) ;
2. la variable d'environnement (`OPENINT_URL`, `OPENINT_TOKEN`) ;
3. le fichier de configuration (`$XDG_CONFIG_HOME/openint/config.toml`,
   par défaut `~/.config/openint/config.toml`).

### Créer un token

Dans l'interface web : **Paramètres > API tokens**. Le token n'est affiché
qu'une fois ; il ressemble à `oit_1a2b3c4d_secret`. Choisissez au minimum les
portées dont vous avez besoin :

| Commande                              | Portée requise    |
| ------------------------------------- | ----------------- |
| `search`, `list`, `show`, `categories` | `sources:read`    |
| `stats`                               | `stats:read`      |
| `add`                                 | `submissions:write` |
| `submissions`                         | `submissions:read` |
| `verify`, `export`                    | `sources:write`   |
| `health`                              | `sources:read` (contrôle du token) |

### Fichier de configuration

```sh
openint config init                       # crée le fichier (vide)
openint config set url https://hub.example.com
openint config set token oit_1a2b3c4d_votre_secret
openint config show                       # token masqué
```

`config init --url ... --token ...` écrit tout d'un coup ; `--force` remplace
un fichier existant. Le fichier est créé avec les droits `0600` (lisible par
vous seul) puisqu'il contient le token. Vous pouvez aussi l'écrire à la main :

```toml
[server]
url = "https://hub.example.com"
token = "oit_1a2b3c4d_votre_secret"
```

`config show` affiche les valeurs résolues, leur provenance (option,
environnement, fichier) et le token **masqué** : `oit_1a2b****...1234`. Le
token n'est jamais affiché en clair par le CLI.

> Évitez `--token` dans un terminal partagé : les options sont visibles dans
> la liste des processus (`ps`). Préférez le fichier ou `OPENINT_TOKEN`.

## Utilisation

Les options globales (`--json`, `--url`, `--token`, `--no-color`, `--insecure`)
se placent **avant** la commande :

```sh
openint --json list --free
openint --url https://hub.example.com --token oit_... search shodan
```

### `openint search REQUÊTE`

Recherche full-text dans les noms et descriptions ; affiche aussi les
catégories et tags qui correspondent.

```sh
openint search shodan
openint search "réseaux sociaux" --limit 5
```

### `openint list`

Liste les sources du catalogue. Par défaut : sources non archivées et non
exclusivement payantes, 25 par page, triées par nom.

```sh
openint list
openint list --free --open-source --sort popularity_score --dir desc
openint list --category social-networks --tag geolocation
openint list --status temporarily_unavailable     # disponibilité
openint list --verification-status unverified
openint list --all                                   # parcourt toutes les pages
openint list --page 2 --per-page 100
openint list --include-paid                          # sources payantes uniquement incluses
```

`--free` correspond à `pricing_model=free` (gratuit sans compte). `--status`
prend les valeurs `active`, `degraded`, `temporarily_unavailable`,
`manual_check_required`, `restricted`, `unknown`. `--sort` accepte `name`,
`created_at`, `updated_at`, `popularity_score`, `last_verified_at`,
`maintenance_status`.

### `openint show ID`

Fiche détaillée d'une source (l'UUID est la colonne `ID` de `list` et
`search`).

```sh
openint show 3f2a9c1e-7b2d-4e8a-9c1f-2d5b8e4a7c90
```

### `openint add URL`

Propose une nouvelle source. Cela crée une **soumission**, relue par un
modérateur avant d'entrer dans le catalogue.

```sh
openint add https://example.org/tool --name "Mon outil" \
    --category social-networks --tag geolocation --tag mapping \
    --notes "Gratuit, compte requis pour l'export"
```

Si l'API signale un doublon probable, un avertissement est affiché après
l'identifiant de la soumission.

### `openint verify ID`

Met une vérification HTTP de la source en file d'attente ; le worker la traite
en arrière-plan (réponse `202`, rien n'est vérifié sur le moment).

```sh
openint verify 3f2a9c1e-7b2d-4e8a-9c1f-2d5b8e4a7c90
```

### `openint export`

```sh
openint export --format json                  # sur la sortie standard
openint export --format yaml --output catalog.yaml
openint export --format markdown --output catalog.zip   # archive zip, --output obligatoire
openint export --format json --output exports/          # un dossier : nom de fichier fourni par le serveur
```

Le contenu de l'export est écrit tel quel (il est déjà lisible par une
machine : `--json` ne le modifie pas). Quand `--output` est un dossier
existant, le nom de fichier vient de l'en-tête `Content-Disposition`, sinon
`openint-export.<ext>`.

### `openint submissions`

Soumissions de sources, en attente par défaut.

```sh
openint submissions
openint submissions --status rejected
openint submissions --status all --page 2
```

### `openint stats`

Chiffres du catalogue : sources, gratuites, open source, vérifiées,
indisponibles, soumissions en attente, favoris, prochaines vérifications et
derniers changements.

### `openint categories`

Arbre des catégories avec, pour chacune, son slug et son nombre de sources
(descendantes comprises).

### `openint health`

Vérifie que l'API répond (aucune authentification requise pour cela), affiche
sa version, puis contrôle le token avec `GET /sources?per_page=1`. Sort avec
`0` si tout va bien, `2` si le token est absent, invalide ou sans la portée
`sources:read`, `4` si l'API est injoignable.

```sh
openint health && openint list
```

## Sortie JSON (`--json`)

Avec `--json`, chaque commande écrit un seul document JSON sur la sortie
standard (indenté, UTF-8). Les données des commandes qui interrogent l'API
sont celles de l'API, sans transformation :

```sh
openint --json search shodan | jq '.sources[].name'
openint --json list --free --all | jq '.items | length'
openint --json show 3f2a9c1e-... | jq '{name, homepage_url, pricing_model}'
openint --json stats | jq '.totals.verified'
openint --json verify 3f2a9c1e-... | jq .job_id
```

Formes particulières :

- `list --all` : `{"items": [...], "total": N}`.
- `export` : contenu de l'export tel quel ; avec `--output`,
  `{"format": "markdown", "written": "/chemin/catalog.zip", "bytes": 1234}`.
- `config show` : `{"path", "file_exists", "url", "url_source", "token", "token_source"}`
  avec `token` **toujours masqué** et les sources `flag`, `env`, `file` ou
  `null`.
- `health` : `{"status", "version", "url", "auth": {"ok": true}}`.

### Erreurs en JSON

En cas d'erreur, le document est `{"error": {...}}` sur la sortie standard et
la sortie d'erreur standard reste vide :

```json
{
  "error": {
    "code": "unauthorized",
    "message": "Unauthorized (401): Invalid or unknown API token. Check your API token (OPENINT_TOKEN, --token or 'openint config set token')",
    "http_status": 401,
    "api_code": "invalid_token"
  }
}
```

`code` est stable : `config`, `missing_token`, `unauthorized`, `forbidden`,
`not_found`, `endpoint_not_found`, `request_rejected`, `server_error`,
`unreachable`, `invalid_response`, `invalid_id`, `usage`, `output`. Les
messages d'erreur en JSON sont en anglais (`message`) ; sans `--json`, ils
sont en français sur la sortie d'erreur standard. `api_code` est le code
renvoyé par l'API (`token_expired`, `source_not_found`...) quand il y en a un.

Sans `--json`, l'erreur est en français sur `stderr` :

```
Erreur : API injoignable (https://hub.example.com/api/v1) : All connection attempts failed
```

## Codes de sortie

| Code | Signification                                              |
| ---- | ---------------------------------------------------------- |
| `0`  | Succès.                                                    |
| `1`  | Erreur générique : option inconnue, requête refusée par l'API (400, 409, 422, 429), erreur serveur (5xx), réponse illisible, configuration absente, écriture impossible. |
| `2`  | Erreur d'authentification : token absent (401), expiré, révoqué, ou portée insuffisante (403). |
| `3`  | Ressource introuvable (404 avec un code API, par exemple une source inconnue). |
| `4`  | API injoignable : connexion impossible, délai de 10 s dépassé, certificat TLS refusé. |

```sh
openint list
case $? in
  0) echo ok ;;
  2) echo "token à renouveler" ;;
  4) echo "serveur injoignable" ;;
esac
```

## Sécurité

- Le certificat TLS du serveur est vérifié. `--insecure` désactive la
  vérification (avertissement affiché) ; à réserver à un serveur de test.
- Le fichier de configuration est créé en `0600`.
- Les appels ont un délai de 10 s et ne sont pas réessayés.

## Développement

```sh
cd cli
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -e '.[dev]'
.venv/bin/python -m pytest tests/ -q
uvx ruff check .
```

Les tests utilisent `pytest`, `respx` (API simulée) et le `CliRunner` de
Typer. Le layout du projet :

```
cli/
  openint/
    main.py     commands Typer (aide en français)
    client.py   client HTTP, correspondance des erreurs vers les codes de sortie
    config.py   résolution de la configuration et fichier config.toml
    output.py   état de la sortie, JSON, type d'erreur
    render.py   vues humaines (tableaux, fiche, arbre)
  tests/
  README.md
```

## Limites connues

- Pas encore testé contre une instance réelle d'OpenINT Hub (la stack n'est
  pas démarrée lors du développement) ; seuls les tests avec API simulée
  couvrent le comportement.
- `add`, `submissions` et `export` dépendent des endpoints `/submissions` et
  `/export` de l'API : s'ils ne sont pas servis par votre version du serveur,
  le CLI sort avec `1` et le code `endpoint_not_found`.
- Les options globales doivent précéder la commande (`openint --json list`) ;
  `openint list --json` est refusé par l'analyseur.
