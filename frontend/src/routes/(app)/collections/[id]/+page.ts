import { error } from '@sveltejs/kit';
import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import { safe } from '#lib/utils/load';

export const load: PageLoad = async ({ fetch, params }) => {
	const api = createApi(fetch);
	const collection = await safe(() => api.collections.get(params.id));
	if (collection.error?.status === 404) {
		error(404, 'Collection not found');
	}
	const items = collection.data?.items ?? [];
	// Names and links of the collected sources (404s are skipped by the helper).
	const sources = await safe(() => api.sources.getMany(items.map((item) => item.source_id)));
	return { collection, sources: sources.data ?? new Map() };
};
