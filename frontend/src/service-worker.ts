/// <reference types="@sveltejs/kit" />
/**
 * Service worker of OpenINT Hub (PWA shell).
 *
 * Strategy per request kind:
 * - `/api/*`: network only. The API is authenticated and always live; nothing
 *   from it is ever stored in a cache.
 * - immutable build files (content-hashed by Vite): cache first.
 * - other static assets (favicon, manifest, offline page): cache first, then
 *   refreshed in the background (stale-while-revalidate).
 * - page navigations: network first, falling back to the offline page so the
 *   user gets a clear message instead of the browser error screen.
 */
import { assets, immutable } from '$app/manifest';
import { self } from '$app/service-worker';

const OFFLINE_PATH = '/offline.html';

/** Deterministic cache name derived from the build output. */
const BUILD_ID = hash([...immutable.map((file) => file.path), ...assets.map((file) => file.path)].join('|'));
const SHELL_CACHE = `openint-shell-${BUILD_ID}`;
const CURRENT_CACHES = [SHELL_CACHE];

const IMMUTABLE = new Set<string>(immutable.map((file) => file.path));
const STATIC_ASSETS = new Set<string>(assets.map((file) => file.path));

self.addEventListener('install', (event) => {
	event.waitUntil(
		caches
			.open(SHELL_CACHE)
			.then((cache) => cache.addAll([...IMMUTABLE, ...STATIC_ASSETS]))
			.then(() => self.skipWaiting())
	);
});

self.addEventListener('activate', (event) => {
	event.waitUntil(
		caches
			.keys()
			.then((keys) => Promise.all(keys.filter((key) => !CURRENT_CACHES.includes(key)).map((key) => caches.delete(key))))
			.then(() => self.clients.claim())
	);
});

self.addEventListener('fetch', (event) => {
	const { request } = event;
	if (request.method !== 'GET') return;

	const url = new URL(request.url);
	if (url.origin !== self.location.origin) return;

	// The API (and its cookies) never transits through a cache.
	if (url.pathname.startsWith('/api/')) return;

	const path = url.pathname;

	if (request.mode === 'navigate') {
		event.respondWith(handleNavigation(request));
		return;
	}

	if (IMMUTABLE.has(path)) {
		event.respondWith(cacheFirst(request, SHELL_CACHE));
		return;
	}

	if (STATIC_ASSETS.has(path)) {
		event.respondWith(staleWhileRevalidate(request, SHELL_CACHE));
	}
});

async function handleNavigation(request: Request): Promise<Response> {
	try {
		return await fetch(request);
	} catch {
		const cache = await caches.open(SHELL_CACHE);
		const offline = await cache.match(OFFLINE_PATH);
		return (
			offline ??
			new Response('OpenINT Hub is offline.', {
				status: 503,
				headers: { 'content-type': 'text/plain; charset=utf-8' }
			})
		);
	}
}

async function cacheFirst(request: Request, cacheName: string): Promise<Response> {
	const cache = await caches.open(cacheName);
	const cached = await cache.match(request);
	if (cached) return cached;
	const response = await fetch(request);
	if (response.ok) await cache.put(request, response.clone());
	return response;
}

async function staleWhileRevalidate(request: Request, cacheName: string): Promise<Response> {
	const cache = await caches.open(cacheName);
	const cached = await cache.match(request);
	const network = fetch(request)
		.then((response) => {
			if (response.ok) void cache.put(request, response.clone());
			return response;
		})
		.catch(() => undefined);
	if (cached) {
		// Refresh in the background, answer with the cached copy right away.
		void network;
		return cached;
	}
	return (await network) ?? new Response('', { status: 504 });
}

/** djb2, base 36: good enough to version a cache name. */
function hash(input: string): string {
	let h = 5381;
	for (let i = 0; i < input.length; i++) h = ((h << 5) + h + input.charCodeAt(i)) | 0;
	return (h >>> 0).toString(36);
}
