/**
 * Integration tests of the production proxy server (`server.mjs`), which
 * fronts the adapter-node handler and forwards `/api` and `/mcp` to the API
 * before SvelteKit's CSRF gate can see them.
 *
 * Real sockets only (port 0): a mock upstream, a mock SvelteKit handler and
 * the proxy itself, started per test and all closed in afterEach.
 */
import http from 'node:http';
import type { AddressInfo, Socket } from 'node:net';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { createProxyServer, type SvelteKitHandler } from '../server.mjs';

interface CapturedRequest {
	method: string | undefined;
	url: string | undefined;
	headers: http.IncomingHttpHeaders;
	body: string;
}

interface RawResponse {
	status: number;
	headers: http.IncomingHttpHeaders;
	setCookies: string[];
	body: string;
}

/** Every server started for the current test, closed in afterEach. */
const servers: http.Server[] = [];
let upstreamUrl = '';
let upstreamPort = 0;
let captured: CapturedRequest | undefined;
/** What the mock upstream answers once the request body has been read. */
let respond: (req: http.IncomingMessage, res: http.ServerResponse) => void;
/** What the mock SvelteKit handler saw, in order. */
let svelteRequests: { method: string | undefined; url: string | undefined }[] = [];

/** Resolve when the server actually listens; return its port. */
function listen(server: http.Server): Promise<number> {
	return new Promise((resolve, reject) => {
		server.once('error', reject);
		server.listen(0, '127.0.0.1', () => {
			resolve((server.address() as AddressInfo).port);
		});
	});
}

/** Force-close: `close()` alone waits for keep-alive sockets to idle out. */
function close(server: http.Server): Promise<void> {
	return new Promise((resolve) => {
		server.closeAllConnections();
		server.close(() => resolve());
	});
}

const svelteHandler: SvelteKitHandler = (req, res) => {
	svelteRequests.push({ method: req.method, url: req.url });
	res.writeHead(200, { 'content-type': 'text/plain' });
	res.end('sveltekit');
};

/** Mock API: records the request, then hands over to `respond`. */
async function startUpstream(): Promise<void> {
	const upstream = http.createServer((req, res) => {
		const chunks: Buffer[] = [];
		req.on('data', (chunk: Buffer) => chunks.push(chunk));
		req.on('end', () => {
			captured = {
				method: req.method,
				url: req.url,
				headers: req.headers,
				body: Buffer.concat(chunks).toString('utf8')
			};
			respond(req, res);
		});
	});
	servers.push(upstream);
	upstreamPort = await listen(upstream);
	upstreamUrl = `http://127.0.0.1:${upstreamPort}`;
}

/** Start a proxy in front of the mock upstream. Return its port. */
async function startProxy(
	options: { apiUrl?: string; timeoutMs?: number } = {}
): Promise<number> {
	const proxy = createProxyServer({
		apiUrl: options.apiUrl ?? upstreamUrl,
		handler: svelteHandler,
		timeoutMs: options.timeoutMs ?? 5000
	});
	servers.push(proxy);
	return listen(proxy);
}

/** Raw HTTP client (not fetch): exact control over the headers sent. */
function rawRequest(
	port: number,
	path: string,
	options: { method?: string; headers?: http.OutgoingHttpHeaders; body?: string } = {}
): Promise<RawResponse> {
	return new Promise((resolve, reject) => {
		const req = http.request(
			{ host: '127.0.0.1', port, path, method: options.method ?? 'GET', headers: options.headers },
			(res) => {
				const chunks: Buffer[] = [];
				res.on('data', (chunk: Buffer) => chunks.push(chunk));
				res.on('end', () => {
					resolve({
						status: res.statusCode ?? 0,
						headers: res.headers,
						setCookies:
							typeof res.headers['set-cookie'] === 'string'
								? [res.headers['set-cookie']]
								: (res.headers['set-cookie'] as string[] | undefined) ?? [],
						body: Buffer.concat(chunks).toString('utf8')
					});
				});
			}
		);
		req.on('error', reject);
		req.end(options.body);
	});
}

