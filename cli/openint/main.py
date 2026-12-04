"""openint - OpenINT Hub command line interface.

Every command talks to the REST API (``/api/v1``) of an OpenINT Hub instance
over HTTP(S) with a personal API token. ``README.md`` is the user
documentation: module docstrings and comments are English, the help texts
(Typer docstrings of the commands) are French like the rest of the output.
"""

from __future__ import annotations

import enum
import os
import sys
import uuid
from dataclasses import dataclass
from email.message import Message
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.table import Table
from rich.text import Text
from typer.core import TyperGroup

from openint import __version__
from openint.client import ApiClient
from openint.config import (
    Config,
    check_token_format,
    config_path,
    init_file,
    mask_token,
    normalize_url,
    resolve,
    set_value,
)
from openint.output import EXIT_AUTH, CliError, State
from openint.render import (
    categories_tree,
    duplicate_hint,
    health_report,
    search_results,
    source_card,
    source_list,
    stats_dashboard,
    submissions_table,
)

MAX_PER_PAGE = 100
MAX_PAGES = 1000  # safety net for --all

_SOURCE_LABELS = {
    "flag": "option --url / --token",
    "env": "variable d'environnement",
    "file": "fichier de configuration",
}

PageOption = Annotated[int, typer.Option("--page", min=1, help="Numéro de la page.")]
PerPageOption = Annotated[
    int, typer.Option("--per-page", min=1, max=MAX_PER_PAGE, help="Éléments par page.")
]
SourceIdArgument = Annotated[str, typer.Argument(help="Identifiant (UUID) de la source.")]


class RootGroup(TyperGroup):
    """Root command: reports ``CliError`` and keeps the exit codes meaningful.

    The parser exits with 2 on a usage error, but 2 is reserved here for
    authentication problems, so parser exits are remapped to 1. Commands must
    raise ``CliError`` (through ``State.fail``) and never use ``typer.Exit(2)``.
    """

    def parse_args(self, ctx: typer.Context, args: list[str]) -> list[str]:
        # Typer answers "no arguments" with the help page but exits like a
        # usage error (2, remapped to 1 below): the help is the answer, not an
        # error, so it exits with 0.
        if not args and self.no_args_is_help and not ctx.resilient_parsing:
            ctx.get_help()  # prints the help page
            raise typer.Exit()
        return super().parse_args(ctx, args)

    def main(self, *args: Any, **kwargs: Any) -> Any:
        try:
            return super().main(*args, **kwargs)
        except CliError as exc:
            exc.report()
            raise SystemExit(exc.exit_code) from None
        except SystemExit as exc:
            raise SystemExit(1 if exc.code == 2 else exc.code) from None


@dataclass(frozen=True)
class Root:
    """What the root callback leaves in ``ctx.obj`` for the commands."""

    state: State
    config: Config
    insecure: bool = False

    def client(self) -> ApiClient:
        return ApiClient(self.state, self.config, insecure=self.insecure)


class SortField(enum.StrEnum):
    NAME = "name"
    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"
    POPULARITY_SCORE = "popularity_score"
    LAST_VERIFIED_AT = "last_verified_at"
    MAINTENANCE_STATUS = "maintenance_status"


class Direction(enum.StrEnum):
    ASC = "asc"
    DESC = "desc"


class ExportFormat(enum.StrEnum):
    JSON = "json"
    YAML = "yaml"
    MARKDOWN = "markdown"


