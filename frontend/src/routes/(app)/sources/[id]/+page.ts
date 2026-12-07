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
	const [history, favorites, notes, categories, tags] = await Promise.all([
		safe(() => api.sources.history(params.id)),
		safe(() => api.favorites.list()),
		safe(() => api.sources.notes(params.id)),
		// Pickers' data for the edit form (`SourceForm` in edit mode).
		safe(() => api.categories.list(true)),
		safe(() => api.tags.list())
	]);
	return {
		source,
		history,
		notes,
		categories,
		tags,
		favorite: favorites.data?.some((entry) => entry.source_id === params.id) ?? false
	};
};
