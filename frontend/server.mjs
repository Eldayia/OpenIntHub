import http from 'node:http';
import { Readable } from 'node:stream';
import { pathToFileURL } from 'node:url';

/**
 * Production entry point (`node server.mjs`), in front of the adapter.
 *
 * SvelteKit 3 runs its CSRF check BEFORE `hooks.server.ts` and it cannot be
 * disabled (`checkOrigin` is gone): a bodiless POST/PUT/PATCH/DELETE with
 * neither `Content-Type` nor `Origin` is answered 403 before any hook runs.
 * The official MCP SDKs end a session with exactly such a request
 * (`DELETE /mcp`, `Mcp-Session-Id` only), so `/api` and `/mcp` must be
 * forwarded without ever reaching SvelteKit. The backend enforces its own
 * CSRF protection (HMAC double-submit token on cookie-authenticated
 * mutations) and Bearer-authenticated calls are immune by construction, so
 * bypassing SvelteKit's gate for these paths is safe.
 *
 * Everything else is handed to the adapter-node handler, exactly as
 * `node build` would have served it. The hook in src/hooks.server.ts stays:
 * the `event.fetch('/api/...')` calls of SSR load functions are routed back
 * through it by SvelteKit and never reach this file.
 */

const API_PREFIX = '/api/';
const MCP_PATH = '/mcp';
const MCP_PREFIX = '/mcp/';
const DEFAULT_TIMEOUT_MS = 60_000;

/**
 * Headers that carry no meaning for the upstream API, plus the hop-by-hop
 * ones a raw server can receive. `origin` is not among them: the API needs
 * it for the bookmarklet's CORS preflight (browser-extension/bookmarklet.js).
 * Same rule as src/hooks.server.ts.
 */
const DROPPED_REQUEST_HEADERS = new Set([
	'host',
	'connection',
	'content-length',
	'keep-alive',
	'transfer-encoding',
	'upgrade',
	'te',
	'trailer',
	'proxy-connection',
	'accept-encoding',
	'referer',
	'cookie2'
]);

/** Hop-by-hop, or recomputed by the client's HTTP stack. */
const DROPPED_RESPONSE_HEADERS = new Set([
	'content-length',
	'content-encoding',
	'connection',
	'keep-alive',
	'transfer-encoding',
	'trailer',
	'upgrade'
]);

