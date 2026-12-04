/**
 * HTTP client for the OpenINT API.
 *
 * Every request goes to the same origin (`/api/v1/...`); `hooks.server.ts`
 * proxies it to the FastAPI backend, so cookies travel as on any page load.
 *
 * This module must stay free of `$app/*` imports: it is exercised by the unit
 * tests, which run without the SvelteKit Vite plugin.
 */
import type { AuditEntry, FieldError, Stats, UpcomingVerification } from './types';

export const API_BASE = '/api/v1';
export const CSRF_COOKIE = 'openint_csrf';
export const CSRF_HEADER = 'X-CSRF-Token';

/* ----------------------------------------------------------------- errors */

export class ApiError extends Error {
	readonly status: number;
	readonly code: string;
	readonly detail: string;
	readonly errors: FieldError[];

	constructor(init: {
		status: number;
		code?: string;
		detail?: string;
		errors?: FieldError[];
		cause?: unknown;
	}) {
		super(init.detail || init.code || `HTTP ${init.status}`, { cause: init.cause });
		this.name = 'ApiError';
		this.status = init.status;
		this.code = init.code || `http_${init.status}`;
		this.detail = init.detail || init.code || `HTTP ${init.status}`;
		this.errors = init.errors ?? [];
	}

	/** The request never reached the API (offline, proxy down, aborted). */
	get isNetwork(): boolean {
		return this.status === 0;
	}

	get unauthorized(): boolean {
		return this.status === 401;
	}

	/** The API or the proxy is down (502/503/504 from `hooks.server.ts`). */
	get isServerDown(): boolean {
		return this.status === 0 || this.status === 502 || this.status === 503 || this.status === 504;
	}

	/** 422 field errors keyed by field name. */
	get fieldErrors(): Record<string, string> {
		const out: Record<string, string> = {};
		for (const e of this.errors) out[e.field] = e.message;
		return out;
	}
}

/** Normalises any error payload (`{detail, code}`, `{errors[]}`, FastAPI
 *  validation arrays, plain text) into an `ApiError`. */
export function normalizeError(status: number, payload: unknown, statusText = ''): ApiError {
	if (payload && typeof payload === 'object' && !Array.isArray(payload)) {
		const body = payload as { detail?: unknown; code?: unknown; errors?: unknown };
		const errors = Array.isArray(body.errors)
			? body.errors.filter(
					(e): e is FieldError =>
						!!e && typeof e === 'object' && typeof (e as { field?: unknown }).field === 'string' && typeof (e as { message?: unknown }).message === 'string'
				)
			: [];
		let detail = '';
		if (typeof body.detail === 'string') detail = body.detail;
		else if (Array.isArray(body.detail)) {
			detail = body.detail
				.map((item) =>
					item && typeof item === 'object' && typeof (item as { msg?: unknown }).msg === 'string'
						? (item as { msg: string }).msg
						: String(item)
				)
				.join(' ; ');
		} else if (errors.length > 0) {
			detail = errors.map((e) => `${e.field}: ${e.message}`).join(' ; ');
		}
		return new ApiError({
			status,
			code: typeof body.code === 'string' ? body.code : undefined,
			detail: detail || statusText || `HTTP ${status}`,
			errors
		});
	}
	if (typeof payload === 'string' && payload.trim()) {
		return new ApiError({ status, detail: payload.trim().slice(0, 500) });
	}
	return new ApiError({ status, detail: statusText || `HTTP ${status}` });
}

/* ------------------------------------------------------------------ query */

export type QueryScalar = string | number | boolean | null | undefined;
export type QueryValue = QueryScalar | ReadonlyArray<QueryScalar>;
export type QueryParams = Record<string, QueryValue>;

function isScalar(value: QueryValue | QueryScalar): value is string | number | boolean {
	const kind = typeof value;
	return kind === 'string' || kind === 'number' || kind === 'boolean';
}

/** Serialises params into `?a=1&b=x&b=y`. `undefined`, `null` and `''` are
 *  skipped; arrays repeat the key; booleans become `true`/`false`. */
export function buildQuery(params?: QueryParams): string {
	if (!params) return '';
	const search = new URLSearchParams();
	for (const [key, value] of Object.entries(params)) {
		if (value === undefined || value === null || value === '') continue;
		if (isScalar(value)) {
			search.append(key, String(value));
			continue;
		}
		for (const item of value) {
			if (item === undefined || item === null || item === '') continue;
			search.append(key, String(item));
		}
	}
	const text = search.toString();
	return text ? `?${text}` : '';
}

/* ------------------------------------------------------------------ CSRF */

export function readCookie(name: string, cookieSource?: string): string | null {
	const source = cookieSource ?? (typeof document !== 'undefined' ? document.cookie : '');
	if (!source) return null;
	for (const part of source.split(';')) {
		const [rawKey, ...rest] = part.trim().split('=');
		if (rawKey !== name) continue;
		const value = rest.join('=');
		if (!value) return null;
		try {
			return decodeURIComponent(value);
		} catch {
			return value;
		}
	}
	return null;
}

/** Read at call time: the token rotates (login, change-password). */
export function readCsrfToken(): string | null {
	return readCookie(CSRF_COOKIE);
}

/* ---------------------------------------------------------------- 401 hook */

let unauthorizedHandler: (() => void) | null = null;

/** Called on every non-anonymous 401 (session expired, signed out elsewhere). */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
	unauthorizedHandler = handler;
}

