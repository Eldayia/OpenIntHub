import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import { safe } from '#lib/utils/load';

export const load: PageLoad = async ({ fetch }) => {
	const api = createApi(fetch);
	// Archived categories are part of the administrative view (badge + unarchive).
	return { tree: await safe(() => api.categories.tree(true)) };
};
