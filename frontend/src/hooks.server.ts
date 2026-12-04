import { json, type RequestEvent } from '@sveltejs/kit';
import type { Handle } from '@sveltejs/kit/hooks';
import { API_URL } from '$app/env/private';

/**
 * Same-origin API proxy.
 *
 * The browser (and the server load functions, through `event.fetch`, which
 * SvelteKit routes back through this hook) only ever call `/api/*` on the
 * SvelteKit server. Every such request is forwarded to `API_URL` with its
 * method, relevant headers and cookies; the upstream response is streamed
 * back as-is. The browser therefore never needs to reach the API container,
 * which stays on an internal network.
 */

const API_PREFIX = '/api/';
const UPSTREAM_TIMEOUT_MS = 60_000;

/** Headers that carry no meaning for the upstream API. */
const DROPPED_REQUEST_HEADERS = new Set([
	'host',
	'connection',
	'content-length',
	'accept-encoding',
	'origin',
	'referer',
	'sec-fetch-*',
	'cookie2'
]);

/** Hop-by-hop or recomputed by the fetch implementation. */
const DROPPED_RESPONSE_HEADERS = new Set([
	'connection',
	'content-encoding',
	'content-length',
	'keep-alive',
	'transfer-encoding',
	'trailer',
	'upgrade'
]);

export const handle: Handle = async ({ event, resolve }) => {
	const { pathname } = event.url;
	if (pathname === API_PREFIX.slice(0, -1) || pathname.startsWith(API_PREFIX)) {
		return proxy(event);
	}
	return resolve(event);
};

async function proxy(event: RequestEvent): Promise<Response> {
	// `/api/v1/...` -> `${API_URL}/v1/...`
	const target = `${API_URL.replace(/\/+$/, '')}${pathnameAfterApi(event.url.pathname)}${event.url.search}`;

	const headers = new Headers();
	for (const [name, value] of event.request.headers) {
		if (name.startsWith('sec-fetch-') || DROPPED_REQUEST_HEADERS.has(name)) continue;
		headers.set(name, value);
	}
	headers.set('x-forwarded-for', clientIp(event));
	headers.set('x-forwarded-proto', event.url.protocol.replace(/:$/, ''));
	headers.set('x-forwarded-host', event.url.host);

	const method = event.request.method.toUpperCase();
	const init: RequestInit = { method, headers, redirect: 'manual', signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS) };
	if (method !== 'GET' && method !== 'HEAD') {
		const body = await event.request.arrayBuffer();
		if (body.byteLength > 0) init.body = body;
	}

	let upstream: Response;
	try {
		upstream = await fetch(target, init);
	} catch (cause) {
		const code = isTimeout(cause) ? 'api_timeout' : 'api_unreachable';
		const status = isTimeout(cause) ? 504 : 502;
		console.error(`[api-proxy] ${method} ${event.url.pathname} failed (${code})`, cause);
		return json({ detail: 'API unavailable', code }, { status });
	}

	const responseHeaders = new Headers();
	upstream.headers.forEach((value, name) => {
		// `set-cookie` is handled below: `forEach` yields one entry per cookie
		// and `set` would keep only the last one.
		if (name === 'set-cookie' || DROPPED_RESPONSE_HEADERS.has(name)) return;
		responseHeaders.set(name, value);
	});
	for (const cookie of upstream.headers.getSetCookie()) {
		responseHeaders.append('set-cookie', cookie);
	}

	return new Response(upstream.body, {
		status: upstream.status,
		statusText: upstream.statusText,
		headers: responseHeaders
	});
}

function pathnameAfterApi(pathname: string): string {
	return pathname.slice('/api'.length) || '/';
}

/**
 * The reverse proxy in front of `openint-web` (if any) sets `X-Forwarded-For`;
 * it is forwarded untouched so the API's `OPENINT_BEHIND_PROXY` logic sees the
 * real client. Without it, the peer address is used. The backend decides
 * whether the header is trusted; this proxy only relays it.
 */
function clientIp(event: RequestEvent): string {
	const forwarded = event.request.headers.get('x-forwarded-for');
	if (forwarded) return forwarded;
	try {
		return event.getClientAddress();
	} catch {
		return '';
	}
}

function isTimeout(cause: unknown): boolean {
	return cause instanceof Error && cause.name === 'TimeoutError';
}
