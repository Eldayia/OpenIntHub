/**
 * Shared helpers for the background script, the popup and the options page:
 * extension settings, host permissions and calls to the OpenINT Hub API.
 *
 * The hub URL is the origin of the web UI: its server proxies `/api/*` to the
 * FastAPI backend (frontend/src/hooks.server.ts), so the extension only ever
 * talks to that single origin.
 */

/** Promise-based WebExtension namespace: `browser` in Firefox, `chrome` in Chromium (MV3). */
export const webext = globalThis.browser ?? globalThis.chrome;

/** Prefix of an API token issued by the hub (`oit_<prefix>_<secret>`). */
export const TOKEN_PREFIX = 'oit_';

const API_PREFIX = '/api/v1';
const REQUEST_TIMEOUT_MS = 15000;
const CATEGORY_HISTORY_LIMIT = 20;

/** `storage.local` keys and their defaults. */
const STORAGE_DEFAULTS = { api_url: '', api_token: '', category_history: [] };

/* ----------------------------------------------------------------- settings */

/** The hub URL and API token saved from the options page. */
export async function getSettings() {
	const stored = await webext.storage.local.get(STORAGE_DEFAULTS);
	return { api_url: stored.api_url, api_token: stored.api_token };
}

export async function saveSettings({ api_url, api_token }) {
	await webext.storage.local.set({ api_url, api_token });
}

export function isConfigured(settings) {
	return Boolean(settings.api_url && settings.api_token);
}

/** Category slugs already typed by the user, most recent first. */
export async function getCategoryHistory() {
	const stored = await webext.storage.local.get(STORAGE_DEFAULTS);
	return stored.category_history;
}

export async function rememberCategory(slug) {
	const history = await getCategoryHistory();
	const next = [slug, ...history.filter((item) => item !== slug)].slice(
		0,
		CATEGORY_HISTORY_LIMIT
	);
	await webext.storage.local.set({ category_history: next });
}

/* -------------------------------------------------------------------- URLs */

/**
 * Normalises the hub URL typed in the options: absolute http(s) URL only, no
 * credentials, no query string nor fragment, and a trailing `/api` or
 * `/api/v1` (the API prefix) is dropped so that `${apiUrl}/api/v1/...` can be
 * appended safely. Returns `null` when the value is unusable.
 */
export function normalizeApiUrl(value) {
	let url;
	try {
		url = new URL(String(value).trim());
	} catch {
		return null;
	}
	if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) {
		return null;
	}
	url.pathname = url.pathname.replace(/\/+$/, '').replace(/\/api(?:\/v1)?$/, '');
	url.search = '';
	url.hash = '';
	return url.href.replace(/\/+$/, '');
}

/** Match pattern covering the whole origin of a hub URL (`https://host/*`). */
export function originPattern(apiUrl) {
	const url = new URL(apiUrl);
	return `${url.protocol}//${url.host}/*`;
}

/** `true` when the extension may already contact the hub origin. */
export async function hasHostPermission(apiUrl) {
	return webext.permissions.contains({ origins: [originPattern(apiUrl)] });
}

/**
 * Asks the user for access to the hub origin. Must be called synchronously
 * from a user gesture (a click) because the browser only prompts then; it
 * resolves to `false` when the user declines. Already granted access is
 * confirmed silently.
 */
export function requestHostPermission(apiUrl) {
	return webext.permissions.request({ origins: [originPattern(apiUrl)] });
}

export function releaseHostPermission(apiUrl) {
	return webext.permissions.remove({ origins: [originPattern(apiUrl)] });
}

/* --------------------------------------------------------------------- API */

/** Error raised by `apiRequest`; `status` is 0 when the hub could not be reached. */
export class ApiError extends Error {
	constructor({ status = 0, code = 'error', detail = '' } = {}, cause) {
		super(detail || code, { cause });
		this.name = 'ApiError';
		this.status = status;
		this.code = code;
		this.detail = detail;
	}
}

/**
 * Sends a JSON request to the hub API and returns the parsed body. Rejects
 * with an ApiError, including for network failures and non-JSON error pages
 * (the HTML 502 page of a reverse proxy, for instance).
 */
