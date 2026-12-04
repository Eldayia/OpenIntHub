import type { IncomingMessage, Server, ServerResponse } from 'node:http';

/**
 * The adapter-node request handler (`build/handler.js`): the plain Node
 * callback SvelteKit's own entry point hands every request to.
 */
export type SvelteKitHandler = (
	req: IncomingMessage,
	res: ServerResponse,
	next: () => void
) => void;

export interface ProxyServerOptions {
	/**
	 * Bare base of the API (e.g. `http://openint-api:8000`). The incoming
	 * path and query are forwarded verbatim, like src/hooks.server.ts.
	 */
	apiUrl: string;
	/** Non-proxied requests are handed to it. */
	handler: SvelteKitHandler;
	/** Milliseconds to wait for the upstream response headers. Default 60000. */
	timeoutMs?: number;
}

/**
 * HTTP server forwarding `/api` and `/mcp` to `apiUrl` and serving
 * everything else through `handler`. It exists so bodiless mutations
 * (the MCP SDKs' `DELETE /mcp`) never meet SvelteKit's CSRF gate.
 */
export declare function createProxyServer(options: ProxyServerOptions): Server;
