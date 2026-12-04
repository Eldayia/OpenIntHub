"""Human views: rich tables, cards and trees, with French labels.

Everything here is built from ``Text`` objects and plain values; user data
(names, descriptions) must never be parsed as markup.
"""

from __future__ import annotations

from typing import Any

from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text
from rich.tree import Tree

AVAILABILITY = {
    "active": "actif",
    "degraded": "dégradé",
    "temporarily_unavailable": "indisponible",
    "manual_check_required": "contrôle requis",
    "restricted": "restreint",
    "unknown": "inconnu",
}
VERIFICATION = {
    "verified": "vérifié",
    "unverified": "non vérifié",
    "pending": "en attente",
    "failed": "échec",
}
PRICING = {
    "free": "gratuit",
    "free_account": "gratuit sur compte",
    "freemium": "freemium",
    "paid": "payant",
    "unknown": "tarif inconnu",
}
PRICING_STATUS = {
    "free_confirmed": "gratuit confirmé",
    "free_tier_changed": "offre gratuite modifiée",
    "paid_only": "payant uniquement",
    "unknown": "inconnu",
}
MAINTENANCE = {
    "maintained": "maintenue",
    "stale": "en sommeil",
    "abandoned": "abandonnée",
    "archived": "archivée",
    "unknown": "inconnue",
}
DIFFICULTY = {
    "beginner": "débutant",
    "intermediate": "intermédiaire",
    "advanced": "avancé",
    "unknown": "inconnue",
}
CONFIDENCE = {"high": "élevée", "medium": "moyenne", "low": "faible"}
SOURCE_TYPES = {
    "web_tool": "outil web",
    "cli": "CLI",
    "desktop": "application bureau",
    "mobile_app": "application mobile",
    "browser_extension": "extension navigateur",
    "self_hostable": "auto-hébergeable",
    "api": "API",
    "dataset": "jeu de données",
    "documentation": "documentation",
    "learning": "apprentissage",
    "other": "autre",
}
ORIGINS = {
    "manual": "manuel",
    "seed": "import initial",
    "import": "import",
    "hermes": "Hermes",
    "extension": "extension",
}
SUBMISSION_STATUS = {
    "pending": "en attente",
    "approved": "approuvée",
    "rejected": "rejetée",
    "needs_info": "informations requises",
}

_AVAILABILITY_STYLE = {
    "active": "green",
    "degraded": "yellow",
    "temporarily_unavailable": "red",
    "manual_check_required": "red",
    "restricted": "yellow",
}
_VERIFICATION_STYLE = {"verified": "green", "pending": "yellow", "failed": "red"}
_SUBMISSION_STYLE = {
    "pending": "yellow",
    "approved": "green",
    "rejected": "red",
    "needs_info": "cyan",
}


def _label(labels: dict[str, str], value: Any) -> str:
    """French label for an API enum value; unknown values are shown as-is."""
    key = str(value or "")
    return labels.get(key, key)


def _join(values: Any, separator: str = ", ") -> str:
    return separator.join(str(value) for value in (values or []))


def fmt_dt(value: Any) -> str:
    """``2026-11-30T10:00:00Z`` -> ``2026-11-30 10:00 UTC``; anything else as-is."""
    if not value:
        return ""
    text = str(value).replace("T", " ").split(".")[0]
    offset = ""
    if text.endswith("Z"):
        text, offset = text[:-1], " UTC"
    elif text.endswith("+00:00"):
        text, offset = text[:-6], " UTC"
    if text.endswith(":00"):
        text = text[:-3]
    return text + offset


def status_chips(item: dict[str, Any]) -> Text:
    """Availability, verification and pricing as text chips."""
    if item.get("is_archived"):
        return Text("archivée", style="dim")
    availability = str(item.get("availability_status") or "")
    verification = str(item.get("verification_status") or "")
    pricing = str(item.get("pricing_model") or "")
    return Text.assemble(
        (_label(AVAILABILITY, availability), _AVAILABILITY_STYLE.get(availability, "dim")),
        " · ",
        (_label(VERIFICATION, verification), _VERIFICATION_STYLE.get(verification, "dim")),
        " · ",
        _label(PRICING, pricing),
    )


def sources_table(console: Console, items: list[dict[str, Any]]) -> None:
    table = Table(box=box.SIMPLE, header_style="bold", pad_edge=False)
    table.add_column("ID", style="dim", no_wrap=True)
    table.add_column("Nom", style="bold")
    table.add_column("Catégories")
    table.add_column("Statut", no_wrap=True)
    table.add_column("URL", overflow="fold")
    for item in items:
        categories = _join(category.get("name", "") for category in item.get("categories") or [])
        table.add_row(
            Text(str(item.get("id", ""))),
            Text(str(item.get("name", "")), style="bold"),
            Text(categories),
            status_chips(item),
            Text(str(item.get("homepage_url", ""))),
        )
    console.print(table)


