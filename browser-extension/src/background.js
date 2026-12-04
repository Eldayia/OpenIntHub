/**
 * Background script: service worker (Chromium, MV3) or event page (Firefox,
 * MV2). It posts the submission on behalf of the popup, so that the request
 * survives the popup being closed and runs next to the stored token.
 */
import {
	ApiError,
	createSubmission,
	getSettings,
	hasHostPermission,
	isConfigured,
	isSubmittableUrl,
	webext
} from './common.js';

// First install: send the user to the options page to configure the hub.
webext.runtime.onInstalled.addListener((details) => {
	if (details.reason === 'install') webext.runtime.openOptionsPage();
});

// { type: 'submit', payload } -> { ok: true, submission } | { ok: false, error }
// `error` is always `{ code, status?, detail? }`, the shape `ApiError` takes.
// Foreign senders and payloads that are not a submission get no response at
// all: only this extension's popup may talk here, and the POST is skipped.
webext.runtime.onMessage.addListener((message, sender, sendResponse) => {
	if (sender.id !== webext.runtime.id) return undefined;
	if (message?.type !== 'submit' || !isSubmissionPayload(message.payload)) return undefined;
	submit(message.payload).then(
		(response) => sendResponse(response),
		(error) =>
			sendResponse({
				ok: false,
				error:
					error instanceof ApiError
						? { status: error.status, code: error.code, detail: error.detail }
						: { code: 'unexpected_error', detail: String(error?.message ?? error) },
			})
	);
	return true; // keep the message channel open for the asynchronous response
});

async function submit(payload) {
	const settings = await getSettings();
	if (!isConfigured(settings)) {
		return { ok: false, error: { code: 'not_configured' } };
	}
	// Access may have been revoked from the browser's extension manager.
	if (!(await hasHostPermission(settings.api_url))) {
		return { ok: false, error: { code: 'permission_denied' } };
	}
	const submission = await createSubmission(settings.api_url, settings.api_token, payload);
	return { ok: true, submission };
}

/**
 * The shape `buildSubmissionPayload` produces: a public http(s) `url` plus
 * optional string fields and an optional string-array `tags`. Anything else
 * is not a submission from the popup and never reaches the POST.
 */
function isSubmissionPayload(payload) {
	if (payload === null || typeof payload !== 'object' || Array.isArray(payload)) return false;
	if (!isSubmittableUrl(payload.url)) return false;
	for (const field of ['name', 'category_slug', 'notes']) {
		if (payload[field] !== undefined && typeof payload[field] !== 'string') return false;
	}
	if (payload.tags !== undefined) {
		if (!Array.isArray(payload.tags) || payload.tags.some((tag) => typeof tag !== 'string')) {
			return false;
		}
	}
	return true;
}
