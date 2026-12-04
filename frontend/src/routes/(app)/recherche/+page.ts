import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import { safe } from '#lib/utils/load';

/** Minimum length the search API accepts (`q` must be 2 to 200 characters). */
const MIN_QUERY_LENGTH = 2;
const MAX_QUERY_LENGTH = 200;

export const load: PageLoad = async ({ fetch, url }) => {
	const q = (url.searchParams.get('q') ?? '').trim().slice(0, MAX_QUERY_LENGTH);
	if (q.length < MIN_QUERY_LENGTH) return { q, result: null };
	const api = createApi(fetch);
	return { q, result: await safe(() => api.search.query(q, 40)) };
};
