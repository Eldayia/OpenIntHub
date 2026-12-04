import { json, type RequestEvent } from '@sveltejs/kit';
import type { Handle } from '@sveltejs/kit/hooks';
import { API_URL } from '$app/env/private';

/**
 * Same-origin API proxy.
 *
 * The browser (and the server load functions, through `event.fetch`, which
 * SvelteKit routes back through this hook) only ever calls `/api/*` and
 * `/mcp` on the SvelteKit server. Every such request is forwarded to
 * `API_URL` with its method, relevant headers, cookies and its full path:
 * the API serves the very same paths (`/api/v1/...`, `/mcp`), so `API_URL`
 * is a bare base and nothing is stripped or rewritten. The upstream
 * response is streamed back as-is. The browser therefore never needs to
 * reach the API container, which stays on an internal network.
 *
 * This hook stays in production: the `event.fetch('/api/...')` calls of the
 * SSR load functions are routed through it inside the SvelteKit process and
 * never reach server.mjs. Requests from browsers and MCP clients, however,
 * are proxied by frontend/server.mjs BEFORE SvelteKit, which bypasses its
 * CSRF gate for these paths (see that file for why it is safe).
 */

const API_PREFIX = '/api/';
const MCP_PATH = '/mcp';
const MCP_PREFIX = '/mcp/';
const UPSTREAM_TIMEOUT_MS = 60_000;

/**
 * Headers that carry no meaning for the upstream API. `Origin` is not among
 * them: the API needs it to answer the CORS preflight of the bookmarklet
 * (browser-extension/bookmarklet.js), and only for the origins listed in
 * `OPENINT_CORS_ORIGINS`.
 */
const DROPPED_REQUEST_HEADERS = new Set([
	'host',
	'connection',
	'content-length',
	'accept-encoding',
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
	if (
		pathname === '/api' ||
		pathname.startsWith(API_PREFIX) ||
		pathname === MCP_PATH ||
		pathname.startsWith(MCP_PREFIX)
	) {
		return proxy(event);
	}
	return resolve(event);
};

async function proxy(event: RequestEvent): Promise<Response> {
	// The API serves the same paths it is reached through: the request path
	// (`/api/v1/...`, `/mcp/...`) is forwarded verbatim onto the bare base.
	const target = `${API_URL.replace(/\/+$/, '')}${event.url.pathname}${event.url.search}`;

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
