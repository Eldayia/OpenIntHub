import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import { safe } from '#lib/utils/load';

export const load: PageLoad = async ({ fetch, params }) => {
	const api = createApi(fetch);
	return { workflow: await safe(() => api.workflows.get(params.slug)) };
};
