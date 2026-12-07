import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import { safe } from '#lib/utils/load';

export const load: PageLoad = async ({ fetch }) => {
	const api = createApi(fetch);
	const [categories, tags] = await Promise.all([
		safe(() => api.categories.list(true)),
		safe(() => api.tags.list())
	]);
	return { categories, tags };
};
