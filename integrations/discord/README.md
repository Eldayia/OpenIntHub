# Integration Discord - OpenINT Hub

Livraison des rapports Hermes vers Discord, et ingestion a la demande.

## Canaux

| Canal | Role |
| --- | --- |
| #osint | Discussions OSINT generales ; livraison de l'enrichissement hebdo ; ingestion a la demande. |
| #osint-new-tools | Livraison de la decouverte quotidienne. |
| #osint-watch | Veille manuelle ; aucun job automatique n'y publie pour l'instant. |
| #osint-maintenance | Rapports de maintenance quotidienne et d'audit mensuel. |
| #osint-weekly | Rapport hebdomadaire. |

## Mention ou reponse libre

Le bot ne repond dans un canal que s'il est @mentionne, sauf si
l'identifiant du canal figure dans la variable d'environnement
DISCORD_FREE_RESPONSE_CHANNELS :

- cette variable contient des IDs de canaux (chiffres), jamais des noms ;
- pour permettre l'ingestion "Ajoute <url>" dans #osint sans mention,
  ajoutez l'ID du canal a DISCORD_FREE_RESPONSE_CHANNELS.

## Correspondance jobs -> canaux

| Job | Canal |
| --- | --- |
| OpenINT - Decouverte quotidienne | #osint-new-tools |
| OpenINT - Maintenance quotidienne | #osint-maintenance |
| OpenINT - Enrichissement hebdo | #osint |
| OpenINT - Rapport hebdomadaire | #osint-weekly |
| OpenINT - Audit mensuel | #osint-maintenance |

Le skill osint-source-ingestion repond a la demande, dans le canal ou il
est mentionne (ou un canal liste dans DISCORD_FREE_RESPONSE_CHANNELS).

## Anti-spam

- Un job livre au plus un message par canal et par execution.
- Un job sans rien a signaler doit repondre exactement "[SILENT]" :
  Hermes supprime alors la livraison Discord.
- Decouverte : maximum ~10 soumissions par jour.
- Pas de @everyone, pas de ping de role dans les livraisons automatiques.
- Rapports courts ; details techniques a la demande.

## Repli webhook entrant : NON IMPLEMENTE

Un simple webhook entrant Discord (sans bot) a ete envisage comme repli
de livraison minimale. Il n'est PAS IMPLEMENTE : n'activez pas de webhook
entrant pour OpenINT Hub, livrez les jobs via le bot Hermes.
