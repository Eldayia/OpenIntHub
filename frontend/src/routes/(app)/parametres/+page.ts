import { createApi } from '#lib/api/endpoints';
import { safe } from '#lib/utils/load';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch }) => {
	const api = createApi(fetch);
	const [user, tokens] = await Promise.all([safe(() => api.auth.me()), safe(() => api.tokens.list())]);
	return { user, tokens };
};
