// @vitest-environment happy-dom
/**
 * Unit tests of the HTTP client (`src/lib/api/client.ts`). The module is
 * imported directly rather than through the `#lib` barrel, which loads
 * `auth.svelte.ts` and registers its own 401 handler.
 */
import { afterEach, describe, expect, it, vi, type Mock } from 'vitest';
import type { AuditEntry, Totals, UpcomingVerification } from '../src/lib/api/types';
import {
	API_BASE,
	ApiError,
	CSRF_COOKIE,
	CSRF_HEADER,
	buildQuery,
	createClient,
	emptyStats,
	normalizeError,
	normalizeStats,
	readCookie,
	setUnauthorizedHandler,
	type FetchLike
} from '../src/lib/api/client';

/* ---------------------------------------------------------------- helpers */

/** A JSON (or plain-text, or empty) response. 204 responses carry no body. */
function httpResponse(status: number, body: unknown = null, statusText = ''): Response {
	const text = typeof body === 'string' ? body : body === null ? null : JSON.stringify(body);
	return new Response(text, { status, statusText });
}

/** A client whose `fetch` answers `reply()` on every call. */
function mockClient(reply: () => Response = () => httpResponse(200, { ok: true })) {
	const fetchImpl = vi.fn<FetchLike>(async () => reply());
	return { client: createClient(fetchImpl), fetchImpl };
}

/** The headers sent by the n-th call of the mock `fetch`. */
function sentHeaders(fetchImpl: Mock<FetchLike>, call = 0): Headers {
	return fetchImpl.mock.calls[call]?.[1]?.headers as Headers;
}

/** The rejection of `promise`, so a test can assert on it without try/catch. */
async function rejection(promise: Promise<unknown>): Promise<unknown> {
	return promise.then(
		() => null,
		(error: unknown) => error
	);
}

/** Asserts `error` is an `ApiError` and returns it typed. */
function apiError(error: unknown): ApiError {
	expect(error).toBeInstanceOf(ApiError);
	return error as ApiError;
}

/** Deletes the CSRF cookie (happy-dom honours `expires`, not `max-age`). */
function clearCsrfCookie(): void {
	document.cookie = `${CSRF_COOKIE}=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT`;
}

afterEach(() => {
	setUnauthorizedHandler(null);
	// happy-dom keeps the cookies for the whole file.
	clearCsrfCookie();
});

/* ------------------------------------------------------------- buildQuery */

describe('buildQuery', () => {
	it('returns an empty string when there is nothing to serialise', () => {
		expect(buildQuery()).toBe('');
		expect(buildQuery(undefined)).toBe('');
		expect(buildQuery({})).toBe('');
		expect(buildQuery({ a: undefined, b: null, c: '' })).toBe('');
	});

	it('serialises numbers and strings in insertion order (0 is kept)', () => {
		expect(buildQuery({ page: 2, per_page: 0, q: 'osint', sort: 'name' })).toBe(
			'?page=2&per_page=0&q=osint&sort=name'
		);
	});

	it('turns booleans into true/false', () => {
		expect(buildQuery({ open_source: true, include_paid: false })).toBe(
			'?open_source=true&include_paid=false'
		);
	});

	it('repeats array values under the same key', () => {
		expect(buildQuery({ tag: ['footprint', 'social'], category_slug: ['web'] })).toBe(
			'?tag=footprint&tag=social&category_slug=web'
		);
	});

	it('skips nullish and empty array items', () => {
		expect(buildQuery({ tag: ['a', null, undefined, '', 'b'] })).toBe('?tag=a&tag=b');
	});

	it('drops keys whose array is empty', () => {
		expect(buildQuery({ page: 1, tag: [] })).toBe('?page=1');
	});

	it('percent-encodes values', () => {
		expect(buildQuery({ q: 'a&b c' })).toBe('?q=a%26b+c');
	});
});

/* ------------------------------------------------------------------- CSRF */

