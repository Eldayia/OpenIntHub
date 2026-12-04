import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import { safe } from '#lib/utils/load';

/** `?status=` values; `all` leaves the filter off. */
const STATUSES = ['pending', 'approved', 'rejected', 'needs_info', 'all'] as const;
const PER_PAGE = 20;

export const load: PageLoad = async ({ fetch, url }) => {
	const api = createApi(fetch);
	const requested = url.searchParams.get('status') ?? 'pending';
	const status = (STATUSES as readonly string[]).includes(requested) ? requested : 'pending';
	const page = Math.max(1, Number(url.searchParams.get('page')) || 1);
	const result = await safe(() =>
		api.submissions.list({ status: status === 'all' ? undefined : status, page, per_page: PER_PAGE })
	);
	return { status, page, result };
};
