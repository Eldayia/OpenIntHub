import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import type { SourceListParams } from '#lib/api/types';
import { safe } from '#lib/utils/load';

/** The API caps `per_page` at 100. */
const PER_PAGE = 100;

export const load: PageLoad = async ({ fetch }) => {
	const api = createApi(fetch);
	// The three tabs are read at once: switching is immediate and each `total`
	// feeds its tab label. Beyond one page, the explorer lists everything.
	const list = (filter: SourceListParams) =>
		safe(() => api.sources.list({ ...filter, per_page: PER_PAGE }));
	const [manual, unverified, pricing] = await Promise.all([
		list({ availability_status: 'manual_check_required' }),
		list({ verification_status: 'unverified' }),
		list({ pricing_status: 'unknown' })
	]);
	return { manual, unverified, pricing };
};
