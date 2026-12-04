import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import type { SourceSort } from '#lib/api/types';
import { safe } from '#lib/utils/load';

const PER_PAGE = 50;

/** Sort keys accepted in the URL (`?sort=updated_at`); anything else means `created_at`. */
const SORTS: readonly SourceSort[] = ['created_at', 'updated_at'];

export const load: PageLoad = async ({ fetch, url }) => {
	const api = createApi(fetch);
	const requested = url.searchParams.get('sort') ?? '';
	const sort = (SORTS as readonly string[]).includes(requested) ? (requested as SourceSort) : 'created_at';
	const page = readPage(url.searchParams.get('page'));
	const result = await safe(() => api.sources.list({ sort, dir: 'desc', page, per_page: PER_PAGE }));
	return { sort, page, result };
};

function readPage(value: string | null): number {
	const page = Number.parseInt(value ?? '', 10);
	return Number.isFinite(page) && page > 0 ? page : 1;
}
