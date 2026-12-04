/**
 * Popup of the toolbar button: pre-fills a submission with the current page
 * (title and URL) and asks the background script to post it.
 */
import {
	ApiError,
	buildSubmissionPayload,
	describeError,
	getCategoryHistory,
	getCurrentTab,
	getSettings,
	isConfigured,
	isSubmittableUrl,
	rememberCategory,
	webext
} from '../common.js';

const pageSection = document.querySelector('.page');
const pageTitle = document.querySelector('#page-title');
const pageUrl = document.querySelector('#page-url');
const form = document.querySelector('#form');
const nameInput = document.querySelector('#name');
const categoryInput = document.querySelector('#category');
const tagsInput = document.querySelector('#tags');
const notesInput = document.querySelector('#notes');
const categoryHistory = document.querySelector('#category-history');
const submitButton = document.querySelector('#submit');
const statusBox = document.querySelector('#status');
const statusText = document.querySelector('#status-text');
const statusLinks = document.querySelector('#status-links');
const hubLink = document.querySelector('#hub-link');
const existingLink = document.querySelector('#existing-link');

/** Hub URL from the options; also the origin of the links shown after a submission. */
let apiUrl = '';
let page = null;
let submitted = false;

init().catch((error) => showStatus('error', describeError(error), { hideForm: true, hidePage: true }));

async function init() {
	document.querySelector('#open-options').addEventListener('click', () => webext.runtime.openOptionsPage());
	form.addEventListener('submit', onSubmit);
	for (const link of [hubLink, existingLink]) {
		link.addEventListener('click', openInNewTab);
	}

	const settings = await getSettings();
	if (!isConfigured(settings)) {
		return showStatus('error', 'L’extension n’est pas configurée : ouvrez les options.', {
			hideForm: true,
			hidePage: true
		});
	}
	apiUrl = settings.api_url;
	hubLink.href = `${apiUrl}/suggestions`;

	page = await getCurrentTab();
	if (!page || !isSubmittableUrl(page.url)) {
		return showStatus(
			'warning',
			'Cette page ne peut pas être envoyée : seules les pages http(s) sont acceptées.',
			{ hideForm: true, hidePage: true }
		);
	}

	pageTitle.textContent = page.title || '';
	pageUrl.textContent = page.url;
	pageUrl.title = page.url;
	nameInput.value = page.title || '';
	for (const slug of await getCategoryHistory()) {
		categoryHistory.append(new Option(slug, slug));
	}
	nameInput.focus();
	nameInput.select();
}

async function onSubmit(event) {
	event.preventDefault();
	// `page` is null until init() has pre-filled the form (or gave up).
	if (submitButton.disabled || !page) return;
	submitButton.disabled = true;
	submitButton.textContent = 'Envoi…';
	try {
		const payload = buildSubmissionPayload({
			url: page.url,
			name: nameInput.value,
			category: categoryInput.value,
			tags: tagsInput.value,
			notes: notesInput.value
		});
		const response = await webext.runtime.sendMessage({ type: 'submit', payload });
		if (!response) throw new Error('pas de réponse du script d’arrière-plan');
		if (!response.ok) throw new ApiError(response.error);
		if (payload.category_slug) await rememberCategory(payload.category_slug);
		showResult(response.submission);
	} catch (error) {
		showStatus('error', describeError(error));
	} finally {
		if (!submitted) {
			submitButton.disabled = false;
			submitButton.textContent = 'Envoyer';
		}
	}
}

/** Success, or a warning when the hub already lists a source at this URL. */
function showResult(submission) {
	submitted = true;
	const duplicateOf = submission?.payload?.duplicate_of;
	const links = { hideForm: true, hubLink: true };
	if (typeof duplicateOf === 'string' && duplicateOf) {
		existingLink.href = `${apiUrl}/sources/${encodeURIComponent(duplicateOf)}`;
		return showStatus(
			'warning',
			'Suggestion enregistrée, mais cette URL correspond déjà à une source du catalogue (doublon potentiel). Le relecteur décidera.',
			{ ...links, existingLink: true }
		);
	}
	showStatus('success', 'Suggestion envoyée : elle attend la revue d’un administrateur.', links);
}

/** Shows the status box; the form stays visible after a failed submission so it can be retried. */
function showStatus(
	tone,
	message,
	{ hideForm = false, hidePage = false, existingLink: showExisting = false, hubLink: showHub = false } = {}
) {
	form.hidden = hideForm;
	pageSection.hidden = hidePage;
	statusBox.className = `status ${tone}`;
	statusText.textContent = message;
	statusBox.hidden = false;
	existingLink.hidden = !showExisting;
	hubLink.hidden = !showHub;
	statusLinks.hidden = !showExisting && !showHub;
}

function openInNewTab(event) {
	event.preventDefault();
	webext.tabs.create({ url: event.currentTarget.href });
}