/** Wait until `predicate` holds (fail after `ms` instead of hanging). */
async function waitFor(predicate: () => boolean, ms = 2000): Promise<void> {
	for (const started = Date.now(); !predicate(); ) {
		if (Date.now() - started > ms) throw new Error('waitFor: condition never met');
		await new Promise((resolve) => setTimeout(resolve, 10));
	}
}

beforeEach(async () => {
	captured = undefined;
	svelteRequests = [];
	respond = (_req, res) => {
		res.writeHead(200, { 'content-type': 'application/json' });
		res.end('{}');
	};
	await startUpstream();
});

afterEach(async () => {
	await Promise.all(servers.splice(0).map(close));
});

describe('server.mjs proxy', () => {
	it('forwards the path and the query verbatim', async () => {
		const proxyPort = await startProxy();
		await rawRequest(proxyPort, '/api/v1/sources?limit=5&flag=%C3%A9');
		expect(captured?.method).toBe('GET');
		expect(captured?.url).toBe('/api/v1/sources?limit=5&flag=%C3%A9');
	});

	it('forwards the method and streams the request body', async () => {
		const proxyPort = await startProxy();
		const res = await rawRequest(proxyPort, '/api/v1/items', {
			method: 'POST',
			headers: { 'content-type': 'application/json' },
			body: '{"name":"spot"}'
		});
		expect(res.status).toBe(200);
		expect(captured?.method).toBe('POST');
		expect(captured?.headers['content-type']).toBe('application/json');
		expect(captured?.body).toBe('{"name":"spot"}');
	});

	it('drops hop-by-hop and browser-only headers', async () => {
		const proxyPort = await startProxy();
		await rawRequest(proxyPort, '/api/v1/ping', {
			headers: {
				referer: 'http://127.0.0.1:1/login',
				'sec-fetch-site': 'same-origin',
				cookie2: 'legacy'
			}
		});
		expect(captured?.headers['referer']).toBeUndefined();
		expect(captured?.headers['sec-fetch-site']).toBeUndefined();
		expect(captured?.headers['cookie2']).toBeUndefined();
		// `host` is rewritten for the upstream, not relayed from the client.
		expect(captured?.headers['host']).toBe(`127.0.0.1:${upstreamPort}`);
	});

	it('sets x-forwarded-for/proto/host from the incoming request', async () => {
		const proxyPort = await startProxy();
		await rawRequest(proxyPort, '/api/v1/ping');
		expect(captured?.headers['x-forwarded-for']).toBe('127.0.0.1');
		expect(captured?.headers['x-forwarded-proto']).toBe('http');
		expect(captured?.headers['x-forwarded-host']).toBe(`127.0.0.1:${proxyPort}`);
	});

	it('relays existing x-forwarded-* headers untouched', async () => {
		const proxyPort = await startProxy();
		await rawRequest(proxyPort, '/mcp', {
			headers: {
				'x-forwarded-for': '203.0.113.7, 10.0.0.2',
				'x-forwarded-proto': 'https',
				'x-forwarded-host': 'osint.example.org'
			}
		});
		expect(captured?.headers['x-forwarded-for']).toBe('203.0.113.7, 10.0.0.2');
		expect(captured?.headers['x-forwarded-proto']).toBe('https');
		expect(captured?.headers['x-forwarded-host']).toBe('osint.example.org');
	});

	it('preserves every set-cookie header', async () => {
		respond = (_req, res) => {
			res.writeHead(200, {
				'content-type': 'text/plain',
				'set-cookie': ['first=1; Path=/', 'second=2; Path=/']
			});
			res.end('ok');
		};
		const proxyPort = await startProxy();
		const res = await rawRequest(proxyPort, '/api/v1/session');
		expect(res.status).toBe(200);
		expect(res.setCookies).toEqual(['first=1; Path=/', 'second=2; Path=/']);
	});

	it('lets a bodiless DELETE with neither Content-Type nor Origin reach the upstream', async () => {
		// Exactly the MCP session-termination request of the official SDKs,
		// which SvelteKit's CSRF gate answers 403 before any hook runs.
		const proxyPort = await startProxy();
		const res = await rawRequest(proxyPort, '/mcp', {
			method: 'DELETE',
			headers: { 'mcp-session-id': 'abc123' }
		});
		expect(res.status).toBe(200);
		expect(captured?.method).toBe('DELETE');
		expect(captured?.headers['mcp-session-id']).toBe('abc123');
		expect(captured?.headers['content-type']).toBeUndefined();
		expect(captured?.headers['origin']).toBeUndefined();
		expect(captured?.body).toBe('');
	});

	it('hands non-proxied paths to the SvelteKit handler', async () => {
		const proxyPort = await startProxy();
		const res = await rawRequest(proxyPort, '/login');
		expect(res.status).toBe(200);
		expect(res.body).toBe('sveltekit');
		// The prefix match is exact: /api-v2 is not the API.
		await rawRequest(proxyPort, '/api-v2/thing');
		expect(svelteRequests.map((r) => r.url)).toEqual(['/login', '/api-v2/thing']);
	});

	it('answers 502 api_unreachable when the upstream refuses the connection', async () => {
		// Port 1 refuses immediately.
		const proxyPort = await startProxy({ apiUrl: 'http://127.0.0.1:1' });
		const res = await rawRequest(proxyPort, '/api/v1/ping');
		expect(res.status).toBe(502);
		expect(res.headers['content-type']).toBe('application/json');
		expect(JSON.parse(res.body)).toEqual({ detail: 'API unavailable', code: 'api_unreachable' });
	});

	it('answers 504 api_timeout when the upstream headers are slower than timeoutMs', async () => {
		respond = (_req, res) => {
			setTimeout(() => {
				if (res.destroyed) return;
				res.writeHead(200, { 'content-type': 'text/plain' });
				res.end('too late');
			}, 500);
		};
		const proxyPort = await startProxy({ timeoutMs: 100 });
		const res = await rawRequest(proxyPort, '/api/v1/slow');
		expect(res.status).toBe(504);
		expect(JSON.parse(res.body)).toEqual({ detail: 'API unavailable', code: 'api_timeout' });
	});

	it('streams a chunked upstream response through, past the header timeout', async () => {
		respond = (_req, res) => {
			res.writeHead(200, { 'content-type': 'text/event-stream' });
			res.write('event: one\ndata: 1\n\n');
			// Second chunk AFTER timeoutMs: proves the timer is cleared once
			// the headers arrived and the stream is not cut.
			setTimeout(() => {
				if (res.destroyed) return;
				res.write('event: two\ndata: 2\n\n');
				res.end();
			}, 300);
		};
		const proxyPort = await startProxy({ timeoutMs: 150 });
		const received: string[] = [];
		await new Promise<void>((resolve, reject) => {
			const req = http.request(
				{ host: '127.0.0.1', port: proxyPort, path: '/mcp', method: 'GET' },
				(res) => {
					expect(res.statusCode).toBe(200);
					expect(res.headers['content-type']).toBe('text/event-stream');
					res.on('data', (chunk: Buffer) => received.push(chunk.toString('utf8')));
					res.once('end', () => resolve());
					res.once('error', reject);
				}
			);
			req.once('error', reject);
			req.end();
		});
		expect(received).toEqual(['event: one\ndata: 1\n\n', 'event: two\ndata: 2\n\n']);
	});

	it('aborts the upstream request when the client disconnects', async () => {
		let upstreamSocketClosed!: () => void;
		const upstreamSocketClosedPromise = new Promise<void>((resolve) => {
			upstreamSocketClosed = resolve;
		});
		// SSE-style responder: keep the response open until the socket dies.
		respond = (req, _res) => {
			(req.socket as Socket).once('close', upstreamSocketClosed);
		};
		const proxyPort = await startProxy();
		const req = http.request({ host: '127.0.0.1', port: proxyPort, path: '/mcp', method: 'GET' });
		// We destroy this request ourselves: the client then reports its dead
		// socket as an error, which is expected and must not go unhandled.
		req.once('error', () => {});
		req.end();
		await waitFor(() => captured !== undefined);
		req.destroy();
		await upstreamSocketClosedPromise;
	});
});