class SubmissionFilter(enum.StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_INFO = "needs_info"
    ALL = "all"


class ConfigKey(enum.StrEnum):
    URL = "url"
    TOKEN = "token"


app = typer.Typer(
    cls=RootGroup,
    context_settings={"help_option_names": ["-h", "--help"]},
    invoke_without_command=True,  # --version and the no-command cases need the callback
    no_args_is_help=True,
    help="CLI d'OpenINT Hub : catalogue de ressources OSINT auto-hébergé.",
    epilog=(
        "Les options globales se placent avant la commande, par exemple : "
        "openint --json list --free"
    ),
)
config_app = typer.Typer(
    cls=RootGroup, help="Configuration du CLI (fichier, token).", no_args_is_help=True
)
app.add_typer(config_app, name="config")


@app.callback()
def main(
    ctx: typer.Context,
    json_mode: Annotated[
        bool,
        typer.Option(
            "--json",
            help="Sortie JSON (lisible par une machine) sur la sortie standard ; "
            "les erreurs aussi.",
        ),
    ] = False,
    url: Annotated[
        str | None,
        typer.Option(
            "--url",
            help="URL du serveur ; sinon OPENINT_URL ou le fichier de configuration.",
        ),
    ] = None,
    token: Annotated[
        str | None,
        typer.Option(
            "--token",
            help="Token API personnel ; sinon OPENINT_TOKEN ou le fichier de configuration. "
            "Attention : visible dans la liste des processus.",
        ),
    ] = None,
    no_color: Annotated[
        bool, typer.Option("--no-color", help="Désactive les couleurs (idem NO_COLOR=1).")
    ] = False,
    insecure: Annotated[
        bool,
        typer.Option(
            "--insecure",
            help="Ne vérifie pas le certificat TLS du serveur (déconseillé).",
        ),
    ] = False,
    version: Annotated[
        bool, typer.Option("--version", help="Affiche la version et quitte.")
    ] = False,
) -> None:
    """Options globales, à placer avant la commande."""
    if no_color:
        os.environ["NO_COLOR"] = "1"
    state = State.create(json_mode=json_mode, no_color=no_color)
    if version:
        state.emit(
            {"name": "openint", "version": __version__},
            lambda: typer.echo(f"openint {__version__}"),
        )
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        # Global flags (or nothing) but no command: the help page is the
        # answer and exits with 0; scripts get a JSON usage error instead.
        if not json_mode:
            ctx.get_help()
            raise typer.Exit()
        state.fail(
            "Commande manquante ; `openint --help` les liste.",
            code="usage",
            message_en="Missing command; 'openint --help' lists them.",
        )
    config = resolve(url_flag=url, token_flag=token, path=config_path(), state=state)
    ctx.obj = Root(state=state, config=config, insecure=insecure)
    if insecure:
        typer.echo(
            "Avertissement : vérification du certificat TLS désactivée (--insecure).", err=True
        )


def _root(ctx: typer.Context) -> Root:
    return ctx.obj


def _source_uuid(value: str, state: State) -> str:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        state.fail(
            "Identifiant de source invalide : UUID attendu "
            f"(ex. 3f2a9c1e-7b2d-4e8a-9c1f-2d5b8e4a7c90), reçu {value!r}",
            code="invalid_id",
            message_en=f"Invalid source id: expected a UUID, got {value!r}",
        )


@app.command()
def search(
    ctx: typer.Context,
    query: Annotated[
        str,
        typer.Argument(
            help="Texte à rechercher dans le nom et la description (2 caractères minimum)."
        ),
    ],
    limit: Annotated[
        int, typer.Option("--limit", min=1, max=MAX_PER_PAGE, help="Nombre maximum de sources.")
    ] = 20,
) -> None:
    """Recherche des sources par texte libre, les plus pertinentes d'abord."""
    root = _root(ctx)
    with root.client().require_token() as client:
        data = client.get("/search", params={"q": query, "limit": limit})
    root.state.emit(data, lambda: search_results(root.state.console, data))


@app.command("list")
def list_sources(
    ctx: typer.Context,
    free: Annotated[
        bool, typer.Option("--free", help="Sources gratuites (pricing_model=free).")
    ] = False,
    open_source: Annotated[
        bool, typer.Option("--open-source", help="Sources open source.")
    ] = False,
    self_hostable: Annotated[
        bool, typer.Option("--self-hostable", help="Sources auto-hébergeables.")
    ] = False,
    category: Annotated[
        str | None,
        typer.Option("--category", help="Slug de catégorie (inclut ses descendantes)."),
    ] = None,
    tag: Annotated[str | None, typer.Option("--tag", help="Slug de tag.")] = None,
    status: Annotated[
        str | None,
        typer.Option(
            "--status",
            help="Statut de disponibilité : active, degraded, temporarily_unavailable, "
            "manual_check_required, restricted ou unknown.",
        ),
    ] = None,
    verification_status: Annotated[
        str | None,
        typer.Option("--verification-status", help="verified, unverified, pending ou failed."),
    ] = None,
    include_paid: Annotated[
        bool,
        typer.Option(
            "--include-paid", help="Inclut les sources uniquement payantes (masquées sinon)."
        ),
    ] = False,
    sort: Annotated[SortField, typer.Option("--sort", help="Tri.")] = SortField.NAME,
    direction: Annotated[Direction, typer.Option("--dir", help="Sens du tri.")] = Direction.ASC,
    page: PageOption = 1,
    per_page: PerPageOption = 25,
    all_pages: Annotated[
        bool, typer.Option("--all", help="Parcourt toutes les pages (ignore --page).")
    ] = False,
) -> None:
    """Liste les sources du catalogue."""
    root = _root(ctx)
    if all_pages and page != 1:
        root.state.fail(
            "--all et --page ne peuvent pas être combinés.",
            code="usage",
            message_en="--all and --page cannot be combined.",
        )
    filters: dict[str, Any] = {"sort": sort.value, "dir": direction.value}
    if free:
        filters["pricing_model"] = "free"
    if open_source:
        filters["open_source"] = True
    if self_hostable:
        filters["self_hostable"] = True
    if include_paid:
        filters["include_paid"] = True
    if category:
        filters["category_slug"] = category
    if tag:
        filters["tag"] = tag
    if status:
        filters["availability_status"] = status
    if verification_status:
        filters["verification_status"] = verification_status
    with root.client().require_token() as client:
        if all_pages:
            data = _all_pages(client, filters)
        else:
            data = client.get("/sources", params={**filters, "page": page, "per_page": per_page})
    root.state.emit(data, lambda: source_list(root.state.console, data, paginated=not all_pages))


def _all_pages(client: ApiClient, filters: dict[str, Any]) -> dict[str, Any]:
    """Fetches every page of ``/sources`` with the maximum page size."""
    items: list[dict[str, Any]] = []
    total: Any = None
    number = 1
    while number <= MAX_PAGES:
        data = client.get("/sources", params={**filters, "page": number, "per_page": MAX_PER_PAGE})
        batch = data.get("items") or []
        items.extend(batch)
        total = data.get("total")
        if len(batch) < MAX_PER_PAGE or not isinstance(total, int) or len(items) >= total:
            break
        number += 1
    return {"items": items, "total": total if isinstance(total, int) else len(items)}


@app.command()
def show(ctx: typer.Context, source_id: SourceIdArgument) -> None:
    """Affiche la fiche détaillée d'une source."""
    root = _root(ctx)
    source_id = _source_uuid(source_id, root.state)
    with root.client().require_token() as client:
        data = client.get(f"/sources/{source_id}")
    root.state.emit(data, lambda: source_card(root.state.console, data))


@app.command()
def verify(ctx: typer.Context, source_id: SourceIdArgument) -> None:
    """Met une vérification de la source en file d'attente (traitée par le worker)."""
    root = _root(ctx)
    source_id = _source_uuid(source_id, root.state)
    with root.client().require_token() as client:
        data = client.post(f"/sources/{source_id}/verify")

    def render() -> None:
        console = root.state.console
        job = data.get("job_id")
        console.print(
            f"Vérification mise en file d'attente pour la source {source_id} (tâche {job})."
        )
        console.print(
            "Le worker la traite en arrière-plan ; `openint show` affichera le résultat.",
            style="dim",
        )

    root.state.emit(data, render)


@app.command()
def add(
    ctx: typer.Context,
    url: Annotated[str, typer.Argument(help="URL de la source à proposer.")],
    name: Annotated[str | None, typer.Option("--name", help="Nom de la source.")] = None,
    category: Annotated[
        str | None, typer.Option("--category", help="Slug de la catégorie.")
    ] = None,
    tag: Annotated[
        list[str] | None, typer.Option("--tag", help="Slug de tag (répétable).")
    ] = None,
    notes: Annotated[
        str | None, typer.Option("--notes", help="Note pour la modération.")
    ] = None,
) -> None:
    """Propose une nouvelle source : soumission relue par un modérateur."""
    root = _root(ctx)
    payload: dict[str, Any] = {"url": url}
    if name:
        payload["name"] = name
    if category:
        payload["category_slug"] = category
    if tag:
        payload["tags"] = tag
    if notes:
        payload["notes"] = notes
    with root.client().require_token() as client:
        data = client.post("/submissions", json=payload)

    def render() -> None:
        console = root.state.console
        console.print(f"Soumission créée : {data.get('id')}")
        console.print(f"Statut : {data.get('status')}")
        hint = duplicate_hint(data)
        if hint:
            console.print(Text(f"Attention : doublon probable ({hint}).", style="yellow"))

    root.state.emit(data, render)


@app.command()
def export(
    ctx: typer.Context,
    format: Annotated[
        ExportFormat, typer.Option("--format", "-f", help="Format de l'export.")
    ] = ExportFormat.JSON,
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            help="Fichier de destination ; par défaut la sortie standard "
            "(obligatoire pour markdown, une archive zip).",
        ),
    ] = None,
) -> None:
    """Exporte le catalogue (json, yaml ou archive markdown)."""
    root = _root(ctx)
    if format is ExportFormat.MARKDOWN and output is None:
        root.state.fail(
            "L'export markdown est une archive zip : indiquez un fichier avec --output.",
            code="usage",
            message_en="The markdown export is a zip archive: pass --output FILE.",
        )
    written = 0
    with (
        root.client().require_token() as client,
        client.stream("GET", "/export", params={"format": format.value}) as response,
    ):
        if output is None:
            for chunk in response.iter_bytes():
                sys.stdout.buffer.write(chunk)
            sys.stdout.buffer.flush()
            return
        target = _export_target(output, format, response.headers.get("content-disposition"))
        try:
            with target.open("wb") as handle:
                for chunk in response.iter_bytes():
                    handle.write(chunk)
                    written += len(chunk)
        except OSError as exc:
            root.state.fail(
                f"Impossible d'écrire {target} : {exc}",
                code="output",
                message_en=f"Cannot write {target}: {exc}",
            )
    report = {"format": format.value, "written": str(target), "bytes": written}

    def render() -> None:
        root.state.console.print(
            f"Export {format.value} écrit dans {target} ({written} octets)."
        )

    root.state.emit(report, render)


