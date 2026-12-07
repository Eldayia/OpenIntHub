/**
 * API payload types (base: `/api/v1`). Mirrors the backend Pydantic schemas;
 * every enum is the string the API serialises.
 */

/* ------------------------------------------------------------------ enums */

export type AvailabilityStatus =
	| 'active'
	| 'degraded'
	| 'temporarily_unavailable'
	| 'manual_check_required'
	| 'restricted'
	| 'unknown';

export type MaintenanceStatus = 'maintained' | 'stale' | 'abandoned' | 'archived' | 'unknown';

export type PricingModel = 'free' | 'free_account' | 'freemium' | 'paid' | 'unknown';

export type PricingStatus = 'free_confirmed' | 'free_tier_changed' | 'paid_only' | 'unknown';

export type VerificationStatus = 'verified' | 'unverified' | 'pending' | 'failed';

export type DifficultyLevel = 'beginner' | 'intermediate' | 'advanced' | 'unknown';

export type SourceType =
	| 'web_tool'
	| 'cli'
	| 'desktop'
	| 'mobile_app'
	| 'browser_extension'
	| 'self_hostable'
	| 'api'
	| 'dataset'
	| 'documentation'
	| 'learning'
	| 'other';

export type InteractionType = 'web_ui' | 'api' | 'cli' | 'desktop' | 'mobile' | 'mixed';

export type DiscoveryOrigin = 'manual' | 'seed' | 'import' | 'hermes' | 'extension';

export type ConfidenceLevel = 'high' | 'medium' | 'low';

export type SubmissionStatus = 'pending' | 'approved' | 'rejected' | 'needs_info';

/** What approving a submission does; REST and extension submissions carry no kind (`source`). */
export type SubmissionKind = 'source' | 'update' | 'category' | 'note' | 'evidence' | 'broken';

export type SubmissionOrigin = 'manual' | 'hermes' | 'extension' | 'import';

export type CheckType = 'http' | 'functional' | 'pricing' | 'repository';

export type SourceSort =
	| 'name'
	| 'created_at'
	| 'updated_at'
	| 'popularity_score'
	| 'last_verified_at'
	| 'maintenance_status';

export type SortDir = 'asc' | 'desc';

/* --------------------------------------------------------------- shared */

export interface CategoryRef {
	id: string;
	slug: string;
	name: string;
}

export interface CategoryRead extends CategoryRef {
	name_en: string | null;
	description: string | null;
	parent_id: string | null;
	position: number;
	icon: string | null;
	is_archived: boolean;
	created_at: string;
	updated_at: string;
}

/** `GET /categories/tree` node. `source_count` includes descendants. */
export interface CategoryNode extends CategoryRead {
	source_count: number;
	children: CategoryNode[];
}

export interface TagRef {
	id: string;
	slug: string;
	name: string;
}

export interface Tag extends TagRef {
	created_at?: string;
	source_count?: number;
}

export interface Paginated<T> {
	items: T[];
	total: number;
	page: number;
	per_page: number;
}

export interface FieldError {
	field: string;
	message: string;
}

export interface ApiErrorBody {
	detail: string;
	code?: string;
	errors?: FieldError[];
}

/* --------------------------------------------------------------- sources */

export interface SourceListItem {
	id: string;
	slug: string;
	name: string;
	description: string;
	homepage_url: string;
	source_type: SourceType;
	pricing_model: PricingModel;
	difficulty_level: DifficultyLevel;
	verification_status: VerificationStatus;
	availability_status: AvailabilityStatus;
	popularity_score: number;
	is_archived: boolean;
	updated_at: string;
	categories: CategoryRef[];
	/** Present on some list endpoints, absent on the main one. */
	maintenance_status?: MaintenanceStatus;
	pricing_status?: PricingStatus;
	/** Only on search/export payloads; safe to read with a fallback. */
	open_source?: boolean | null;
	self_hostable?: boolean | null;
	account_required?: boolean | null;
	api_available?: boolean | null;
	free_api_available?: boolean | null;
	created_at?: string;
}

export interface SourceSearchItem extends SourceListItem {
	rank: number;
}

