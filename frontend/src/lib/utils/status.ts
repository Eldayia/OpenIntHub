/**
 * Enum metadata: option lists for the filters, and per-value label key,
 * colour tone and severity for chips and dots.
 */
import type {
	AvailabilityStatus,
	DifficultyLevel,
	DiscoveryOrigin,
	InteractionType,
	MaintenanceStatus,
	PricingModel,
	PricingStatus,
	SourceSort,
	SourceType,
	VerificationStatus
} from '../api/types';

export const AVAILABILITY_STATUSES = [
	'active',
	'degraded',
	'temporarily_unavailable',
	'manual_check_required',
	'restricted',
	'unknown'
] as const satisfies readonly AvailabilityStatus[];

export const MAINTENANCE_STATUSES = ['maintained', 'stale', 'abandoned', 'archived', 'unknown'] as const satisfies readonly MaintenanceStatus[];

export const PRICING_MODELS = ['free', 'free_account', 'freemium', 'paid', 'unknown'] as const satisfies readonly PricingModel[];

export const PRICING_STATUSES = ['free_confirmed', 'free_tier_changed', 'paid_only', 'unknown'] as const satisfies readonly PricingStatus[];

export const VERIFICATION_STATUSES = ['verified', 'unverified', 'pending', 'failed'] as const satisfies readonly VerificationStatus[];

export const DIFFICULTY_LEVELS = ['beginner', 'intermediate', 'advanced', 'unknown'] as const satisfies readonly DifficultyLevel[];

export const SOURCE_TYPES = [
	'web_tool',
	'cli',
	'desktop',
	'mobile_app',
	'browser_extension',
	'self_hostable',
	'api',
	'dataset',
	'documentation',
	'learning',
	'other'
] as const satisfies readonly SourceType[];

export const DISCOVERY_ORIGINS = ['manual', 'seed', 'import', 'hermes', 'extension'] as const satisfies readonly DiscoveryOrigin[];

export const INTERACTION_TYPES = ['web_ui', 'api', 'cli', 'desktop', 'mobile', 'mixed'] as const satisfies readonly InteractionType[];

/** Scopes accepted by `POST /tokens` (`admin` implies every other one). */
export const TOKEN_SCOPES = [
	'sources:read',
	'sources:write',
	'collections:read',
	'collections:write',
	'submissions:read',
	'submissions:write',
	'stats:read',
	'admin'
] as const;

export type TokenScope = (typeof TOKEN_SCOPES)[number];

/** Label key of a scope (colons are not welcome in i18n keys). */
export function tokenScopeKey(scope: string): string {
	return `settings.tokens.scope.${scope.replace(':', '_')}`;
}

export const SOURCE_SORTS = [
	'name',
	'created_at',
	'updated_at',
	'popularity_score',
	'last_verified_at',
	'maintenance_status'
] as const satisfies readonly SourceSort[];

export type Tone = 'success' | 'info' | 'warning' | 'danger' | 'muted' | 'accent';

export interface StatusMeta {
	/** i18n key of the label. */
	labelKey: string;
	tone: Tone;
	/** Higher is worse; used to aggregate a category from its sources. */
	severity: number;
}

const UNKNOWN_META: StatusMeta = { labelKey: 'status.unknown', tone: 'muted', severity: 0 };

function meta(prefix: string, entries: Record<string, [Tone, number]>): Record<string, StatusMeta> {
	const out: Record<string, StatusMeta> = {};
	for (const [value, [tone, severity]] of Object.entries(entries)) {
		out[value] = { labelKey: `${prefix}.${value}`, tone, severity };
	}
	return out;
}

export const availabilityMeta: Record<string, StatusMeta> = meta('status.availability', {
	active: ['success', 1],
	degraded: ['warning', 3],
	temporarily_unavailable: ['danger', 5],
	manual_check_required: ['warning', 4],
	restricted: ['danger', 5],
	unknown: ['muted', 2]
});

export const maintenanceMeta: Record<string, StatusMeta> = meta('status.maintenance', {
	maintained: ['success', 1],
	stale: ['warning', 3],
	abandoned: ['danger', 5],
	archived: ['muted', 2],
	unknown: ['muted', 2]
});

