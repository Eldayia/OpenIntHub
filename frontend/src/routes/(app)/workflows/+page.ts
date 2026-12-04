import type { PageLoad } from './$types';
import { createClient, unwrapList } from '#lib/api/client';
import type { WorkflowRead } from '#lib/api/types';
import { safe } from '#lib/utils/load';

/** The API caps `per_page` at 100. */
const MAX_PER_PAGE = 100;

export const load: PageLoad = async ({ fetch }) => {
	// `api.workflows.list()` reads the default page (25 rows): ask for the
	// largest one instead. Bare arrays and `{items}` pages are both tolerated.
	const workflows = await safe(async () => {
		const payload = await createClient(fetch).get<unknown>('/workflows', {
			query: { per_page: MAX_PER_PAGE }
		});
		return unwrapList<WorkflowRead>(payload);
	});
	return { workflows };
};