def source_list(console: Console, data: dict[str, Any], *, paginated: bool) -> None:
    items = data.get("items") or []
    if not items:
        console.print("Aucune source.")
        return
    sources_table(console, items)
    total = data.get("total", len(items))
    if paginated and data.get("per_page"):
        pages = -(-int(total) // int(data["per_page"]))
        console.print(f"{total} sources (page {data.get('page', 1)}/{pages})", style="dim")
    else:
        console.print(f"{total} sources", style="dim")


def search_results(console: Console, data: dict[str, Any]) -> None:
    sources = data.get("sources") or []
    console.print(Text(f"{len(sources)} source(s) pour « {data.get('query', '')} »", style="bold"))
    if sources:
        sources_table(console, sources)
    categories = _join(category.get("name", "") for category in data.get("categories") or [])
    tags = _join(tag.get("name", "") for tag in data.get("tags") or [])
    if categories:
        console.print(f"Catégories : {categories}", style="dim")
    if tags:
        console.print(f"Tags : {tags}", style="dim")


def source_card(console: Console, source: dict[str, Any]) -> None:
    title = Text(str(source.get("name", "")), style="bold")
    if source.get("is_archived"):
        title.append("  (archivée)", style="dim")
    console.print(title)
    grid = Table.grid(padding=(0, 2))

    def row(label: str, value: Any) -> None:
        if value not in (None, "", []):
            grid.add_row(Text(label, style="dim"), Text(str(value)))

    row("Identifiant", source.get("id"))
    row("Slug", source.get("slug"))
    row("Type", _label(SOURCE_TYPES, source.get("source_type")))
    row("URL", source.get("homepage_url"))
    row("Documentation", source.get("documentation_url"))
    row("Dépôt", source.get("repository_url"))
    row("Tarification", source.get("pricing_url"))
    row("API", source.get("api_documentation_url"))
    row("Éditeur", source.get("publisher"))
    row("Licence", source.get("license"))
    pricing = _label(PRICING, source.get("pricing_model"))
    limits = source.get("free_tier_limits") or source.get("free_access_details")
    row("Tarif", f"{pricing} ({limits})" if limits else pricing)
    flags = [
        label
        for key, label in (
            ("open_source", "open source"),
            ("self_hostable", "auto-hébergeable"),
            ("api_available", "API"),
            ("free_api_available", "API gratuite"),
            ("account_required", "compte requis"),
        )
        if source.get(key)
    ]
    row("Propriétés", _join(flags))
    row("Plateformes", _join(source.get("supported_platforms")))
    row("Langues", _join(source.get("supported_languages")))
    row("Couverture géographique", source.get("geographical_coverage"))
    row("Difficulté", _label(DIFFICULTY, source.get("difficulty_level")))
    row(
        "Statuts",
        "disponibilité : {} · maintenance : {} · vérification : {} · prix : {}".format(
            _label(AVAILABILITY, source.get("availability_status")),
            _label(MAINTENANCE, source.get("maintenance_status")),
            _label(VERIFICATION, source.get("verification_status")),
            _label(PRICING_STATUS, source.get("pricing_status")),
        ),
    )
    row("Dernière vérification", fmt_dt(source.get("last_verified_at")))
    row("Dernier contrôle HTTP", fmt_dt(source.get("last_http_check_at")))
    row("Dernière activité du dépôt", fmt_dt(source.get("last_repository_activity_at")))
    row("Popularité", source.get("popularity_score"))
    row("Origine", _label(ORIGINS, source.get("discovery_origin")))
    row("Confiance", _label(CONFIDENCE, source.get("confidence_level")))
    row("Créée le", fmt_dt(source.get("created_at")))
    row("Mise à jour", fmt_dt(source.get("updated_at")))
    row(
        "Catégories",
        _join(category.get("name", "") for category in source.get("categories") or []),
    )
    row("Tags", _join(tag.get("name", "") for tag in source.get("tags") or []))
    row("Cas d'usage", _join(source.get("use_cases"), "; "))
    console.print(grid)
    for title, key in (
        ("Description", "description"),
        ("Description détaillée", "detailed_description"),
        ("Instructions d'utilisation", "usage_instructions"),
        ("Limitations", "limitations"),
        ("Confidentialité", "privacy_notes"),
        ("Notes légales", "legal_notes"),
    ):
        value = source.get(key)
        if value:
            console.print()
            console.print(Text(title, style="bold"))
            console.print(Text(str(value)))


def submissions_table(console: Console, data: dict[str, Any]) -> None:
    items = data.get("items") or []
    if not items:
        console.print("Aucune soumission.")
        return
    table = Table(box=box.SIMPLE, header_style="bold", pad_edge=False)
    table.add_column("ID", style="dim", no_wrap=True)
    table.add_column("Créée le", no_wrap=True)
    table.add_column("Statut", no_wrap=True)
    table.add_column("Nom")
    table.add_column("URL", overflow="fold")
    table.add_column("Origine")
    for item in items:
        status = str(item.get("status") or "")
        table.add_row(
            Text(str(item.get("id", ""))),
            Text(fmt_dt(item.get("created_at"))),
            Text(_label(SUBMISSION_STATUS, status), style=_SUBMISSION_STYLE.get(status, "")),
            Text(str(item.get("name") or "-")),
            Text(str(item.get("url", ""))),
            Text(_label(ORIGINS, item.get("submitted_by"))),
        )
    console.print(table)
    console.print(f"{data.get('total', len(items))} soumission(s)", style="dim")


def duplicate_hint(submission: dict[str, Any]) -> str:
    """Tolerant detection of a duplicate flag, wherever the API puts it."""
    candidates = [submission, submission.get("payload")]
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        for key in ("duplicate_of", "duplicate_source_id", "duplicate_source"):
            if candidate.get(key):
                return f"cette URL ressemble à la source {candidate[key]}"
        for key in ("duplicate", "is_duplicate", "possible_duplicate"):
            if candidate.get(key) is True:
                return "signalée comme doublon probable"
    reason = str(submission.get("rejection_reason") or "")
    lowered = reason.lower()
    if "duplicat" in lowered or "doublon" in lowered:
        return reason
    return ""


def stats_dashboard(console: Console, data: dict[str, Any]) -> None:
    totals = data.get("totals")
    if not isinstance(totals, dict):
        # Tolerate a flat payload: counts at the top level.
        totals = {key: value for key, value in data.items() if isinstance(value, int)}
    rows = [
        ("Sources", "sources"),
        ("Catégories", "categories"),
        ("Gratuites", "free"),
        ("Open source", "open_source"),
        ("Ajoutées (30 jours)", "recent"),
        ("Vérifiées", "verified"),
        ("Indisponibles", "unavailable"),
        ("Tarif inconnu", "pricing_unknown"),
        ("Soumissions en attente", "pending_submissions"),
    ]
    table = Table(box=box.SIMPLE, header_style="bold", pad_edge=False, show_header=False)
    table.add_column("Indicateur", style="dim")
    table.add_column("Valeur", justify="right", style="bold")
    for label, key in rows:
        table.add_row(Text(label), Text(str(totals.get(key, "-"))))
    if "favorites_count" in data:
        table.add_row(Text("Favoris"), Text(str(data["favorites_count"])))
    console.print(table)
    if data.get("generated_at"):
        console.print(f"Chiffres générés le {fmt_dt(data['generated_at'])}", style="dim")
    upcoming = data.get("upcoming_verifications") or []
    if upcoming:
        console.print()
        console.print(Text("Prochaines vérifications", style="bold"))
        jobs = Table(box=box.SIMPLE, header_style="bold", pad_edge=False)
        jobs.add_column("Tâche")
        jobs.add_column("Planification")
        jobs.add_column("Prochaine exécution")
        for job in upcoming:
            jobs.add_row(
                Text(str(job.get("job_type", ""))),
                Text(str(job.get("schedule_cron", ""))),
                Text(fmt_dt(job.get("next_run_at"))),
            )
        console.print(jobs)
    changes = data.get("recent_changes") or []
    if changes:
        console.print()
        console.print(Text("Derniers changements", style="bold"))
        log = Table(box=box.SIMPLE, header_style="bold", pad_edge=False)
        log.add_column("Date", no_wrap=True)
        log.add_column("Action")
        log.add_column("Entité")
        log.add_column("Par")
        for entry in changes:
            parts = (entry.get("entity_type"), entry.get("entity_id"))
            entity = " ".join(str(part) for part in parts if part)
            log.add_row(
                Text(fmt_dt(entry.get("created_at"))),
                Text(str(entry.get("action", ""))),
                Text(entity),
                Text(str(entry.get("user_email") or "-")),
            )
        console.print(log)


def categories_tree(console: Console, nodes: list[dict[str, Any]]) -> None:
    def add(parent: Tree, children: list[dict[str, Any]]) -> None:
        for node in children:
            label = Text(str(node.get("name") or node.get("slug") or "?"))
            if node.get("slug"):
                label.append(f" ({node['slug']})", style="dim")
            if "source_count" in node:
                label.append(f" · {node['source_count']}", style="bold cyan")
            if node.get("is_archived"):
                label.append(" (archivée)", style="dim strike")
            add(parent.add(label), node.get("children") or [])

    tree = Tree(Text("Catégories", style="bold"), guide_style="dim")
    add(tree, nodes)
    console.print(tree)


def health_report(console: Console, report: dict[str, Any], detail_fr: str = "") -> None:
    console.print(
        f"API : {report.get('status')} (version {report.get('version')}) - {report['url']}"
    )
    if report["auth"]["ok"]:
        console.print("Authentification : token valide", style="green")
    else:
        console.print(Text(f"Authentification : {detail_fr}", style="red"))