def _export_target(output: Path, format: ExportFormat, disposition: str | None) -> Path:
    """An existing directory gets the server's file name (or a default one)."""
    path = output.expanduser()
    if not path.is_dir():
        return path
    default = "openint-export.zip"
    name = _disposition_filename(disposition) or (
        default if format is ExportFormat.MARKDOWN else f"openint-export.{format.value}"
    )
    return path / name


def _disposition_filename(disposition: str | None) -> str | None:
    """``attachment; filename="x.zip"`` -> ``x.zip`` (path components dropped)."""
    if not disposition:
        return None
    message = Message()
    message["content-disposition"] = disposition
    name = message.get_filename()
    return Path(str(name)).name if name else None


@app.command()
def submissions(
    ctx: typer.Context,
    status: Annotated[
        SubmissionFilter, typer.Option("--status", help="Filtre par statut ; all pour tout.")
    ] = SubmissionFilter.PENDING,
    page: PageOption = 1,
    per_page: PerPageOption = 25,
) -> None:
    """Liste les soumissions de sources (en attente par défaut)."""
    root = _root(ctx)
    params: dict[str, Any] = {"page": page, "per_page": per_page}
    if status is not SubmissionFilter.ALL:
        params["status"] = status.value
    with root.client().require_token() as client:
        data = client.get("/submissions", params=params)
    root.state.emit(data, lambda: submissions_table(root.state.console, data))


