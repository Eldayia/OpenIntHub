/**
 * Turn an unknown error into a user-facing message in the current locale.
 */
import { ApiError } from '../api/client';
import { t } from '../i18n/index.svelte';

export function asApiError(error: unknown): ApiError | null {
	return error instanceof ApiError ? error : null;
}

/** i18n key describing the kind of failure. */
export function errorKey(error: unknown): string {
	const api = asApiError(error);
	if (!api) return 'errors.generic';
	if (api.status === 0) return api.code === 'aborted' ? 'errors.aborted' : 'errors.network';
	switch (api.status) {
		case 401:
			return 'errors.unauthorized';
		case 403:
			return 'errors.forbidden';
		case 404:
			return 'errors.notFound';
		case 409:
			return 'errors.conflict';
		case 422:
			return 'errors.validation';
		case 429:
			return 'errors.rateLimited';
		default:
			return api.status >= 500 ? 'errors.server' : 'errors.generic';
	}
}

/** Localised message, with the API detail appended when it adds information. */
export function errorText(error: unknown, options: { withDetail?: boolean } = {}): string {
	const api = asApiError(error);
	const key = errorKey(error);
	if (!api) return t(key);
	const detail = api.errors.length > 0 ? api.errors.map((e) => e.message).join(' ; ') : api.detail;
	const showDetail =
		options.withDetail !== false &&
		api.status !== 0 &&
		api.status !== 401 &&
		api.status !== 429 &&
		!!detail &&
		!/^(http_?\d+|HTTP \d+)$/i.test(detail);
	return showDetail && key !== 'errors.validation' ? `${t(key)} ${detail}` : t(key);
}

/** Localised message plus the raw detail, for toast second lines. */
export function errorToast(error: unknown): { message: string; detail?: string } {
	const api = asApiError(error);
	const message = t(errorKey(error));
	const detail = api && api.status !== 0 ? api.detail || undefined : undefined;
	return detail && detail !== message ? { message, detail } : { message };
}