export interface SourceRead {
	id: string;
	slug: string;
	name: string;
	description: string;
	detailed_description: string;
	homepage_url: string;
	canonical_url: string | null;
	documentation_url: string | null;
	repository_url: string | null;
	pricing_url: string | null;
	api_documentation_url: string | null;
	source_type: SourceType;
	publisher: string | null;
	license: string | null;
	pricing_model: PricingModel;
	free_access_details: string | null;
	free_tier_limits: string | null;
	account_required: boolean | null;
	open_source: boolean | null;
	self_hostable: boolean | null;
	api_available: boolean | null;
	free_api_available: boolean | null;
	supported_platforms: string[];
	supported_languages: string[];
	geographical_coverage: string | null;
	difficulty_level: DifficultyLevel;
	use_cases: string[];
	usage_instructions: string | null;
	limitations: string | null;
	privacy_notes: string | null;
	legal_notes: string | null;
	interaction_type: InteractionType;
	availability_status: AvailabilityStatus;
	maintenance_status: MaintenanceStatus;
	pricing_status: PricingStatus;
	verification_status: VerificationStatus;
	last_http_check_at: string | null;
	last_functional_check_at: string | null;
	last_pricing_check_at: string | null;
	last_verified_at: string | null;
	last_repository_activity_at: string | null;
	verification_evidence: Record<string, unknown>;
	added_by: string | null;
	discovery_origin: DiscoveryOrigin;
	confidence_level: ConfidenceLevel;
	popularity_score: number;
	is_archived: boolean;
	user_modified: boolean;
	created_at: string;
	updated_at: string;
	categories: CategoryRead[];
	tags: TagRef[];
}

/** Fields accepted by `POST /sources` and `PATCH /sources/{id}`. */
export type SourceWrite = Partial<
	Pick<
		SourceRead,
		| 'name'
		| 'homepage_url'
		| 'description'
		| 'detailed_description'
		| 'canonical_url'
		| 'documentation_url'
		| 'repository_url'
		| 'pricing_url'
		| 'api_documentation_url'
		| 'source_type'
		| 'publisher'
		| 'license'
		| 'pricing_model'
		| 'free_access_details'
		| 'free_tier_limits'
		| 'account_required'
		| 'open_source'
		| 'self_hostable'
		| 'api_available'
		| 'free_api_available'
		| 'supported_platforms'
		| 'supported_languages'
		| 'geographical_coverage'
		| 'difficulty_level'
		| 'use_cases'
		| 'usage_instructions'
		| 'limitations'
		| 'privacy_notes'
		| 'legal_notes'
		| 'availability_status'
		| 'maintenance_status'
		| 'pricing_status'
		| 'verification_status'
		| 'is_archived'
	>
> & {
	categories?: string[];
	tags?: string[];
	/** Ids accepted by `POST /sources` and `PATCH /sources/{id}`. */
	category_ids?: string[];
	tag_ids?: string[];
};

/** Query string of `GET /sources`. */
export interface SourceListParams {
	page?: number;
	per_page?: number;
	q?: string;
	category_slug?: string;
	tag?: string;
	pricing_model?: PricingModel;
	availability_status?: AvailabilityStatus;
	maintenance_status?: MaintenanceStatus;
	verification_status?: VerificationStatus;
	pricing_status?: PricingStatus;
	difficulty_level?: DifficultyLevel;
	open_source?: boolean;
	self_hostable?: boolean;
	account_required?: boolean;
	api_available?: boolean;
	free_api_available?: boolean;
	source_type?: SourceType;
	discovery_origin?: DiscoveryOrigin;
	is_archived?: boolean;
	include_paid?: boolean;
	sort?: SourceSort;
	dir?: SortDir;
}

export interface Revision {
	id: string;
	source_id: string;
	revision: number;
	data: Record<string, unknown>;
	changed_by: string | null;
	change_reason: string | null;
	created_at: string;
}

export interface VerificationQueued {
	job_id: string;
	source_id: string;
	status: string;
}

/* ------------------------------------------------------------------ auth */

export interface UserRead {
	id: string;
	email: string;
	username: string;
	display_name: string;
	is_admin: boolean;
	totp_enabled: boolean;
	last_login_at: string | null;
	created_at: string;
}

export interface AuthResponse {
	user: UserRead;
	csrf_token: string;
}

export interface TotpSetupResponse {
	secret: string;
	otpauth_url: string;
}

export interface TokenRead {
	id: string;
	name: string;
	prefix: string;
	scopes: string[];
	expires_at: string | null;
	last_used_at: string | null;
	revoked_at: string | null;
	created_at: string;
}

export interface TokenCreated extends TokenRead {
	token: string;
}

/* ----------------------------------------------------------------- stats */

export interface Totals {
	sources: number;
	categories: number;
	free: number;
	open_source: number;
	recent: number;
	verified: number;
	unavailable: number;
	pricing_unknown: number;
	pending_submissions: number;
}

