import { redirect } from '@sveltejs/kit';
import { ApiError } from '#lib/api/client';
import { createApi } from '#lib/api/endpoints';
import type { LayoutServerLoad } from './$types';

/**
 * Auth pages: a signed-in visitor is sent back to the app. The API being
 * down is not an error here: the login page renders anyway and the login
 * attempt itself reports the outage.
 */
export const load: LayoutServerLoad = async (event) => {
	const api = createApi((input, init) => event.fetch(input, init));
	try {
		await api.auth.me();
	} catch (error) {
		if (error instanceof ApiError) return {};
		throw error;
	}
	redirect(303, '/');
};