describe('CSRF token (double-submit cookie)', () => {
	it('is read from the cookie again on every mutating call (it rotates)', async () => {
		document.cookie = `${CSRF_COOKIE}=token-1; path=/`;
		const { client, fetchImpl } = mockClient();
		await client.post('/favorites', { body: { source_id: 's1' } });
		expect(sentHeaders(fetchImpl, 0).get(CSRF_HEADER)).toBe('token-1');

		document.cookie = `${CSRF_COOKIE}=token-2; path=/`;
		await client.delete('/favorites/s1');
		expect(sentHeaders(fetchImpl, 1).get(CSRF_HEADER)).toBe('token-2');
	});

	it('is not sent on GET requests', async () => {
		document.cookie = `${CSRF_COOKIE}=token-1; path=/`;
		const { client, fetchImpl } = mockClient();
		await client.get('/favorites');
		expect(sentHeaders(fetchImpl).has(CSRF_HEADER)).toBe(false);
	});

	it('is omitted when the cookie is missing', async () => {
		const { client, fetchImpl } = mockClient();
		await client.post('/favorites', { body: { source_id: 's1' } });
		expect(sentHeaders(fetchImpl).has(CSRF_HEADER)).toBe(false);
	});

	it('is matched by its exact name and URL-decoded', () => {
		const jar = `theme=dark; ${CSRF_COOKIE}=abc%3D; ${CSRF_COOKIE}_old=zzz`;
		expect(readCookie(CSRF_COOKIE, jar)).toBe('abc=');
		expect(readCookie('missing', jar)).toBeNull();
		expect(readCookie(CSRF_COOKIE, `${CSRF_COOKIE}=; path=/`)).toBeNull();
	});
});

/* ----------------------------------------------------------- normalizeError */

describe('normalizeError', () => {
	it('keeps the field errors of a 422 and exposes them by field name', () => {
		const error = normalizeError(
			422,
			{
				detail: 'Validation failed',
				errors: [
					{ field: 'url', message: 'Invalid URL' },
					{ field: 'name', message: 'Required' }
				]
			},
			'Unprocessable Entity'
		);
		expect(error).toMatchObject({ status: 422, code: 'http_422', detail: 'Validation failed' });
		expect(error.errors).toEqual([
			{ field: 'url', message: 'Invalid URL' },
			{ field: 'name', message: 'Required' }
		]);
		expect(error.fieldErrors).toEqual({ url: 'Invalid URL', name: 'Required' });
	});

	it('builds the detail from the field messages when the body has none', () => {
		const error = normalizeError(422, { errors: [{ field: 'url', message: 'Invalid URL' }] });
		expect(error.detail).toBe('url: Invalid URL');
	});

	it('drops the malformed entries of errors[]', () => {
		const error = normalizeError(422, {
			errors: [{ field: 'url', message: 'Invalid URL' }, { field: 42 }, 'nope', null]
		});
		expect(error.errors).toEqual([{ field: 'url', message: 'Invalid URL' }]);
		expect(error.fieldErrors).toEqual({ url: 'Invalid URL' });
	});

	it('reads the generic {detail, code} body', () => {
		const error = normalizeError(409, { detail: 'Slug already exists', code: 'duplicate_slug' });
		expect(error).toMatchObject({
			status: 409,
			code: 'duplicate_slug',
			detail: 'Slug already exists',
			errors: []
		});
	});

	it('joins the items of a FastAPI validation array with " ; "', () => {
		const error = normalizeError(422, {
			detail: [
				{ loc: ['body', 'url'], msg: 'Field required', type: 'missing' },
				{ loc: ['body', 'name'], msg: 'Too long', type: 'string_too_long' }
			]
		});
		expect(error.detail).toBe('Field required ; Too long');
	});

	it('falls back to the status text, then to HTTP <status>', () => {
		// The code is kept, but it is not reused as the detail.
		expect(normalizeError(403, { code: 'forbidden' })).toMatchObject({
			code: 'forbidden',
			detail: 'HTTP 403'
		});
		expect(normalizeError(403, { code: 'forbidden' }, 'Forbidden')).toMatchObject({
			code: 'forbidden',
			detail: 'Forbidden'
		});
		expect(normalizeError(404, {}, 'Not Found')).toMatchObject({
			code: 'http_404',
			detail: 'Not Found'
		});
		expect(normalizeError(500, null)).toMatchObject({ code: 'http_500', detail: 'HTTP 500' });
	});

	it('uses a plain-text body as the detail, trimmed and capped at 500 characters', () => {
		const error = normalizeError(502, '  <html>Bad Gateway</html>  ', 'Bad Gateway');
		expect(error.detail).toBe('<html>Bad Gateway</html>');
		expect(error.errors).toEqual([]);
		expect(normalizeError(500, 'x'.repeat(600)).detail).toHaveLength(500);
	});

	it('falls back to the status text when the body says nothing', () => {
		expect(normalizeError(503, '   ', 'Service Unavailable').detail).toBe('Service Unavailable');
		expect(normalizeError(503, '', 'Service Unavailable').detail).toBe('Service Unavailable');
	});
});