@app.command()
def stats(ctx: typer.Context) -> None:
    """Affiche les chiffres du catalogue."""
    root = _root(ctx)
    with root.client().require_token() as client:
        data = client.get("/stats")
    root.state.emit(data, lambda: stats_dashboard(root.state.console, data))


@app.command()
def categories(ctx: typer.Context) -> None:
    """Affiche l'arbre des catégories avec leur nombre de sources."""
    root = _root(ctx)
    with root.client().require_token() as client:
        data = client.get("/categories/tree")
    root.state.emit(data, lambda: categories_tree(root.state.console, data or []))


@app.command()
def health(ctx: typer.Context) -> None:
    """Vérifie que l'API répond, affiche sa version et contrôle le token."""
    root = _root(ctx)
    failure: CliError | None = None
    with root.client() as client:
        data = client.get("/health") or {}
        if not client.has_token:
            failure = CliError(
                root.state,
                "Aucun token API configuré : créez-en un dans l'interface (Paramètres > API "
                "tokens) puis `openint config set token ...`",
                code="missing_token",
                exit_code=EXIT_AUTH,
                message_en=(
                    "No API token configured: create one in the web UI (Settings > API tokens), "
                    "then run 'openint config set token ...'"
                ),
            )
        else:
            try:
                client.get("/sources", params={"per_page": 1})
            except CliError as exc:
                if exc.exit_code != EXIT_AUTH:
                    raise
                failure = exc
    auth: dict[str, Any] = {"ok": failure is None}
    if failure is not None:
        auth.update(error=failure.code, message=failure.message_en)
    report = {
        "status": data.get("status"),
        "version": data.get("version"),
        "url": client.base_url,
        "auth": auth,
    }
    if failure is not None:
        if not root.state.json_mode:
            health_report(root.state.console, report, failure.message)
        raise failure
    root.state.emit(report, lambda: health_report(root.state.console, report))


