import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import { safe } from '#lib/utils/load';

export const load: PageLoad = async ({ fetch }) => {
	const api = createApi(fetch);
	// Every section is 404-tolerant: the routers may not be deployed yet.
	const [users, jobs, tokens, settings] = await Promise.all([
		safe(() => api.admin.users({ per_page: 100 })),
		safe(() => api.admin.jobs()),
		safe(() => api.admin.tokens()),
		safe(() => api.admin.getSettings())
	]);
	return { users, jobs, tokens, settings };
};
