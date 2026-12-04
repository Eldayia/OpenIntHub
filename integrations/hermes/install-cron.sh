#!/bin/sh
# Installe les 5 jobs cron Hermes pour OpenINT Hub (fuseau Europe/Paris).
#
#   1. OpenINT - Decouverte quotidienne   0 8 * * *   osint-source-discovery    -> discord:#osint-new-tools
#   2. OpenINT - Maintenance quotidienne  0 3 * * *   osint-catalog-maintenance -> discord:#osint-maintenance
#   3. OpenINT - Enrichissement hebdo     0 18 * * 3  osint-source-enrichment   -> discord:#osint
#   4. OpenINT - Rapport hebdomadaire     0 18 * * 0  osint-resource-advisor    -> discord:#osint-weekly
#   5. OpenINT - Audit mensuel            0 9 1 * *   osint-catalog-maintenance -> discord:#osint-maintenance
#
# Prerequis :
#   - hermes (>= 0.23.6) dans le PATH ;
#   - la gateway Hermes activee (sinon les jobs ne se declenchent pas) ;
#   - le serveur MCP openint-hub configure dans ~/.hermes/config.yaml ;
#   - les 5 skills installes ;
#   - les identifiants Discord disponibles (sinon : blocked_config).
#
# Usage :
#   ./install-cron.sh --dry-run    # affiche les commandes sans rien creer
#   ./install-cron.sh              # cree uniquement les jobs manquants
#
# Idempotent : un job portant deja exactement le meme nom n'est pas recree
# (noms extraits de "hermes cron list --all", lignes "Name:").

set -eu

DRY_RUN=0
for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        *)
            printf 'Option inconnue : %s\n' "$arg" >&2
            printf 'Usage : %s [--dry-run]\n' "$0" >&2
            exit 2
            ;;
    esac
done

if ! command -v hermes >/dev/null 2>&1; then
    echo "Erreur : hermes est introuvable dans le PATH." >&2
    exit 1
fi

# Liste des noms de jobs deja enregistres. Recuperation hors de toute
# condition pour que "hermes cron list --all" echoue franchement si la
# commande est cassee (set -e).
RAW_JOBS="$(hermes cron list --all)"
REGISTERED="$(printf '%s\n' "$RAW_JOBS" | sed -n 's/^[[:space:]]*Name:[[:space:]]*//p')"

TIMEZONE="Europe/Paris"

# Renvoie 0 si un job porte deja ce nom exact.
job_exists() {
    printf '%s\n' "$REGISTERED" | grep -qxF "$1"
}

# Cree un job (ou affiche la commande en dry-run) sauf s'il existe deja.
create_job() {
    _name="$1"
    _schedule="$2"
    _skill="$3"
    _channel="$4"
    _prompt="$5"

    if job_exists "$_name"; then
        echo "Deja present : $_name"
        return 0
    fi

    if [ "$DRY_RUN" -eq 1 ]; then
        printf '%s\n' "[dry-run] hermes cron create \"$_schedule\" \"$_prompt\" \\"
        printf '%s\n' "    --skill \"$_skill\" --name \"$_name\" \\"
        printf '%s\n' "    --deliver \"discord:$_channel\" --timezone \"$TIMEZONE\""
        return 0
    fi

    echo "Creation : $_name"
    hermes cron create "$_schedule" "$_prompt" \
        --skill "$_skill" \
        --name "$_name" \
        --deliver "discord:$_channel" \
        --timezone "$TIMEZONE"
}

# Job 1 : decouverte quotidienne, chaque matin a 8h00.
create_job \
    "OpenINT - Decouverte quotidienne" \
    "0 8 * * *" \
    "osint-source-discovery" \
    "#osint-new-tools" \
    "Analyse les statistiques et les categories du catalogue OpenINT Hub, identifie une lacune de couverture, cherche de nouvelles sources OSINT gratuites et fiables pour la combler, verifie chaque URL et sa gratuite, controle les doublons puis soumets au maximum 10 sources aujourd'hui. Termine par un resume en francais des sources proposees ; si rien n'est solide, reponds exactement [SILENT]."

# Job 2 : maintenance quotidienne, chaque nuit a 3h00.
create_job \
    "OpenINT - Maintenance quotidienne" \
    "0 3 * * *" \
    "osint-catalog-maintenance" \
    "#osint-maintenance" \
    "Liste les sources indisponibles et les changements recents du catalogue OpenINT Hub, investigue les cas les plus importants en testant les URLs et en cherchant la nouvelle adresse ou un remplacement, signale les sources cassees avec des preuves et propose les corrections utiles. Termine par un rapport court en francais ; s'il n'y a rien de significatif, reponds exactement [SILENT]."

# Job 3 : enrichissement hebdomadaire, le mercredi a 18h00.
create_job \
    "OpenINT - Enrichissement hebdo" \
    "0 18 * * 3" \
    "osint-source-enrichment" \
    "#osint" \
    "Liste les sources non verifiees du catalogue OpenINT Hub, selectionne jusqu'a 10 fiches incompletes, complete chaque fiche (description, documentation, tags, licence, offre gratuite, auto-hebergement, difficulte, confidentialite) uniquement avec des informations verifiees, sans jamais rien inventer. Termine par un resume en francais des enrichissements proposes ; s'il n'y a rien a completer, reponds exactement [SILENT]."

# Job 4 : rapport hebdomadaire, le dimanche a 18h00.
create_job \
    "OpenINT - Rapport hebdomadaire" \
    "0 18 * * 0" \
    "osint-resource-advisor" \
    "#osint-weekly" \
    "Prepare le rapport hebdomadaire du catalogue OpenINT Hub : les 10 sources les plus utiles pour un analyste debutant, avec pour chacune le statut de verification et les limites connues, puis les sources ajoutees cette semaine. Reponds uniquement a partir du catalogue, sans investigation externe. Termine par un resume en francais."

# Job 5 : audit mensuel, le 1er du mois a 9h00.
create_job \
    "OpenINT - Audit mensuel" \
    "0 9 1 * *" \
    "osint-catalog-maintenance" \
    "#osint-maintenance" \
    "Audite le catalogue OpenINT Hub : statistiques globales, sources cassees persistantes, plus anciennes sources non verifiees, categories sous-alimentees. Identifie les 5 actions de maintenance les plus prioritaires et propose-les avec des preuves. Termine par un rapport d'audit en francais."

echo ""
if [ "$DRY_RUN" -eq 1 ]; then
    echo "Mode dry-run : aucun job n'a ete cree."
else
    echo "Installation terminee."
fi
echo "Rappel : la gateway Hermes doit etre activee pour que les jobs s'executent."
