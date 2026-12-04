/*
 * OpenINT Hub bookmarklet: sends the current page (URL and title) to your hub
 * as a pending submission, from any site, without the extension.
 *
 * 1. Change the two CHANGE ME values below.
 * 2. Create a bookmark whose URL is `javascript:` followed by the whole file.
 *    The bookmark field drops line breaks: keep only block comments and a
 *    semicolon at the end of every statement, or the one-line copy breaks.
 *
 * Unlike the extension, the bookmarklet has no host permission: the hub must
 * answer cross-origin requests (OPENINT_CORS_ORIGINS), the token lives in the
 * bookmark and the visited site's CSP may block the request. Read README.md
 * ("Bookmarklet") before using it.
 */
(() => {
	'use strict';
	const hubUrl = 'https://openint.example.com'; /* CHANGE ME: origin that serves /api/v1 */
	const apiToken = 'oit_replace_me'; /* CHANGE ME: token with "submissions:read" and "submissions:write" */
	const say = (message) => window.alert(`OpenINT Hub : ${message}`);
	const describe = (status, detail) => {
		const hints = {
			401: 'Jeton invalide, expiré ou révoqué.',
			403: 'Le jeton doit avoir les droits « Suggestions : lecture » et « Suggestions : écriture ».'
		};
		return `Erreur ${status}${detail ? ` (${detail})` : ''}.${hints[status] ? ` ${hints[status]}` : ''}`;
	};

	if (!/^https?:$/.test(location.protocol)) {
		return say('Seules les pages http(s) peuvent être envoyées.');
	}
	/* The API caps names at 255 characters: cut by code points, not units. */
	const title = Array.from(document.title.trim()).slice(0, 255).join('');
	const body = { url: location.href };
	if (title) {
		body.name = title;
	}

	fetch(`${hubUrl}/api/v1/submissions`, {
		method: 'POST',
		headers: {
			Accept: 'application/json',
			Authorization: `Bearer ${apiToken}`,
			'Content-Type': 'application/json'
		},
		body: JSON.stringify(body),
		credentials: 'omit' /* the bearer token is the only credential: never send the hub's cookies */
	})
		.then(async (response) => {
			const payload = await response.json().catch(() => null);
			if (response.status === 201 && payload) {
				const duplicateOf = payload.payload && payload.payload.duplicate_of;
				return say(
					duplicateOf
						? 'Suggestion enregistrée, mais cette URL correspond déjà à une source du catalogue (doublon potentiel).'
						: 'Suggestion envoyée : elle attend la revue d’un administrateur.'
				);
			}
			const detail = payload && typeof payload.detail === 'string' ? payload.detail : '';
			say(describe(response.status, detail));
		})
		.catch(() =>
			say(
				'Requête impossible : le hub n’autorise pas cette origine (OPENINT_CORS_ORIGINS), la CSP du site bloque la requête, ou le hub est injoignable.'
			)
		);
})();
