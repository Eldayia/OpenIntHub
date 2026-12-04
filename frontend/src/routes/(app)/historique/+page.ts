import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import { safe } from '#lib/utils/load';

const PER_PAGE = 25;

/** Query string of the page, i.e. the filters of `GET /changes` (`''` = no filter). */
export interface HistoryFilters {
	entity_type: string;
	action: string;
	page: number;
}

function readFilters(search: URLSearchParams): HistoryFilters {
	const page = Number.parseInt(search.get('page') ?? '', 10);
	return {
		// Same bounds as the API query parameters.
		entity_type: (search.get('entity_type') ?? '').slice(0, 64),
		action: (search.get('action') ?? '').slice(0, 128),
		page: Number.isFinite(page) && page > 0 ? page : 1
	};
}

export const load: PageLoad = async ({ fetch, url }) => {
	const api = createApi(fetch);
	const filters = readFilters(url.searchParams);
	const result = await safe(() =>
		api.changes({
			entity_type: filters.entity_type || undefined,
			action: filters.action || undefined,
			page: filters.page,
			per_page: PER_PAGE
		})
	);
	return { filters, result };
};
