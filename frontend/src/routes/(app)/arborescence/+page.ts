import { createApi } from '#lib/api/endpoints';
import { safe } from '#lib/utils/load';
import { worstAvailability } from '#lib/utils/status';
import type { AvailabilityStatus, CategoryNode } from '#lib/api/types';
import type { PageLoad } from './$types';

const PER_PAGE = 100;
const BATCH = 4;

export const load: PageLoad = async ({ fetch }) => {
	const api = createApi(fetch);
	const tree = await safe(() => api.categories.tree());
	if (!tree.data) {
		return { tree, statuses: new Map<string, AvailabilityStatus | null>() };
	}

	/* Pull every source, page by page in parallel batches, to compute the
	 * worst availability per category slug. */
	const availability = new Map<string, (string | null | undefined)[]>();
	const first = await safe(() => api.sources.list({ per_page: PER_PAGE, page: 1 }));
	const sources = [...(first.data?.items ?? [])];
	const total = first.data?.total ?? sources.length;
	const pageCount = Math.max(1, Math.ceil(total / PER_PAGE));
	for (let start = 2; start <= pageCount; start += BATCH) {
		const pages = Array.from(
			{ length: Math.min(BATCH, pageCount - start + 1) },
			(_, index) => start + index
		);
		const results = await Promise.all(
			pages.map((page) => safe(() => api.sources.list({ per_page: PER_PAGE, page })))
		);
		for (const result of results) sources.push(...(result.data?.items ?? []));
	}
	for (const source of sources) {
		for (const category of source.categories) {
			const values = availability.get(category.slug);
			if (values) values.push(source.availability_status);
			else availability.set(category.slug, [source.availability_status]);
		}
	}

	/* Post-order rollup: a node shows the worst of its own sources and of
	 * every status below it. Keyed by node id, plus the synthetic root. */
	const statuses = new Map<string, AvailabilityStatus | null>();
	const roll = (node: CategoryNode): AvailabilityStatus | null => {
		const own = availability.get(node.slug) ?? [];
		const below = (node.children ?? []).map(roll);
		const worst = worstAvailability([...own, ...below]);
		statuses.set(node.id, worst);
		return worst;
	};
	const top = tree.data.map(roll);
	statuses.set('root', worstAvailability(top));

	return { tree, statuses };
};
