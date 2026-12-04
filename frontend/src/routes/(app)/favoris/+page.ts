import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import { createClient, isRecord, unwrapList } from '#lib/api/client';
import type { FavoriteRead } from '#lib/api/types';
import { safe } from '#lib/utils/load';

/** The API caps `per_page` at 100. */
const MAX_PER_PAGE = 100;

export const load: PageLoad = async ({ fetch }) => {
	const api = createApi(fetch);
	// `api.favorites.list()` reads the default page (25 rows): ask for the
	// largest one instead.
	const favorites = await safe(async () => {
		const payload = await createClient(fetch).get<unknown>('/favorites', {
			query: { per_page: MAX_PER_PAGE }
		});
		const items = unwrapList<FavoriteRead>(payload);
		return { items, total: isRecord(payload) && typeof payload.total === 'number' ? payload.total : items.length };
	});
	const entries = favorites.data?.items ?? [];
	// `GET /favorites` only carries source ids: each source is read separately
	// (6 at a time); a source that no longer exists is left out of the map.
	const byId = await api.sources.getMany(entries.map((entry) => entry.source_id));
	// Newest favorite first, like the API order.
	const sources = entries.flatMap((entry) => {
		const source = byId.get(entry.source_id);
		return source ? [source] : [];
	});
	return {
		favorites,
		sources,
		/** Favorites pointing at a source that no longer exists. */
		missing: entries.length - sources.length,
		/** Favorites beyond the largest page (not listed). */
		hidden: Math.max(0, (favorites.data?.total ?? 0) - entries.length)
	};
};