/* ---------------------------------------------------------------- client */

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export const browserFetch: FetchLike = (input, init) => fetch(input, init);

export interface RequestOptions {
	method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
	query?: QueryParams;
	/** JSON body. */
	body?: unknown;
	signal?: AbortSignal;
	headers?: Record<string, string>;
	/** Do not run the 401 handler (login, `/auth/me`). */
	anonymous?: boolean;
}

function buildHeaders(method: string, extra: Record<string, string> = {}): Headers {
	const headers = new Headers(extra);
	headers.set('accept', 'application/json');
	if (method !== 'GET' && method !== 'HEAD') {
		// Always JSON, with or without a body: SvelteKit's CSRF origin check
		// rejects a bodiless mutation that carries no content type.
		headers.set('content-type', 'application/json');
		// Double-submit cookie: read now, not at module load.
		const token = readCsrfToken();
		if (token) headers.set(CSRF_HEADER, token);
	}
	return headers;
}

async function parseResponse<T>(response: Response, anonymous: boolean): Promise<T> {
	if (response.status === 204) return undefined as T;
	const text = await response.text();
	let payload: unknown = null;
	if (text) {
		try {
			payload = JSON.parse(text);
		} catch {
			payload = text;
		}
	}
	if (!response.ok) {
		const error = normalizeError(response.status, payload, response.statusText);
		if (error.status === 401 && !anonymous) unauthorizedHandler?.();
		throw error;
	}
	return payload as T;
}

export function createClient(fetchImpl: FetchLike = browserFetch) {
	async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
		const { method = 'GET', query, body, signal, headers, anonymous = false } = options;
		const verb = method.toUpperCase();
		const init: RequestInit = {
			method: verb,
			credentials: 'same-origin',
			headers: buildHeaders(verb, headers),
			signal
		};
		if (body !== undefined) init.body = JSON.stringify(body);
		let response: Response;
		try {
			response = await fetchImpl(`${API_BASE}${path}${buildQuery(query)}`, init);
		} catch (cause) {
			const aborted = signal?.aborted === true;
			throw new ApiError({
				status: 0,
				code: aborted ? 'aborted' : 'network_error',
				detail: aborted ? 'Request aborted' : 'Network error',
				cause
			});
		}
		return parseResponse<T>(response, anonymous);
	}

	return {
		request,
		get<T>(path: string, options?: Omit<RequestOptions, 'method' | 'body'>) {
			return request<T>(path, { ...options, method: 'GET' });
		},
		post<T>(path: string, options?: Omit<RequestOptions, 'method'>) {
			return request<T>(path, { ...options, method: 'POST' });
		},
		patch<T>(path: string, options?: Omit<RequestOptions, 'method'>) {
			return request<T>(path, { ...options, method: 'PATCH' });
		},
		put<T>(path: string, options?: Omit<RequestOptions, 'method'>) {
			return request<T>(path, { ...options, method: 'PUT' });
		},
		delete<T>(path: string, options?: Omit<RequestOptions, 'method' | 'body'>) {
			return request<T>(path, { ...options, method: 'DELETE' });
		}
	};
}

export type HttpClient = ReturnType<typeof createClient>;

/* --------------------------------------------------------------- helpers */

/** `GET /stats` nested shape, or a flat `{sources: n, ...}` payload. */
const TOTAL_KEYS = [
	'sources',
	'categories',
	'free',
	'open_source',
	'recent',
	'verified',
	'unavailable',
	'pricing_unknown',
	'pending_submissions'
] as const;

export function emptyStats(): Stats {
	return {
		totals: {
			sources: 0,
			categories: 0,
			free: 0,
			open_source: 0,
			recent: 0,
			verified: 0,
			unavailable: 0,
			pricing_unknown: 0,
			pending_submissions: 0
		},
		generated_at: null,
		favorites_count: 0,
		recent_changes: [],
		upcoming_verifications: []
	};
}

export function normalizeStats(raw: unknown): Stats {
	const out = emptyStats();
	if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return out;
	const record = raw as Record<string, unknown>;
	const flat = isRecord(record.totals) ? (record.totals as Record<string, unknown>) : record;
	for (const key of TOTAL_KEYS) out.totals[key] = toInt(flat[key] ?? record[key]);
	out.generated_at = typeof record.generated_at === 'string' ? record.generated_at : null;
	out.favorites_count = toInt(record.favorites_count);
	out.recent_changes = Array.isArray(record.recent_changes) ? (record.recent_changes as AuditEntry[]) : [];
	out.upcoming_verifications = Array.isArray(record.upcoming_verifications)
		? (record.upcoming_verifications as UpcomingVerification[])
		: [];
	return out;
}

export type NormalizedStats = Stats;

/** Lists that are sometimes wrapped in `{items: [...]}`, sometimes bare. */
export function unwrapList<T>(payload: unknown): T[] {
	if (Array.isArray(payload)) return payload as T[];
	if (isRecord(payload) && Array.isArray(payload.items)) return payload.items as T[];
	return [];
}

export function isRecord(value: unknown): value is Record<string, unknown> {
	return !!value && typeof value === 'object' && !Array.isArray(value);
}

function toInt(value: unknown): number {
	return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

export function encodeSegment(value: string): string {
	return encodeURIComponent(value);
}

/** Same-origin URL of `GET /export?format=...` (usable as an `<a href>`). */
export function exportUrl(format: 'json' | 'yaml' | 'markdown'): string {
	return `${API_BASE}/export${buildQuery({ format })}`;
}
