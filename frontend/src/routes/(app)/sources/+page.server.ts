import { redirect } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';

/** `/sources` is the explorer; detail pages live under `/sources/[id]`. */
export const load: PageServerLoad = async () => {
	redirect(303, '/explorer');
};
