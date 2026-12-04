# Integration Hermes - OpenINT Hub

Hermes v0.23.6 se connecte au catalogue OpenINT Hub via le serveur MCP
`openint-hub` (18 outils), avec un repli REST si le MCP est indisponible.

## Prerequis

- Hermes >= 0.23.6, avec la gateway activee pour les jobs planifies.
- Une instance OpenINT Hub joignable (ex. https://osint.example.com).
- Un jeton API cree dans l'interface web.

## Installation

### 1. Jeton API

Dans l'interface web : Administration > "Parametres du serveur" >
"Jetons API". Creez un jeton avec les scopes :

- sources:read
- stats:read
- submissions:write

La valeur n'est affichee qu'une seule fois. Ajoutez-la dans
~/.hermes/.env :

    OPENINT_API_TOKEN=<valeur>

### 2. Serveur MCP

Copiez le bloc `mcp_servers` de `config.example.yaml` dans
~/.hermes/config.yaml et decommentez-le :

    mcp_servers:
      openint-hub:
        url: https://osint.example.com/mcp
        headers:
          Authorization: "Bearer ${OPENINT_API_TOKEN}"

Hermes charge ${OPENINT_API_TOKEN} depuis ~/.hermes/.env et echoue
fermement si la variable est absente (le serveur n'est pas enregistre,
aucun outil n'expose). Laissez le bloc `tools.include` commente :
`include: []` n'enregistre aucun outil.

### 3. Skills (deux methodes)

Methode A, depuis un depot GitHub :

    hermes skills install <owner>/<repo>/<chemin> --category osint

Methode B, copie manuelle : chaque skill vit dans
~/.hermes/skills/<categorie>/<nom>/ :

    mkdir -p ~/.hermes/skills/osint
    cp -r integrations/hermes/skills/osint-source-discovery ~/.hermes/skills/osint/

Skills fournis : osint-source-discovery, osint-catalog-maintenance,
osint-source-enrichment, osint-resource-advisor, osint-source-ingestion.

### 4. Jobs cron

Dry-run d'abord, puis creation reelle :

    sh integrations/hermes/install-cron.sh --dry-run
    sh integrations/hermes/install-cron.sh
    hermes cron list --all

Voir jobs/README.md pour le detail des 5 jobs.

## Verification

    hermes mcp list                 # openint-hub doit apparaitre (18 outils)
    hermes mcp test openint-hub     # test de connexion

Question exemple a poser ensuite :

> Combien de sources compte le catalogue OpenINT Hub, et quelles sont
> les categories les plus faibles ?

(get_catalog_stats et list_categories doivent repondre sans erreur.)

## Outils exposes (18)

Lecture : search_sources, get_source, list_categories, list_tags,
list_recent_sources, list_recent_changes, list_unverified_sources,
list_unavailable_sources, get_catalog_stats, check_duplicate.

Ecriture (soumissions moderees, jamais d'ecriture directe du catalogue) :
submit_source, submit_sources_batch, suggest_source_update,
add_verification_evidence, report_broken_source,
request_source_verification, suggest_category, add_public_source_note.

## Coupe-circuit

L'administrateur peut couper toutes les ecritures : interface web,
Administration > "Parametres du serveur" > "Ecriture Hermes". Coupe : les
8 outils d'ecriture refusent les appels ; les 10 outils de lecture
continuent de fonctionner. Si toutes les ecritures echouent, verifiez ce
reglage avant tout debogage.

## Repli REST

Si le MCP est indisponible, l'API REST reste disponible via le proxy
SvelteKit : https://<host>/api/v1 (meme jeton, header
`Authorization: Bearer <token>`).

Endpoints :

- GET /sources : filtres q, category_slug, tag, pricing_model,
  availability_status, maintenance_status, verification_status,
  pricing_status, difficulty_level, open_source, self_hostable,
  account_required, api_available, free_api_available, source_type,
  discovery_origin, is_archived, include_paid, sort, dir, page,
  per_page (max 100).
- GET /sources/<uuid> : une source par UUID uniquement (pas de slug).
- GET /search?q=<requete>&limit=<n>
- GET /categories ; GET /categories/tree ; GET /tags
- GET /stats
- POST /submissions : {url, name?, category_slug?, tags[]?, notes?} ;
  repond 201 ; les doublons creent aussi une soumission.
- POST /sources/<id>/verify : 202 ; scope sources:write.
- POST /tokens : {name, scopes[], expires_at?} ; admin ; valeur en clair
  affichee une seule fois.
- GET /export?format=markdown : export zip markdown ; scope sources:read.

Sans equivalent REST (MCP uniquement) : check_duplicate,
submit_sources_batch, suggest_source_update, add_verification_evidence,
report_broken_source, suggest_category, add_public_source_note.

Scopes : sources:read, sources:write, stats:read, submissions:read,
submissions:write, collections:read, collections:write, admin.

Exemples :

    curl -sf -H "Authorization: Bearer ${OPENINT_API_TOKEN}" \
      "https://osint.example.com/api/v1/search?q=whois&limit=10"

    curl -sf -X POST -H "Authorization: Bearer ${OPENINT_API_TOKEN}" \
      -H "Content-Type: application/json" \
      -d '{"url":"https://exemple.com/outil","name":"Outil"}' \
      "https://osint.example.com/api/v1/submissions"

## Ancien nommage (legacy)

Les anciennes integrations referencent parfois les outils sous la forme
`mcp_openint-hub_*`. Depuis Hermes v0.23.6, le nom correct est
`mcp__openint_hub__<outil>` (double underscore apres mcp, nom du serveur
en underscores). Mettez a jour tout prompt ou skill qui utilise encore
l'ancien format.
