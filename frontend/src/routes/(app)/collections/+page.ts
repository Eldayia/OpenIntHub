import type { PageLoad } from './$types';
import { createApi } from '#lib/api/endpoints';
import { safe } from '#lib/utils/load';

export const load: PageLoad = async ({ fetch }) => {
	const api = createApi(fetch);
	return { result: await safe(() => api.collections.list()) };
};
