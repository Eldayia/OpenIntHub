import { error } from '@sveltejs/kit';
import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import { safe } from '#lib/utils/load';

export const load: PageLoad = async ({ fetch, params }) => {
	const api = createApi(fetch);
	const source = await safe(() => api.sources.get(params.id));
	if (source.error?.status === 404) {
		error(404, 'Source not found');
	}
	const [history, favorites, notes] = await Promise.all([
		safe(() => api.sources.history(params.id)),
		safe(() => api.favorites.list()),
		safe(() => api.sources.notes(params.id))
	]);
	return {
		source,
		history,
		notes,
		favorite: favorites.data?.some((entry) => entry.source_id === params.id) ?? false
	};
};
