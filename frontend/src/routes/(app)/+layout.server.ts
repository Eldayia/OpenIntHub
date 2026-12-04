import { redirect } from '@sveltejs/kit';
import { ApiError } from '#lib/api/client';
import { createApi } from '#lib/api/endpoints';
import type { LayoutServerLoad } from './$types';

/**
 * Every page of the app group requires a session: `GET /auth/me` is read on
 * the server (through `event.fetch`, i.e. the proxy in `hooks.server.ts`) and
 * an anonymous visitor is redirected to the login page. An unreachable API is
 * not fatal: `apiDown` lets the layout show a banner and pages render their
 * own "unavailable" state.
 */
export const load: LayoutServerLoad = async (event) => {
	const api = createApi((input, init) => event.fetch(input, init));
	try {
		const user = await api.auth.me();
		return { user, apiDown: false };
	} catch (error) {
		if (!(error instanceof ApiError)) throw error;
		if (error.status === 401) {
			const returnTo = encodeURIComponent(event.url.pathname + event.url.search);
			redirect(303, `/login?redirectTo=${returnTo}`);
		}
		return { user: null, apiDown: true };
	}
};
