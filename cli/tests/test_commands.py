"""Every command against the mocked API: request, human output, --json shape, exit code."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx
from typer.testing import CliRunner

from openint.main import app
from samples import (
    API,
    BASE,
    EMPTY_PAGE,
    HEALTH,
    JOB_ID,
    PAGE,
    SEARCH,
    SOURCE_ID,
    SOURCE_READ,
    STATS,
    SUBMISSION,
    SUBMISSION_ID,
    TOKEN,
    TREE,
    VERIFIED,
)

NOT_FOUND = {"detail": "Source not found", "code": "source_not_found"}


def last_params(route: respx.Route) -> dict[str, str]:
    return dict(route.calls.last.request.url.params)


# ---------------------------------------------------------------- health


def test_health_ok_reports_api_version_and_valid_token(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.get(f"{API}/health").mock(return_value=httpx.Response(200, json=HEALTH))
    sources = api.get(f"{API}/sources").mock(return_value=httpx.Response(200, json=PAGE))
    result = runner.invoke(app, ["health"])
    assert result.exit_code == 0, result.output
    assert "ok" in result.stdout and "0.1.0" in result.stdout and "token valide" in result.stdout
    assert last_params(sources) == {"per_page": "1"}
    result = runner.invoke(app, ["--json", "health"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {
        "status": "ok",
        "version": "0.1.0",
        "url": API,
        "auth": {"ok": True},
    }


def test_health_without_token_exits_2(
    runner: CliRunner, api: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENINT_URL", BASE)
    sources = api.get(f"{API}/sources").mock(return_value=httpx.Response(200, json=PAGE))
    api.get(f"{API}/health").mock(return_value=httpx.Response(200, json=HEALTH))
    result = runner.invoke(app, ["health"])
    assert result.exit_code == 2
    assert "ok" in result.stdout  # the API status is still reported
    assert "Aucun token API configuré" in result.stderr
    assert not sources.called
    result = runner.invoke(app, ["--json", "health"])
    assert result.exit_code == 2
    assert json.loads(result.stdout)["error"]["code"] == "missing_token"
    assert result.stderr == ""


def test_health_with_bad_token_exits_2(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.get(f"{API}/health").mock(return_value=httpx.Response(200, json=HEALTH))
    api.get(f"{API}/sources").mock(
        return_value=httpx.Response(
            401, json={"detail": "API token has expired", "code": "token_expired"}
        )
    )
    result = runner.invoke(app, ["health"])
    assert result.exit_code == 2
    assert "0.1.0" in result.stdout
    assert "Authentification refusée (401)" in result.stderr
    result = runner.invoke(app, ["--json", "health"])
    assert result.exit_code == 2
    assert json.loads(result.stdout) == {
        "error": {
            "code": "unauthorized",
            "message": "Unauthorized (401): API token has expired. Check your API token "
            "(OPENINT_TOKEN, --token or 'openint config set token')",
            "http_status": 401,
            "api_code": "token_expired",
        }
    }


def test_health_unhealthy_api_exits_1(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.get(f"{API}/health").mock(
        return_value=httpx.Response(
            503, json={"detail": "database check failed", "code": "database_unavailable"}
        )
    )
    result = runner.invoke(app, ["health"])
    assert result.exit_code == 1
    assert "Erreur du serveur (503)" in result.stderr


# ---------------------------------------------------------------- search


def test_search_prints_a_table_and_sends_query_and_limit(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    route = api.get(f"{API}/search").mock(return_value=httpx.Response(200, json=SEARCH))
    result = runner.invoke(app, ["search", "shodan", "--limit", "5"])
    assert result.exit_code == 0, result.output
    assert last_params(route) == {"q": "shodan", "limit": "5"}
    assert route.calls.last.request.headers["authorization"] == f"Bearer {TOKEN}"
    out = result.stdout
    assert "1 source(s) pour « shodan »" in out
    assert SOURCE_ID in out and "Shodan" in out and "https://www.shodan.io/" in out
    assert "Moteurs de recherche" in out and "Géolocalisation" in out
    # Status chips as text.
    assert "actif · vérifié · freemium" in out


def test_search_json_is_the_api_payload(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.get(f"{API}/search").mock(return_value=httpx.Response(200, json=SEARCH))
    result = runner.invoke(app, ["--json", "search", "shodan"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == SEARCH
    assert result.stderr == ""


# ---------------------------------------------------------------- list


def test_list_maps_filters_to_query_parameters(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    route = api.get(f"{API}/sources").mock(return_value=httpx.Response(200, json=PAGE))
    result = runner.invoke(
        app,
        [
            "list",
            "--free",
            "--open-source",
            "--self-hostable",
            "--category",
            "social-networks",
            "--tag",
            "geo",
            "--status",
            "active",
            "--verification-status",
            "verified",
            "--include-paid",
            "--sort",
            "updated_at",
            "--dir",
            "desc",
            "--page",
            "2",
            "--per-page",
            "50",
        ],
    )
    assert result.exit_code == 0, result.output
    assert last_params(route) == {
        "sort": "updated_at",
        "dir": "desc",
        "pricing_model": "free",
        "open_source": "true",
        "self_hostable": "true",
        "include_paid": "true",
        "category_slug": "social-networks",
        "tag": "geo",
        "availability_status": "active",
        "verification_status": "verified",
        "page": "2",
        "per_page": "50",
    }


def test_list_defaults_and_summary(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    route = api.get(f"{API}/sources").mock(return_value=httpx.Response(200, json=PAGE))
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0, result.output
    assert last_params(route) == {"sort": "name", "dir": "asc", "page": "1", "per_page": "25"}
    assert "Shodan" in result.stdout
    assert "120 sources (page 1/5)" in result.stdout


def test_list_empty(runner: CliRunner, configured: str, api: respx.MockRouter) -> None:
    api.get(f"{API}/sources").mock(return_value=httpx.Response(200, json=EMPTY_PAGE))
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0, result.output
    assert "Aucune source." in result.stdout
    result = runner.invoke(app, ["--json", "list"])
    assert json.loads(result.stdout) == EMPTY_PAGE


def test_list_json_is_the_api_payload(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.get(f"{API}/sources").mock(return_value=httpx.Response(200, json=PAGE))
    result = runner.invoke(app, ["--json", "list", "--free"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == PAGE


def test_list_all_paginates_through_every_page(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        count = 100 if page < 3 else 10
        items = [
            {"id": f"id-{page}-{i}", "name": f"Source {page}-{i}", "categories": []}
            for i in range(count)
        ]
        return httpx.Response(
            200, json={"items": items, "total": 210, "page": page, "per_page": 100}
        )

    route = api.get(f"{API}/sources").mock(side_effect=respond)
    result = runner.invoke(app, ["--json", "list", "--all", "--free"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert set(data) == {"items", "total"}
    assert data["total"] == 210
    assert len(data["items"]) == 210
    assert [int(call.request.url.params["page"]) for call in route.calls] == [1, 2, 3]
    assert all(call.request.url.params["per_page"] == "100" for call in route.calls)
    assert all(call.request.url.params["pricing_model"] == "free" for call in route.calls)
    result = runner.invoke(app, ["list", "--all"])
    assert result.exit_code == 0, result.output
    assert result.stdout.rstrip().endswith("210 sources")


def test_list_all_conflicts_with_page(runner: CliRunner, configured: str) -> None:
    result = runner.invoke(app, ["list", "--all", "--page", "2"])
    assert result.exit_code == 1
    assert "--all et --page" in result.stderr


# ---------------------------------------------------------------- show


def test_show_prints_a_card(runner: CliRunner, configured: str, api: respx.MockRouter) -> None:
    route = api.get(f"{API}/sources/{SOURCE_ID}").mock(
        return_value=httpx.Response(200, json=SOURCE_READ)
    )
    result = runner.invoke(app, ["show", SOURCE_ID])
    assert result.exit_code == 0, result.output
    out = result.stdout
    assert "Shodan" in out and SOURCE_ID in out
    assert "https://docs.shodan.io/" in out and "https://developer.shodan.io/" in out
    assert "Géolocalisation" in out and "Moteurs de recherche" in out
    assert "2026-11-30 10:00 UTC" in out
    assert "disponibilité : actif" in out and "maintenance : maintenue" in out
    assert "freemium (10 requêtes par jour)" in out
    assert "Créez un compte puis utilisez la recherche." in out
    # UUIDs are accepted in any form and sent back in canonical form.
    result = runner.invoke(app, ["show", SOURCE_ID.replace("-", "")])
    assert result.exit_code == 0, result.output
    assert route.calls.last.request.url.path == f"/api/v1/sources/{SOURCE_ID}"


def test_show_json_is_the_api_payload(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.get(f"{API}/sources/{SOURCE_ID}").mock(return_value=httpx.Response(200, json=SOURCE_READ))
    result = runner.invoke(app, ["--json", "show", SOURCE_ID])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == SOURCE_READ


def test_show_rejects_non_uuid_ids(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    result = runner.invoke(app, ["show", "shodan"])
    assert result.exit_code == 1
    assert "UUID attendu" in result.stderr
    assert not api.calls
    result = runner.invoke(app, ["--json", "show", "shodan"])
    assert json.loads(result.stdout)["error"]["code"] == "invalid_id"


# ---------------------------------------------------------------- verify


def test_verify_enqueues_and_confirms(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    route = api.post(f"{API}/sources/{SOURCE_ID}/verify").mock(
        return_value=httpx.Response(202, json=VERIFIED)
    )
    result = runner.invoke(app, ["verify", SOURCE_ID])
    assert result.exit_code == 0, result.output
    assert "Vérification mise en file d'attente" in result.stdout
    assert JOB_ID in result.stdout
    assert route.calls.last.request.headers["authorization"] == f"Bearer {TOKEN}"
    result = runner.invoke(app, ["--json", "verify", SOURCE_ID])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == VERIFIED


def test_verify_unknown_source_exits_3(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.post(f"{API}/sources/{SOURCE_ID}/verify").mock(
        return_value=httpx.Response(404, json=NOT_FOUND)
    )
    result = runner.invoke(app, ["verify", SOURCE_ID])
    assert result.exit_code == 3
    assert "Introuvable (404)" in result.stderr


# ---------------------------------------------------------------- add


def test_add_posts_a_submission_and_prints_it(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    route = api.post(f"{API}/submissions").mock(
        return_value=httpx.Response(201, json=SUBMISSION)
    )
    result = runner.invoke(
        app,
        [
            "add",
            "https://example.org/tool",
            "--name",
            "Mon outil",
            "--category",
            "social-networks",
            "--tag",
            "geo",
            "--tag",
            "mapping",
            "--notes",
            "Gratuit, compte requis",
        ],
    )
    assert result.exit_code == 0, result.output
    request = route.calls.last.request
    assert request.method == "POST" and request.url.path == "/api/v1/submissions"
    assert json.loads(request.content) == {
        "url": "https://example.org/tool",
        "name": "Mon outil",
        "category_slug": "social-networks",
        "tags": ["geo", "mapping"],
        "notes": "Gratuit, compte requis",
    }
    assert request.headers["content-type"] == "application/json"
    assert SUBMISSION_ID in result.stdout and "pending" in result.stdout
    assert "doublon" not in result.stdout


def test_add_minimal_payload_and_json(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    route = api.post(f"{API}/submissions").mock(
        return_value=httpx.Response(201, json=SUBMISSION)
    )
    result = runner.invoke(app, ["--json", "add", "https://example.org/tool"])
    assert result.exit_code == 0, result.output
    assert json.loads(route.calls.last.request.content) == {"url": "https://example.org/tool"}
    assert json.loads(result.stdout) == SUBMISSION


@pytest.mark.parametrize(
    "flag",
    [
        {"duplicate_of": SOURCE_ID},
        {"is_duplicate": True},
        {"status": "rejected", "rejection_reason": "Doublon de Shodan"},
        {"payload": {"duplicate_source_id": SOURCE_ID}},
    ],
)
def test_add_warns_when_flagged_as_duplicate(
    runner: CliRunner, configured: str, api: respx.MockRouter, flag: dict[str, object]
) -> None:
    api.post(f"{API}/submissions").mock(
        return_value=httpx.Response(201, json={**SUBMISSION, **flag})
    )
    result = runner.invoke(app, ["add", "https://example.org/tool"])
    assert result.exit_code == 0, result.output
    assert "Attention : doublon probable" in result.stdout


def test_add_without_token_exits_2(
    runner: CliRunner, monkeypatch: pytest.MonkeyPatch, api: respx.MockRouter
) -> None:
    monkeypatch.setenv("OPENINT_URL", BASE)
    result = runner.invoke(app, ["add", "https://example.org/tool"])
    assert result.exit_code == 2
    assert "Aucun token API configuré" in result.stderr
    assert not api.calls


# ---------------------------------------------------------------- export


def test_export_json_goes_to_stdout_as_is(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    body = b'{"sources": [{"name": "Shodan"}]}'
    route = api.get(f"{API}/export").mock(
        return_value=httpx.Response(
            200,
            content=body,
            headers={
                "content-type": "application/json",
                "content-disposition": 'attachment; filename="openint.json"',
            },
        )
    )
    result = runner.invoke(app, ["export"])
    assert result.exit_code == 0, result.output
    assert last_params(route) == {"format": "json"}
    assert result.stdout_bytes == body


def test_export_yaml_to_a_file(
    runner: CliRunner, configured: str, api: respx.MockRouter, tmp_path: Path
) -> None:
    body = b"sources:\n  - name: Shodan\n"
    api.get(f"{API}/export").mock(
        return_value=httpx.Response(200, content=body, headers={"content-type": "application/yaml"})
    )
    target = tmp_path / "catalog.yaml"
    result = runner.invoke(app, ["export", "--format", "yaml", "--output", str(target)])
    assert result.exit_code == 0, result.output
    assert target.read_bytes() == body
    assert f"Export yaml écrit dans {target} ({len(body)} octets)" in result.stdout
    result = runner.invoke(app, ["--json", "export", "-f", "yaml", "-o", str(target)])
    assert json.loads(result.stdout) == {
        "format": "yaml", "written": str(target), "bytes": len(body)
    }


def test_export_markdown_requires_an_output_file(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    result = runner.invoke(app, ["export", "--format", "markdown"])
    assert result.exit_code == 1
    assert "archive zip" in result.stderr
    assert not api.calls
    result = runner.invoke(app, ["--json", "export", "-f", "markdown"])
    assert json.loads(result.stdout)["error"]["code"] == "usage"


def test_export_markdown_zip_into_a_directory_uses_the_server_filename(
    runner: CliRunner, configured: str, api: respx.MockRouter, tmp_path: Path
) -> None:
    body = b"PK\x03\x04fake zip"
    route = api.get(f"{API}/export").mock(
        return_value=httpx.Response(
            200,
            content=body,
            headers={
                "content-type": "application/zip",
                "content-disposition": "attachment; filename=openint-markdown.zip",
            },
        )
    )
    result = runner.invoke(app, ["export", "-f", "markdown", "-o", str(tmp_path) + "/"])
    assert result.exit_code == 0, result.output
    assert last_params(route) == {"format": "markdown"}
    assert (tmp_path / "openint-markdown.zip").read_bytes() == body
    # No filename from the server: a default name is used.
    route.mock(return_value=httpx.Response(200, content=b"{}"))
    result = runner.invoke(app, ["--json", "export", "-f", "json", "-o", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["written"] == str(tmp_path / "openint-export.json")
    assert (tmp_path / "openint-export.json").read_bytes() == b"{}"


def test_export_cannot_write_target(
    runner: CliRunner, configured: str, api: respx.MockRouter, tmp_path: Path
) -> None:
    api.get(f"{API}/export").mock(return_value=httpx.Response(200, content=b"{}"))
    target = tmp_path / "missing" / "catalog.json"
    result = runner.invoke(app, ["export", "-o", str(target)])
    assert result.exit_code == 1
    assert "Impossible d'écrire" in result.stderr


# ---------------------------------------------------------------- submissions


def test_submissions_lists_pending_by_default(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    page = {"items": [SUBMISSION], "total": 1, "page": 1, "per_page": 25}
    route = api.get(f"{API}/submissions").mock(return_value=httpx.Response(200, json=page))
    result = runner.invoke(app, ["submissions"])
    assert result.exit_code == 0, result.output
    assert last_params(route) == {"page": "1", "per_page": "25", "status": "pending"}
    out = result.stdout
    assert SUBMISSION_ID in out and "en attente" in out and "Mon outil" in out
    assert "https://example.org/tool" in out and "2026-12-01 09:30 UTC" in out
    result = runner.invoke(app, ["submissions", "--status", "all", "--page", "3"])
    assert last_params(route) == {"page": "3", "per_page": "25"}
    result = runner.invoke(app, ["submissions", "--status", "rejected"])
    assert last_params(route)["status"] == "rejected"
    result = runner.invoke(app, ["--json", "submissions"])
    assert json.loads(result.stdout) == page


# ---------------------------------------------------------------- stats


def test_stats_dashboard_with_nested_and_flat_payloads(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    route = api.get(f"{API}/stats").mock(return_value=httpx.Response(200, json=STATS))
    result = runner.invoke(app, ["stats"])
    assert result.exit_code == 0, result.output
    out = result.stdout
    assert "Sources" in out and "120" in out and "Favoris" in out
    assert "verify_all" in out and "0 3 * * *" in out and "2026-12-05 03:00 UTC" in out
    assert "source.update" in out and "admin@example.com" in out
    # Flat shape (counts at the top level) is tolerated.
    flat = {"sources": 10, "categories": 2, "free": 5, "verified": 3, "pending_submissions": 0}
    route.mock(return_value=httpx.Response(200, json=flat))
    result = runner.invoke(app, ["stats"])
    assert result.exit_code == 0, result.output
    assert "Sources" in result.stdout and "10" in result.stdout
    result = runner.invoke(app, ["--json", "stats"])
    assert json.loads(result.stdout) == flat


# ---------------------------------------------------------------- categories


def test_categories_prints_a_tree(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    route = api.get(f"{API}/categories/tree").mock(return_value=httpx.Response(200, json=TREE))
    result = runner.invoke(app, ["categories"])
    assert result.exit_code == 0, result.output
    assert route.calls.last.request.headers["authorization"] == f"Bearer {TOKEN}"
    out = result.stdout
    assert "Moteurs de recherche (search-engines) · 12" in out
    assert "Recherche de personnes (people-search) · 4" in out
    assert "Ancienne catégorie (old) · 0 (archivée)" in out
    result = runner.invoke(app, ["--json", "categories"])
    assert json.loads(result.stdout) == TREE
