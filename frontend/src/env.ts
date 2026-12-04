import { defineEnvVars } from '@sveltejs/kit/env';

/**
 * Environment variables read through `$app/env/private` (server-only).
 *
 * `API_URL` is dynamic: the Docker image is built without it and reads it at
 * startup, as set by compose.yaml (`http://openint-api:8000`) or by
 * `frontend/.env` on a developer machine.
 */
export const variables = defineEnvVars({
	API_URL: {
		public: false,
		static: false,
		description:
			'Base URL of the OpenINT API, used by hooks.server.ts to forward same-origin /api/* and /mcp requests with their full path',
		schema: (value) => value?.trim() || 'http://localhost:8000'
	}
});