describe('ApiError', () => {
	it('flags a request that never reached the API as a network error', () => {
		const error = normalizeError(0, null);
		expect(error.isNetwork).toBe(true);
		expect(error.isServerDown).toBe(true);
		expect(normalizeError(500, null).isNetwork).toBe(false);
	});

	it('flags a 401 as unauthorized', () => {
		expect(normalizeError(401, null).unauthorized).toBe(true);
		expect(normalizeError(403, null).unauthorized).toBe(false);
	});

	it.each([0, 502, 503, 504])('reports %s as "server down"', (status) => {
		expect(normalizeError(status, null).isServerDown).toBe(true);
	});

	it.each([401, 404, 500])('does not report %s as "server down"', (status) => {
		expect(normalizeError(status, null).isServerDown).toBe(false);
	});
});

/* ----------------------------------------------------------- normalizeStats */

const TOTALS: Totals = {
	sources: 120,
	categories: 14,
	free: 60,
	open_source: 40,
	recent: 7,
	verified: 90,
	unavailable: 3,
	pricing_unknown: 12,
	pending_submissions: 2
};

const RECENT_CHANGE: AuditEntry = {
	id: 'a1',
	action: 'create',
	entity_type: 'source',
	entity_id: 's1',
	details: {},
	ip: null,
	user_email: null,
	created_at: '2026-12-04T10:00:00Z'
};

const UPCOMING: UpcomingVerification = {
	id: 'j1',
	job_type: 'http',
	schedule_cron: '0 3 * * *',
	next_run_at: '2026-12-05T03:00:00Z'
};

describe('normalizeStats', () => {
	it('accepts the nested `GET /stats` shape as is', () => {
		const stats = normalizeStats({
			totals: TOTALS,
			generated_at: '2026-12-04T10:00:00Z',
			favorites_count: 5,
			recent_changes: [RECENT_CHANGE],
			upcoming_verifications: [UPCOMING]
		});
		expect(stats).toEqual({
			totals: TOTALS,
			generated_at: '2026-12-04T10:00:00Z',
			favorites_count: 5,
			recent_changes: [RECENT_CHANGE],
			upcoming_verifications: [UPCOMING]
		});
	});

	it('lifts a flat payload (short keys) into totals', () => {
		const stats = normalizeStats({
			...TOTALS,
			generated_at: '2026-12-04T10:00:00Z',
			favorites_count: 2
		});
		expect(stats.totals).toEqual(TOTALS);
		expect(stats.generated_at).toBe('2026-12-04T10:00:00Z');
		expect(stats.favorites_count).toBe(2);
		expect(stats.recent_changes).toEqual([]);
		expect(stats.upcoming_verifications).toEqual([]);
	});

	it('prefers the nested totals and falls back to the top level for missing keys', () => {
		const stats = normalizeStats({ totals: { sources: 10 }, categories: 4, favorites_count: 9 });
		expect(stats.totals).toEqual({ ...emptyStats().totals, sources: 10, categories: 4 });
		expect(stats.favorites_count).toBe(9);
	});

	it('treats a non-object totals as a flat payload', () => {
		expect(normalizeStats({ totals: null, sources: 3 }).totals.sources).toBe(3);
		expect(normalizeStats({ totals: [1], sources: 3 }).totals.sources).toBe(3);
	});

	it('returns zeroed stats for unusable payloads', () => {
		for (const raw of [null, undefined, 'stats', 42, [], [{ sources: 5 }]]) {
			expect(normalizeStats(raw)).toEqual(emptyStats());
		}
	});

	it('coerces missing or non-finite numbers to 0 and non-lists to []', () => {
		const stats = normalizeStats({
			sources: '120',
			categories: NaN,
			free: Infinity,
			generated_at: 123,
			favorites_count: '5',
			recent_changes: 'x',
			upcoming_verifications: null
		});
		expect(stats.totals).toEqual(emptyStats().totals);
		expect(stats.generated_at).toBeNull();
		expect(stats.favorites_count).toBe(0);
		expect(stats.recent_changes).toEqual([]);
		expect(stats.upcoming_verifications).toEqual([]);
	});

	it('returns a fresh object on every call', () => {
		const first = normalizeStats(null);
		const second = normalizeStats(null);
		expect(first).not.toBe(second);
		expect(first.totals).not.toBe(second.totals);
		expect(first.recent_changes).not.toBe(second.recent_changes);
	});
});

/* ------------------------------------------------------------ createClient */