/** `/api` and `/mcp`, with any sub-path, are forwarded; the rest is SvelteKit's. */
function isProxiedPath(url) {
	// `req.url` is origin-form ("/path?query"); tolerate absolute-form.
	const path =
		url.startsWith('http://') || url.startsWith('https://')
			? new URL(url).pathname
			: url.split(/[?#]/, 1)[0];
	return (
		path === '/api' ||
		path.startsWith(API_PREFIX) ||
		path === MCP_PATH ||
		path.startsWith(MCP_PREFIX)
	);
}

/**
 * Create the proxy server. `apiUrl` is a bare base (e.g.
 * `http://openint-api:8000`): the incoming path is forwarded verbatim, the
 * same rule as src/hooks.server.ts. `handler` is the adapter-node request
 * handler (`build/handler.js`), which serves everything else.
 */
export function createProxyServer({ apiUrl, handler, timeoutMs = DEFAULT_TIMEOUT_MS }) {
	return http.createServer((req, res) => {
		if (isProxiedPath(req.url ?? '/')) {
			forward(req, res, apiUrl, timeoutMs);
		} else {
			handler(req, res, () => {
				res.statusCode = 404;
				res.end();
			});
		}
	});
}

async function forward(req, res, apiUrl, timeoutMs) {
	const method = req.method ?? 'GET';
	const target = upstreamTarget(apiUrl, req);

	const headers = {};
	for (const [name, value] of Object.entries(req.headers)) {
		if (name.startsWith('sec-fetch-') || DROPPED_REQUEST_HEADERS.has(name)) continue;
		if (value === undefined) continue;
		headers[name] = Array.isArray(value) ? value.join(', ') : value;
	}
	// Same relaying rule as the hook: an existing `x-forwarded-for` (set by
	// the reverse proxy in front of this server) is forwarded untouched,
	// else the peer address; the backend decides whether to trust it.
	headers['x-forwarded-for'] = req.headers['x-forwarded-for'] ?? req.socket.remoteAddress ?? '';
	headers['x-forwarded-proto'] = req.headers['x-forwarded-proto'] ?? 'http';
	headers['x-forwarded-host'] = req.headers['x-forwarded-host'] ?? req.headers.host ?? '';

	const controller = new AbortController();
	const init = { method, headers, redirect: 'manual', signal: controller.signal };
	if (method !== 'GET' && method !== 'HEAD') {
		// Stream the body as it arrives. No Content-Type is ever added: the
		// point is to forward bodiless mutations untouched.
		init.body = req;
		init.duplex = 'half';
	}

	// Only the wait for the response HEADERS is bounded: the timer is
	// cleared once they arrive, so a long-lived SSE stream is never cut.
	let timedOut = false;
	const timer = setTimeout(() => {
		timedOut = true;
		controller.abort();
	}, timeoutMs);

	// The client is gone: nothing to answer, stop the upstream call.
	res.on('close', () => {
		if (!res.writableEnded) controller.abort();
	});

	let upstream;
	try {
		upstream = await fetch(target, init);
	} catch (cause) {
		clearTimeout(timer);
		if (!res.destroyed && !res.writableEnded) {
			const timeout = timedOut;
			const status = timeout ? 504 : 502;
			const code = timeout ? 'api_timeout' : 'api_unreachable';
			console.error(`[api-proxy] ${method} ${req.url} failed (${code})`, cause);
			sendUnavailable(res, status, code);
		}
		if (init.body) req.resume(); // drain a possibly unfinished request
		return;
	}
	clearTimeout(timer);

	const responseHeaders = {};
	upstream.headers.forEach((value, name) => {
		if (name === 'set-cookie' || DROPPED_RESPONSE_HEADERS.has(name)) return;
		responseHeaders[name] = value;
	});
	// `getSetCookie()`: several cookies must stay several headers.
	const cookies = upstream.headers.getSetCookie();
	if (cookies.length > 0) responseHeaders['set-cookie'] = cookies;

	res.writeHead(upstream.status, responseHeaders);

	if (upstream.body) {
		const stream = Readable.fromWeb(upstream.body);
		// The upstream died mid-stream: nothing left to answer with.
		stream.on('error', () => res.destroy());
		stream.pipe(res);
	} else {
		res.end();
	}
}

/**
 * The API serves the very paths it is reached through: `API_URL` is a bare
 * base and the incoming path and query are appended verbatim.
 */
function upstreamTarget(apiUrl, req) {
	const url = req.url ?? '/';
	if (url.startsWith('http://') || url.startsWith('https://')) {
		const parsed = new URL(url);
		return apiUrl.replace(/\/+$/, '') + parsed.pathname + parsed.search;
	}
	return apiUrl.replace(/\/+$/, '') + url;
}

/** Same error contract as src/hooks.server.ts. */
function sendUnavailable(res, status, code) {
	const body = JSON.stringify({ detail: 'API unavailable', code });
	res.writeHead(status, { 'content-type': 'application/json' });
	res.end(body);
}

function formatListeningAddress(address) {
	if (address && typeof address === 'object') return `http://${address.address}:${address.port}`;
	return 'an unknown address';
}

const invokedDirectly =
	process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href;

if (invokedDirectly) {
	const apiUrl = process.env.API_URL;
	if (!apiUrl) {
		console.error('API_URL must be set to the bare base of the API (e.g. http://openint-api:8000).');
		process.exit(1);
	}
	// Same environment variables and defaults as `node build` (HOST/PORT are
	// set in the image; API_URL comes from compose at run time).
	const host = process.env.HOST ?? '0.0.0.0';
	const port = Number(process.env.PORT ?? '3000');
	const { handler } = await import('./build/handler.js');
	const server = createProxyServer({ apiUrl, handler });
	server.listen({ host, port }, () => {
		console.log(`Listening on ${formatListeningAddress(server.address())}`);
	});

	// Graceful shutdown, like the adapter's own entry point.
	const shutdownTimeoutMs =
		Math.max(0, Number.parseInt(process.env.SHUTDOWN_TIMEOUT ?? '30', 10) || 0) * 1000;
	let shuttingDown = false;
	const gracefulShutdown = () => {
		if (shuttingDown) return;
		shuttingDown = true;
		server.closeIdleConnections();
		server.close(() => process.emit('sveltekit:shutdown', 'SIGTERM'));
		setTimeout(() => server.closeAllConnections(), shutdownTimeoutMs).unref();
	};
	process.on('SIGTERM', gracefulShutdown);
	process.on('SIGINT', gracefulShutdown);
}
