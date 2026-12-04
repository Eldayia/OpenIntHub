# Jobs cron Hermes - OpenINT Hub

Cinq jobs planifies, installes par `../install-cron.sh` (idempotent : les
jobs deja enregistres ne sont pas recrees). Fuseau horaire : Europe/Paris.
Les prompts sont en francais ; chaque livraison va vers Discord.

| Nom | Planification | Skill | Livraison | Role |
| --- | --- | --- | --- | --- |
| OpenINT - Decouverte quotidienne | `0 8 * * *` | osint-source-discovery | discord:#osint-new-tools | Lacunes de couverture, recherche, verification, soumission (max ~10/jour) |
| OpenINT - Maintenance quotidienne | `0 3 * * *` | osint-catalog-maintenance | discord:#osint-maintenance | Sources indisponibles et changements recents, signalements avec preuves |
| OpenINT - Enrichissement hebdo | `0 18 * * 3` | osint-source-enrichment | discord:#osint | Completer les fiches non verifiees, sans rien inventer |
| OpenINT - Rapport hebdomadaire | `0 18 * * 0` | osint-resource-advisor | discord:#osint-weekly | Rapport conseil, catalogue uniquement |
| OpenINT - Audit mensuel | `0 9 1 * *` | osint-catalog-maintenance | discord:#osint-maintenance | Audit de sante, actions prioritaires |

## Installation

```sh
sh integrations/hermes/install-cron.sh --dry-run   # afficher sans creer
sh integrations/hermes/install-cron.sh             # creer les jobs manquants
hermes cron list --all                             # verifier
```

Le script extrait les noms des jobs existants depuis
`hermes cron list --all` (lignes "Name:") et ne recree jamais un job
portant un nom deja present.

## Alternative blueprint

Ces jobs peuvent aussi etre definis dans un blueprint Hermes plutot que
par le script. Si vous choisissez le blueprint : gardez les memes noms de
jobs (c'est le champ "Name" qui fait l'idempotence), les memes
planifications et les memes livraisons, et n'utilisez pas les deux
methodes en meme temps. Verifiez toujours le resultat avec
`hermes cron list --all`.

## Gateway requise

Les jobs ne s'executent que si la gateway Hermes tourne en permanence.
Sans gateway, les jobs restent enregistres mais ne se declenchent jamais.

## Reponse [SILENT]

Un job sans rien d'interessant a signaler doit se terminer par la
reponse finale exacte "[SILENT]" : Hermes supprime alors la livraison
Discord. Les prompts des jobs 1 a 3 integrent deja cette consigne.

## Debogage blocked_config

Un job en etat "blocked_config" signifie qu'il manque des elements de
configuration :

- identifiants Discord absents ou incomplets ;
- variable d'environnement requise par un skill absente de
  ~/.hermes/.env.

Corrigez ~/.hermes/.env (jeton, identifiants Discord), puis verifiez
avec `hermes cron list --all`. Attention : le coupe-circuit "Ecriture
Hermes" (interface web, Administration > "Parametres du serveur") fait
echouer les outils d'ecriture, mais ce n'est pas un etat blocked_config.