@config_app.command("init")
def config_init(
    ctx: typer.Context,
    url: Annotated[str | None, typer.Option("--url", help="URL du serveur.")] = None,
    token: Annotated[str | None, typer.Option("--token", help="Token API personnel.")] = None,
    force: Annotated[
        bool, typer.Option("--force", help="Remplace le fichier existant.")
    ] = False,
) -> None:
    """Crée le fichier de configuration (lisible par vous seul)."""
    root = _root(ctx)
    values: dict[str, str] = {}
    if url:
        values["url"] = normalize_url(url, root.state)
    if token:
        check_token_format(token, root.state)
        values["token"] = token
    path = root.config.path
    init_file(path, values, force=force, state=root.state)
    report = {
        "path": str(path),
        "url": values.get("url"),
        "token": mask_token(values.get("token")),
    }
    root.state.emit(
        report,
        lambda: root.state.console.print(f"Fichier de configuration créé : {path}"),
    )


@config_app.command("set")
def config_set(
    ctx: typer.Context,
    key: Annotated[ConfigKey, typer.Argument(help="Clé à modifier : url ou token.")],
    value: Annotated[str, typer.Argument(help="Nouvelle valeur.")],
) -> None:
    """Enregistre une valeur dans le fichier de configuration."""
    root = _root(ctx)
    if key is ConfigKey.URL:
        value = normalize_url(value, root.state)
        shown = value
    else:
        check_token_format(value, root.state)
        shown = mask_token(value)
    path = root.config.path
    set_value(path, key.value, value, root.state)
    message = f"{key.value} enregistré dans {path}"
    if key is ConfigKey.TOKEN:
        message += f" ({shown})"
    report = {"path": str(path), "key": key.value, "value": shown}
    root.state.emit(report, lambda: root.state.console.print(message))


@config_app.command("show")
def config_show(ctx: typer.Context) -> None:
    """Affiche la configuration résolue (le token est masqué)."""
    root = _root(ctx)
    config = root.config
    shown_token = mask_token(config.token) or None

    def render() -> None:
        grid = Table.grid(padding=(0, 2))

        def line(label: str, value: str, *, dim: bool = False) -> None:
            grid.add_row(Text(label, style="dim"), Text(value, style="dim" if dim else ""))

        line("url", config.url or "(non défini)")
        if config.url_source:
            line("", f"source : {_SOURCE_LABELS[config.url_source]}", dim=True)
        line("token", shown_token or "(non défini)")
        if config.token_source:
            line("", f"source : {_SOURCE_LABELS[config.token_source]}", dim=True)
        state = "présent" if config.path.is_file() else "absent"
        line("fichier", f"{config.path} ({state})")
        root.state.console.print(Text("Configuration d'openint", style="bold"))
        root.state.console.print(grid)

    report = {
        "path": str(config.path),
        "file_exists": config.path.is_file(),
        "url": config.url,
        "url_source": config.url_source,
        "token": shown_token,
        "token_source": config.token_source,
    }
    root.state.emit(report, render)


if __name__ == "__main__":
    app()