export interface AuditEntry {
	id: string;
	action: string;
	entity_type: string | null;
	entity_id: string | null;
	details: Record<string, unknown>;
	ip: string | null;
	user_email: string | null;
	created_at: string;
}

export interface UpcomingVerification {
	id: string;
	job_type: string;
	schedule_cron: string;
	next_run_at: string;
}

export interface Stats {
	totals: Totals;
	generated_at: string | null;
	favorites_count: number;
	recent_changes: AuditEntry[];
	upcoming_verifications: UpcomingVerification[];
}

/* ---------------------------------------------------------------- search */

export interface SearchResponse {
	query: string;
	sources: SourceSearchItem[];
	categories: (CategoryRef & { rank: number })[];
	tags: (TagRef & { rank: number })[];
}

/* ---------------------------------------------------------- collections */

export interface CollectionItemRead {
	collection_id: string;
	source_id: string;
	position: number;
	note: string | null;
	added_at: string;
}

export interface CollectionRead {
	id: string;
	slug: string;
	name: string;
	description: string;
	is_private: boolean;
	position: number;
	owner_id: string;
	created_at: string;
	updated_at: string;
	items: CollectionItemRead[];
}

export interface FavoriteRead {
	user_id: string;
	source_id: string;
	created_at: string;
}

export interface PersonalNoteRead {
	id: string;
	user_id: string;
	source_id: string | null;
	workflow_id: string | null;
	title: string;
	content: string;
	is_private: boolean;
	created_at: string;
	updated_at: string;
}

export interface NoteWrite {
	title?: string;
	content?: string;
	is_private?: boolean;
}

/* ------------------------------------------------------------- workflows */

export interface WorkflowStepRead {
	id: string;
	workflow_id: string;
	position: number;
	title: string;
	description: string;
	recommended_source_ids: string[];
	/** Sources resolved from `recommended_source_ids` (embedded by the API). */
	recommended_sources?: SourceListItem[];
	tips: string;
	precautions: string;
}

export interface WorkflowRead {
	id: string;
	slug: string;
	title: string;
	objective: string;
	prerequisites: string;
	difficulty_level: DifficultyLevel;
	is_published: boolean;
	position: number;
	created_at: string;
	updated_at: string;
	steps: WorkflowStepRead[];
}

/* ----------------------------------------------------------- submissions */

export interface SubmissionRead {
	id: string;
	submitted_by: SubmissionOrigin;
	/** Top-level kind; absent on older servers (then read `payload.kind`, default `source`). */
	kind?: SubmissionKind;
	url: string;
	name: string | null;
	payload: Record<string, unknown>;
	status: SubmissionStatus;
	reviewer_id: string | null;
	reviewed_at: string | null;
	rejection_reason: string | null;
	source_id: string | null;
	notes: string;
	created_at: string;
}

export interface SubmissionCreate {
	url: string;
	name?: string;
	category_slug?: string;
	tags?: string[];
	notes?: string;
}

/* ---------------------------------------------------- verification/jobs */

/** Shape is still settling server-side: read defensively. */
export interface VerificationRead {
	id?: string;
	source_id?: string;
	check_type?: string;
	status?: string;
	checker?: string;
	checked_at?: string | null;
	next_run_at?: string | null;
	error?: string | null;
	details?: Record<string, unknown>;
	[key: string]: unknown;
}

/** `GET /admin/jobs` row. Shape is still settling server-side. */
export interface JobRow {
	id: string;
	job_type?: string;
	name?: string;
	schedule_cron?: string;
	enabled?: boolean;
	status?: string;
	last_status?: string | null;
	config?: Record<string, unknown>;
	next_run_at?: string | null;
	last_run_at?: string | null;
	updated_at?: string | null;
	[key: string]: unknown;
}

export interface AdminUser extends UserRead {
	is_active?: boolean;
}

/** `GET /admin/tokens` row: a token plus who owns it. */
export interface AdminToken extends TokenRead {
	user_id: string;
	user_email: string;
}

export interface AdminSettings {
	hermes_write_enabled?: boolean;
	[key: string]: unknown;
}

export interface CategoryWrite {
	slug?: string;
	name?: string;
	name_en?: string | null;
	description?: string | null;
	parent_id?: string | null;
	position?: number;
	icon?: string | null;
	is_archived?: boolean;
}

export interface CollectionWrite {
	slug?: string;
	name?: string;
	description?: string;
	is_private?: boolean;
	position?: number;
}