describe('createClient', () => {
	it('targets /api/v1 with same-origin credentials and the JSON accept header', async () => {
		const { client, fetchImpl } = mockClient();
		await client.get('/sources', { query: { page: 1, tag: ['a', 'b'] } });
		const [url, init] = fetchImpl.mock.calls[0];
		expect(url).toBe(`${API_BASE}/sources?page=1&tag=a&tag=b`);
		expect(init).toMatchObject({ method: 'GET', credentials: 'same-origin' });
		expect(init?.headers).toBeInstanceOf(Headers);
		expect(sentHeaders(fetchImpl).get('accept')).toBe('application/json');
		expect(sentHeaders(fetchImpl).has('content-type')).toBe(false);
	});

	it('serialises the body as JSON and keeps the extra headers', async () => {
		const { client, fetchImpl } = mockClient();
		await client.patch('/sources/s1', { body: { name: 'New' }, headers: { 'x-request-id': 'r1' } });
		const init = fetchImpl.mock.calls[0][1];
		expect(init).toMatchObject({ method: 'PATCH', body: JSON.stringify({ name: 'New' }) });
		expect(sentHeaders(fetchImpl).get('content-type')).toBe('application/json');
		expect(sentHeaders(fetchImpl).get('x-request-id')).toBe('r1');
	});

	it('sends the JSON content type on a bodiless mutation', async () => {
		// SvelteKit's CSRF origin check rejects a POST that carries no content type.
		const { client, fetchImpl } = mockClient();
		await client.post('/favorites/s1');
		const init = fetchImpl.mock.calls[0][1];
		expect(init).toMatchObject({ method: 'POST' });
		expect(init).not.toHaveProperty('body');
		expect(sentHeaders(fetchImpl).get('content-type')).toBe('application/json');
	});

	it('parses JSON responses', async () => {
		const { client } = mockClient(() => httpResponse(200, { items: [], total: 0 }));
		await expect(client.get('/favorites')).resolves.toEqual({ items: [], total: 0 });
	});

	it('resolves undefined on 204', async () => {
		const { client } = mockClient(() => httpResponse(204));
		await expect(client.delete('/favorites/s1')).resolves.toBeUndefined();
	});

	it('rejects with the normalised API error', async () => {
		const { client } = mockClient(() => httpResponse(404, { detail: 'Not found' }, 'Not Found'));
		const error = apiError(await rejection(client.get('/sources/s1')));
		expect(error).toMatchObject({ status: 404, code: 'http_404', detail: 'Not found' });
	});

	it('turns a network failure into a status-0 ApiError', async () => {
		const cause = new TypeError('fetch failed');
		const { client } = mockClient(() => {
			throw cause;
		});
		const error = apiError(await rejection(client.get('/sources')));
		expect(error).toMatchObject({ status: 0, code: 'network_error', detail: 'Network error' });
		expect(error.cause).toBe(cause);
		expect(error.isNetwork).toBe(true);
	});

	it('reports an aborted request as such', async () => {
		const controller = new AbortController();
		const { client } = mockClient(() => {
			controller.abort();
			throw new Error('The operation was aborted');
		});
		const error = apiError(await rejection(client.get('/sources', { signal: controller.signal })));
		expect(error).toMatchObject({ status: 0, code: 'aborted', detail: 'Request aborted' });
	});
});

/* ------------------------------------------------------------------- 401s */

describe('401 handling', () => {
	it('runs the handler and rejects with an ApiError', async () => {
		const handler = vi.fn();
		setUnauthorizedHandler(handler);
		const { client } = mockClient(() =>
			httpResponse(401, { detail: 'Not authenticated', code: 'unauthorized' })
		);
		const error = apiError(await rejection(client.get('/sources')));
		expect(error).toMatchObject({ status: 401, code: 'unauthorized', detail: 'Not authenticated' });
		expect(error.unauthorized).toBe(true);
		expect(handler).toHaveBeenCalledTimes(1);
	});

	it('skips the handler for anonymous requests (login, /auth/me)', async () => {
		const handler = vi.fn();
		setUnauthorizedHandler(handler);
		const { client } = mockClient(() => httpResponse(401, { detail: 'Invalid credentials' }));
		await rejection(
			client.post('/auth/login', { body: { email: 'a@b.c', password: 'x' }, anonymous: true })
		);
		expect(handler).not.toHaveBeenCalled();
	});

	it('does not run the handler on other statuses', async () => {
		const handler = vi.fn();
		setUnauthorizedHandler(handler);
		const { client } = mockClient(() => httpResponse(403, { detail: 'Forbidden' }));
		await rejection(client.get('/admin/users'));
		expect(handler).not.toHaveBeenCalled();
	});

	it('still rejects when no handler is registered', async () => {
		setUnauthorizedHandler(null);
		const { client } = mockClient(() => httpResponse(401, null, 'Unauthorized'));
		const error = apiError(await rejection(client.get('/sources')));
		expect(error).toMatchObject({ status: 401, detail: 'Unauthorized' });
	});
});
