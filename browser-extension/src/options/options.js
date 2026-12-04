/**
 * Options page: stores the hub URL and the API token in `storage.local` and
 * asks the browser for access to that single origin.
 */
import {
	checkHealth,
	checkToken,
	describeError,
	getSettings,
	hasHostPermission,
	normalizeApiUrl,
	originPattern,
	releaseHostPermission,
	requestHostPermission,
	saveSettings,
	TOKEN_PREFIX
} from '../common.js';

const form = document.querySelector('#form');
const urlInput = document.querySelector('#api-url');
const tokenInput = document.querySelector('#api-token');
const testButton = document.querySelector('#test');
const saveButton = document.querySelector('#save');
const statusBox = document.querySelector('#status');
const permissionLine = document.querySelector('#permission-state');

init();

async function init() {
	form.addEventListener('submit', onSave);
	testButton.addEventListener('click', onTest);
	urlInput.addEventListener('change', refreshPermissionState);
	const settings = await getSettings();
	urlInput.value = settings.api_url;
	tokenInput.value = settings.api_token;
	urlInput.focus();
	await refreshPermissionState();
}

/** Values typed in the form, or `null` (with an error shown) when unusable. */
function readForm() {
	const apiUrl = normalizeApiUrl(urlInput.value);
	if (!apiUrl) {
		showStatus('error', 'URL invalide : indiquez l’adresse http(s) complète du hub, sans /api.');
		return null;
	}
	const token = tokenInput.value.trim();
	if (!token) {
		showStatus('error', 'Jeton requis : créez-en un dans Paramètres > Jetons API.');
		return null;
	}
	return { apiUrl, token };
}

async function onSave(event) {
	event.preventDefault();
	statusBox.hidden = true;
	const values = readForm();
	if (!values) return;

	// Request access before awaiting anything else: the browser only prompts
	// for permissions from a user gesture.
	if (!(await ensureAccess(values.apiUrl))) return;

	const previous = await getSettings();
	await saveSettings(values);
	// Access to a previously configured hub is no longer needed.
	if (previous.api_url && originPattern(previous.api_url) !== originPattern(values.apiUrl)) {
		await releaseHostPermission(previous.api_url).catch(() => {});
	}

	const hint = values.token.startsWith(TOKEN_PREFIX) ? '' : ' Attention : un jeton commence par oit_.';
	showStatus('success', `Configuration enregistrée.${hint}`);
}

/** Checks the unsaved values: server reachable (`/health`), then token accepted (`/submissions`). */
async function onTest() {
	statusBox.hidden = true;
	const values = readForm();
	if (!values) return;

	// Same rule as onSave: the permission request starts before anything is
	// awaited, so this call is captured first and awaited inside the try.
	const access = ensureAccess(values.apiUrl);
	setBusy(true);
	showStatus('info', 'Test en cours…');
	try {
		if (!(await access)) return;
		await checkHealth(values.apiUrl);
		await checkToken(values.apiUrl, values.token);
		showStatus('success', 'Connexion OK : le hub répond et le jeton est valide.');
	} catch (error) {
		showStatus('error', describeError(error));
	} finally {
		setBusy(false);
	}
}

/** Resolves to `true` once the hub origin may be contacted; shows the error otherwise. */
async function ensureAccess(apiUrl) {
	let granted;
	try {
		granted = await requestHostPermission(apiUrl);
	} catch (error) {
		showStatus('error', `Demande d’autorisation impossible : ${error.message}`);
		return false;
	}
	if (!granted) {
		showStatus(
			'error',
			`Autorisation refusée pour ${new URL(apiUrl).origin} : sans elle, l’extension ne peut pas contacter le hub.`
		);
	}
	await refreshPermissionState();
	return granted;
}

/** Shows whether the browser already lets the extension contact the typed hub address. */
async function refreshPermissionState() {
	const apiUrl = normalizeApiUrl(urlInput.value);
	permissionLine.hidden = true;
	if (!apiUrl) return;
	const granted = await hasHostPermission(apiUrl);
	// The field was edited while the browser answered: a later call handles it.
	if (normalizeApiUrl(urlInput.value) !== apiUrl) return;
	permissionLine.textContent = granted
		? 'Autorisation du navigateur : accordée pour cette adresse.'
		: 'Autorisation du navigateur : non accordée, elle sera demandée lors du test ou de l’enregistrement.';
	permissionLine.hidden = false;
}

function setBusy(busy) {
	testButton.disabled = busy;
	saveButton.disabled = busy;
}

function showStatus(tone, message) {
	statusBox.className = `status ${tone}`;
	statusBox.textContent = message;
	statusBox.hidden = false;
}
