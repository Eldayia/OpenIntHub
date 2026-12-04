import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import { readFilters, toParams } from '#lib/utils/filters';
import { safe } from '#lib/utils/load';

export const load: PageLoad = async ({ fetch, url }) => {
	const api = createApi(fetch);
	const filters = readFilters(url.searchParams);
	const [result, categories, tags] = await Promise.all([
		safe(() => api.sources.list(toParams(filters))),
		safe(() => api.categories.tree()),
		safe(() => api.tags.list())
	]);
	return { result, categories: categories.data ?? [], tags: tags.data ?? [] };
};