export const pricingModelMeta: Record<string, StatusMeta> = meta('status.pricingModel', {
	free: ['success', 1],
	free_account: ['info', 2],
	freemium: ['warning', 3],
	paid: ['danger', 4],
	unknown: ['muted', 2]
});

export const pricingStatusMeta: Record<string, StatusMeta> = meta('status.pricingStatus', {
	free_confirmed: ['success', 1],
	free_tier_changed: ['warning', 3],
	paid_only: ['danger', 4],
	unknown: ['muted', 2]
});

export const verificationMeta: Record<string, StatusMeta> = meta('status.verification', {
	verified: ['success', 1],
	unverified: ['muted', 2],
	pending: ['info', 2],
	failed: ['danger', 4]
});

export const difficultyMeta: Record<string, StatusMeta> = meta('status.difficulty', {
	beginner: ['success', 1],
	intermediate: ['info', 2],
	advanced: ['warning', 3],
	unknown: ['muted', 2]
});

export const sourceTypeMeta: Record<string, StatusMeta> = meta('status.sourceType', {
	web_tool: ['info', 1],
	cli: ['accent', 1],
	desktop: ['accent', 1],
	mobile_app: ['accent', 1],
	browser_extension: ['accent', 1],
	self_hostable: ['accent', 1],
	api: ['accent', 1],
	dataset: ['accent', 1],
	documentation: ['muted', 1],
	learning: ['muted', 1],
	other: ['muted', 1]
});

export const submissionStatusMeta: Record<string, StatusMeta> = meta('status.submission', {
	pending: ['info', 2],
	approved: ['success', 1],
	rejected: ['danger', 3],
	needs_info: ['warning', 3]
});

export const discoveryOriginMeta: Record<string, StatusMeta> = meta('status.discoveryOrigin', {
	manual: ['accent', 1],
	seed: ['muted', 1],
	import: ['muted', 1],
	hermes: ['info', 1],
	extension: ['info', 1]
});

export type StatusKind =
	| 'availability'
	| 'maintenance'
	| 'pricingModel'
	| 'pricingStatus'
	| 'verification'
	| 'difficulty'
	| 'sourceType'
	| 'submission'
	| 'discoveryOrigin';

const TABLES: Record<StatusKind, Record<string, StatusMeta>> = {
	availability: availabilityMeta,
	maintenance: maintenanceMeta,
	pricingModel: pricingModelMeta,
	pricingStatus: pricingStatusMeta,
	verification: verificationMeta,
	difficulty: difficultyMeta,
	sourceType: sourceTypeMeta,
	submission: submissionStatusMeta,
	discoveryOrigin: discoveryOriginMeta
};

/** Tolerant lookup: unknown or missing values fall back to the "unknown" chip. */
export function statusMeta(kind: StatusKind, value: string | null | undefined): StatusMeta {
	if (!value) return UNKNOWN_META;
	return TABLES[kind][value] ?? { ...UNKNOWN_META, labelKey: `status.${kind}.unknown` };
}

/** Tailwind dot colour classes; written out so Tailwind keeps them. */
export function toneDotClass(tone: Tone): string {
	switch (tone) {
		case 'success':
			return 'bg-success';
		case 'info':
			return 'bg-info';
		case 'warning':
			return 'bg-warning';
		case 'danger':
			return 'bg-danger';
		case 'accent':
			return 'bg-accent';
		default:
			return 'bg-muted';
	}
}

export function toneTextClass(tone: Tone): string {
	switch (tone) {
		case 'success':
			return 'text-success';
		case 'info':
			return 'text-info';
		case 'warning':
			return 'text-warning';
		case 'danger':
			return 'text-danger';
		case 'accent':
			return 'text-accent';
		default:
			return 'text-muted';
	}
}

/** The most severe availability among `values` (what a category dot shows). */
export function worstAvailability(values: Iterable<string | null | undefined>): AvailabilityStatus | null {
	let worst: AvailabilityStatus | null = null;
	let severity = -1;
	for (const value of values) {
		if (!value) continue;
		const s = availabilityMeta[value]?.severity ?? 0;
		if (s > severity) {
			severity = s;
			worst = value as AvailabilityStatus;
		}
	}
	return worst;
}
