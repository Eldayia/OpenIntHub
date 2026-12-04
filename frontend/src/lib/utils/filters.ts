/**
 * Explorer filters: the URL query string is the single source of truth, so a
 * filtered view can be bookmarked, shared and restored with the back button.
 */
import type {
	AvailabilityStatus,
	DifficultyLevel,
	DiscoveryOrigin,
	MaintenanceStatus,
	PricingModel,
	PricingStatus,
	SourceListParams,
	SourceSort,
	SourceType,
	SortDir,
	VerificationStatus
} from '../api/types';
import {
	AVAILABILITY_STATUSES,
	DIFFICULTY_LEVELS,
	DISCOVERY_ORIGINS,
	MAINTENANCE_STATUSES,
	PRICING_MODELS,
	PRICING_STATUSES,
	SOURCE_SORTS,
	SOURCE_TYPES,
	VERIFICATION_STATUSES
} from './status';

/** `''` means "no filter". */
export interface ExplorerFilters {
	q: string;
	category_slug: string;
	tag: string;
	pricing_model: PricingModel | '';
	availability_status: AvailabilityStatus | '';
	maintenance_status: MaintenanceStatus | '';
	verification_status: VerificationStatus | '';
	pricing_status: PricingStatus | '';
	difficulty_level: DifficultyLevel | '';
	source_type: SourceType | '';
	discovery_origin: DiscoveryOrigin | '';
	open_source: boolean | undefined;
	self_hostable: boolean | undefined;
	account_required: boolean | undefined;
	api_available: boolean | undefined;
	free_api_available: boolean | undefined;
	is_archived: boolean | undefined;
	include_paid: boolean;
	sort: SourceSort;
	dir: SortDir;
	page: number;
	per_page: number;
}

export const EXPLORER_KEYS = [
	'q',
	'category_slug',
	'tag',
	'pricing_model',
	'availability_status',
	'maintenance_status',
	'verification_status',
	'pricing_status',
	'difficulty_level',
	'source_type',
	'discovery_origin',
	'open_source',
	'self_hostable',
	'account_required',
	'api_available',
	'free_api_available',
	'is_archived',
	'include_paid',
	'sort',
	'dir',
	'page',
	'per_page'
] as const;

export const DEFAULT_SORT: SourceSort = 'name';
export const DEFAULT_DIR: SortDir = 'asc';
export const DEFAULT_PER_PAGE = 24;

type SearchLike = { get(key: string): string | null };

export function emptyFilters(): ExplorerFilters {
	return readFilters(new URLSearchParams());
}

function pick<T extends string>(value: string, allowed: readonly T[]): T | '' {
	return (allowed as readonly string[]).includes(value) ? (value as T) : '';
}

export function readFilters(search: SearchLike): ExplorerFilters {
	const text = (key: string) => search.get(key) ?? '';
	const bool = (key: string) => {
		const value = search.get(key);
		return value === 'true' ? true : value === 'false' ? false : undefined;
	};
	const int = (key: string, fallback: number) => {
		const value = Number.parseInt(search.get(key) ?? '', 10);
		return Number.isFinite(value) && value > 0 ? value : fallback;
	};
	return {
		q: text('q'),
		category_slug: text('category_slug'),
		tag: text('tag'),
		pricing_model: pick(text('pricing_model'), PRICING_MODELS),
		availability_status: pick(text('availability_status'), AVAILABILITY_STATUSES),
		maintenance_status: pick(text('maintenance_status'), MAINTENANCE_STATUSES),
		verification_status: pick(text('verification_status'), VERIFICATION_STATUSES),
		pricing_status: pick(text('pricing_status'), PRICING_STATUSES),
		difficulty_level: pick(text('difficulty_level'), DIFFICULTY_LEVELS),
		source_type: pick(text('source_type'), SOURCE_TYPES),
		discovery_origin: pick(text('discovery_origin'), DISCOVERY_ORIGINS),
		open_source: bool('open_source'),
		self_hostable: bool('self_hostable'),
		account_required: bool('account_required'),
		api_available: bool('api_available'),
		free_api_available: bool('free_api_available'),
		is_archived: bool('is_archived'),
		include_paid: search.get('include_paid') === 'true',
		sort: pick(text('sort'), SOURCE_SORTS) || DEFAULT_SORT,
		dir: text('dir') === 'desc' ? 'desc' : DEFAULT_DIR,
		page: int('page', 1),
		per_page: int('per_page', DEFAULT_PER_PAGE)
	};
}

/** API query params (empty strings and `undefined` are dropped by the client). */
export function toParams(filters: ExplorerFilters): SourceListParams {
	return {
		q: filters.q,
		category_slug: filters.category_slug,
		tag: filters.tag,
		pricing_model: filters.pricing_model || undefined,
		availability_status: filters.availability_status || undefined,
		maintenance_status: filters.maintenance_status || undefined,
		verification_status: filters.verification_status || undefined,
		pricing_status: filters.pricing_status || undefined,
		difficulty_level: filters.difficulty_level || undefined,
		source_type: filters.source_type || undefined,
		discovery_origin: filters.discovery_origin || undefined,
		open_source: filters.open_source,
		self_hostable: filters.self_hostable,
		account_required: filters.account_required,
		api_available: filters.api_available,
		free_api_available: filters.free_api_available,
		is_archived: filters.is_archived,
		include_paid: filters.include_paid,
		sort: filters.sort,
		dir: filters.dir,
		page: filters.page,
		per_page: filters.per_page
	};
}

/** Number of filters that narrow the list (sorting and paging excluded). */
export function countActive(filters: ExplorerFilters): number {
	let n = 0;
	for (const key of EXPLORER_KEYS) {
		if (key === 'sort' || key === 'dir' || key === 'page' || key === 'per_page' || key === 'include_paid') continue;
		const value = filters[key];
		if (value === undefined || value === null || value === '') continue;
		n++;
	}
	return n;
}

/** Same URL with the filter keys replaced by `filters` (others untouched). */
export function filtersToUrl(filters: ExplorerFilters, current: URL): string {
	const next = new URL(current);
	for (const key of EXPLORER_KEYS) {
		const value = filters[key];
		if (value === undefined || value === null || value === '') {
			next.searchParams.delete(key);
		} else {
			next.searchParams.set(key, String(value));
		}
	}
	return `${next.pathname}${next.search}${next.hash}`;
}
