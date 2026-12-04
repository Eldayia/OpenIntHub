# Integration Obsidian - OpenINT Hub

Export du catalogue en markdown, a sens unique, vers un coffre Obsidian.

## Principe

L'endpoint `GET /api/v1/export?format=markdown` (scope sources:read)
renvoie un zip contenant :

- README.md (sommaire) ;
- Sources/<slug>.md (une note par source) ;
- Categories/<slug>.md (une note par categorie) ;
- Workflows/<slug>.md (une note par workflow).

Le script `example-export.sh` telecharge le zip puis l'extrait dans
$VAULT_DIR/OSINT/ :

    VAULT_DIR=/chemin/vers/coffre OPENINT_URL=https://osint.example.com \
      OPENINT_TOKEN=<jeton> sh integrations/obsidian/example-export.sh

## Frontmatter des notes

| Cle | Valeur |
| --- | --- |
| type | type de la note (source, categorie, workflow) |
| category | liste de categories |
| tags | liste de tags |
| url | URL de la source |
| pricing | free, free_account, freemium, paid, unknown |
| status | active, degraded, temporarily_unavailable, manual_check_required, restricted, unknown |
| difficulty | beginner, intermediate, advanced, unknown |
| last_verified | date de derniere verification |
| date_added | date d'ajout au catalogue |

## Wikilinks

Les notes se referencent via des [[wikilinks]] (source vers categorie,
workflow vers sources utilisees, etc.). Gardez le formatage wikilink
active dans Obsidian pour que ces liens fonctionnent.

## Exemples Dataview

Sources actives et gratuites, par difficulte croissante :

```dataview
TABLE pricing, status, difficulty, last_verified
FROM "OSINT/Sources"
WHERE pricing = "free" AND status = "active"
SORT difficulty ASC
```

Dix dernieres sources ajoutees :

```dataview
TABLE date_added, url, pricing
FROM "OSINT/Sources"
SORT date_added DESC
LIMIT 10
```

## Sens unique

ATTENTION : la synchronisation est a sens unique (OpenINT Hub -> coffre).
Chaque export ecrase le dossier OSINT/ : toute modification locale est
perdue. Traitez le dossier OSINT/ comme une reference en lecture seule.

## Alternative CLI

    openint export --format markdown --output export.zip

Puis extrayez le zip manuellement dans le coffre :
`unzip -o export.zip -d $VAULT_DIR/OSINT/`.