export async function apiRequest(apiUrl, path, { method = 'GET', token = '', body = null } = {}) {
	const headers = { Accept: 'application/json' };
	if (token) headers.Authorization = `Bearer ${token}`;
	if (body !== null) headers['Content-Type'] = 'application/json';

	let response;
	try {
		response = await fetch(`${apiUrl}${API_PREFIX}${path}`, {
			method,
			headers,
			body: body === null ? undefined : JSON.stringify(body),
			// The bearer token is the only credential: never send browser cookies.
			credentials: 'omit',
			signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
		});
	} catch (cause) {
		throw new ApiError({ code: 'network_error' }, cause);
	}

	const payload = await response.json().catch(() => null);
	if (!response.ok) {
		const error = payload && typeof payload === 'object' ? payload : {};
		throw new ApiError({
			status: response.status,
			code: typeof error.code === 'string' ? error.code : 'http_error',
			detail: typeof error.detail === 'string' ? error.detail : '',
		});
	}
	return payload;
}

/** `GET /health`: `200 {"status": "ok"}` when the hub and its database answer. */
export const checkHealth = (apiUrl) => apiRequest(apiUrl, '/health');

/** `GET /submissions?per_page=1`: any authenticated read validates the token and its scope. */
export const checkToken = (apiUrl, token) => apiRequest(apiUrl, '/submissions?per_page=1', { token });

/** `POST /submissions`: returns `201` with the created (pending) submission. */
export const createSubmission = (apiUrl, token, payload) =>
	apiRequest(apiUrl, '/submissions', { method: 'POST', token, body: payload });

/** French, user-facing message for an error raised while calling the API. */
export function describeError(error) {
	if (!(error instanceof ApiError)) {
		return `Erreur inattendue : ${error?.message ?? String(error)}`;
	}
	if (error.code === 'not_configured') {
		return 'L’extension n’est pas configurée : ouvrez les options.';
	}
	if (error.code === 'permission_denied') {
		return 'Autorisation refusée : ouvrez les options et enregistrez à nouveau la configuration pour permettre l’accès au hub.';
	}
	if (error.code === 'unexpected_error') {
		return `Erreur inattendue : ${error.detail}`;
	}
	switch (error.status) {
		case 0:
			return 'API injoignable : vérifiez l’URL configurée, l’autorisation d’accès au site et votre connexion.';
		case 401:
			if (error.code === 'token_expired') return 'Token invalide : le jeton a expiré.';
			if (error.code === 'token_revoked') return 'Token invalide : le jeton a été révoqué.';
			return 'Token invalide : vérifiez le jeton API dans les options.';
		case 403:
			return error.code === 'insufficient_scope'
				? 'Droits insuffisants : le jeton doit avoir « Suggestions : lecture » et « Suggestions : écriture ».'
				: 'Accès refusé.';
		case 422:
			return `Requête invalide${error.detail ? ` : ${error.detail}` : '.'}`;
		case 429:
			return 'Trop de requêtes : réessayez dans un instant.';
		case 502:
		case 503:
		case 504:
			return `API injoignable (erreur ${error.status}).`;
		default:
			return error.status >= 500
				? `Erreur du serveur (${error.status}).`
				: `Erreur ${error.status}${error.detail ? ` : ${error.detail}` : '.'}`;
	}
}

/* --------------------------------------------------------------- submission */

/** Splits a comma-separated tag list, trims and de-duplicates it. */
export function parseTags(text) {
	return [...new Set(text.split(',').map((tag) => tag.trim()).filter(Boolean))];
}

/** Builds the `POST /submissions` body; the API rejects unknown fields. */
export function buildSubmissionPayload({ url, name = '', category = '', tags = '', notes = '' }) {
	const payload = { url };
	const trimmedName = name.trim();
	const slug = category.trim();
	const tagList = parseTags(tags);
	const trimmedNotes = notes.trim();
	if (trimmedName) payload.name = trimmedName;
	if (slug) payload.category_slug = slug;
	if (tagList.length) payload.tags = tagList;
	if (trimmedNotes) payload.notes = trimmedNotes;
	return payload;
}

/* --------------------------------------------------------------------- tab */

/** Active tab of the current window: the page the popup is opened on. */
export async function getCurrentTab() {
	const tabs = await webext.tabs.query({ active: true, currentWindow: true });
	return tabs[0] ?? null;
}

/** Only public http(s) pages can become sources. */
export function isSubmittableUrl(url) {
	if (typeof url !== 'string') return false;
	try {
		return ['http:', 'https:'].includes(new URL(url).protocol);
	} catch {
		return false;
	}
}
