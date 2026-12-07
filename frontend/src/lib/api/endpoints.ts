/**
 * Every API call of the application, grouped by resource.
 *
 * `api` uses the browser `fetch`. Server load functions build their own
 * instance with `createApi(event.fetch)` so the request runs through
 * `hooks.server.ts` with the page's cookies.
 */
import {
	createClient,
	encodeSegment,
	exportUrl,
	isRecord,
	normalizeStats,
	unwrapList,
	type FetchLike
} from './client';
import type {
	AdminSettings,
	AdminToken,
	AdminUser,
	AuditEntry,
	AuthResponse,
	CategoryNode,
	CategoryRead,
	CategoryWrite,
	CollectionRead,
	CollectionWrite,
	FavoriteRead,
	JobRow,
	Paginated,
	PersonalNoteRead,
	NoteWrite,
	Revision,
	SearchResponse,
	SourceListParams,
	SourceListItem,
	SourceRead,
	SourceWrite,
	SubmissionCreate,
	SubmissionRead,
	Tag,
	TotpSetupResponse,
	TokenCreated,
	TokenRead,
	UserRead,
	VerificationQueued,
	VerificationRead,
	WorkflowRead
} from './types';

export interface ReviewDecision {
	status: 'approved' | 'rejected' | 'needs_info';
	rejection_reason?: string;
	notes?: string;
	source_id?: string;
}

export function createApi(fetchImpl?: FetchLike) {
	const http = createClient(fetchImpl);

	return {
		auth: {
			me: () => http.get<UserRead>('/auth/me', { anonymous: true }),
			login: (body: { email: string; password: string; totp_code?: string }) =>
				http.post<AuthResponse>('/auth/login', { body, anonymous: true }),
			logout: () => http.post<void>('/auth/logout'),
			totpSetup: () => http.post<TotpSetupResponse>('/auth/totp/setup'),
			totpConfirm: (code: string) => http.post<UserRead>('/auth/totp/confirm', { body: { code } }),
			totpDisable: (password: string, code: string) =>
				http.post<UserRead>('/auth/totp/disable', { body: { password, code } }),
			changePassword: (current_password: string, new_password: string) =>
				http.post<AuthResponse>('/auth/change-password', { body: { current_password, new_password } })
		},

		tokens: {
			list: () => http.get<TokenRead[]>('/tokens'),
			create: (body: { name: string; scopes: string[]; expires_at?: string | null }) =>
				http.post<TokenCreated>('/tokens', { body }),
			revoke: (id: string) => http.post<TokenRead>(`/tokens/${encodeSegment(id)}/revoke`)
		},

		sources: {
			list: (params: SourceListParams) =>
				http.get<Paginated<SourceListItem>>('/sources', { query: { ...params } }),
			get: (id: string) => http.get<SourceRead>(`/sources/${encodeSegment(id)}`),
			/**
			 * `GET /sources/{id}` for each id, at most 6 at a time (the API is
			 * rate limited). Missing sources (404) are left out of the map.
			 */
			getMany: async (ids: readonly string[]): Promise<Map<string, SourceRead>> => {
				const out = new Map<string, SourceRead>();
				const queue = [...new Set(ids)];
				const worker = async () => {
					while (queue.length > 0) {
						const id = queue.shift();
						if (id === undefined) return;
						try {
							out.set(id, await http.get<SourceRead>(`/sources/${encodeSegment(id)}`));
						} catch {
							// gone or unreadable: skipped on purpose
						}
					}
				};
				await Promise.all(Array.from({ length: Math.min(6, queue.length) }, worker));
				return out;
			},
			create: (body: SourceWrite) => http.post<SourceRead>('/sources', { body }),
			update: (id: string, body: SourceWrite) =>
				http.patch<SourceRead>(`/sources/${encodeSegment(id)}`, { body }),
			archive: (id: string) => http.post<SourceRead>(`/sources/${encodeSegment(id)}/archive`),
			history: (id: string) => http.get<Revision[]>(`/sources/${encodeSegment(id)}/history`),
			revert: (id: string, revisionId: string) =>
				http.post<SourceRead>(`/sources/${encodeSegment(id)}/revert/${encodeSegment(revisionId)}`),
			verify: (id: string) => http.post<VerificationQueued>(`/sources/${encodeSegment(id)}/verify`),
			notes: (id: string) => http.get<PersonalNoteRead[]>(`/sources/${encodeSegment(id)}/notes`),
			addNote: (id: string, body: NoteWrite & { title: string }) =>
				http.post<PersonalNoteRead>(`/sources/${encodeSegment(id)}/notes`, { body }),
			updateNote: (noteId: string, body: NoteWrite) =>
				http.patch<PersonalNoteRead>(`/notes/${encodeSegment(noteId)}`, { body }),
			deleteNote: (noteId: string) => http.delete<void>(`/notes/${encodeSegment(noteId)}`)
		},

		categories: {
			list: (includeArchived = false) =>
				http.get<CategoryRead[]>('/categories', { query: { include_archived: includeArchived } }),
			tree: (includeArchived = false) =>
				http.get<CategoryNode[]>('/categories/tree', { query: { include_archived: includeArchived } }),
			create: (body: CategoryWrite) => http.post<CategoryRead>('/categories', { body }),
			update: (id: string, body: CategoryWrite) =>
				http.patch<CategoryRead>(`/categories/${encodeSegment(id)}`, { body }),
			archive: (id: string) => http.post<CategoryRead>(`/categories/${encodeSegment(id)}/archive`),
			/** There is no dedicated endpoint: the archive flag is cleared with a PATCH. */
			unarchive: (id: string) =>
				http.patch<CategoryRead>(`/categories/${encodeSegment(id)}`, { body: { is_archived: false } })
		},

		tags: {
			list: () => http.get<Tag[]>('/tags'),
			create: (body: { name: string; slug?: string }) => http.post<Tag>('/tags', { body })
		},

		search: {
			query: (q: string, limit = 10, signal?: AbortSignal) =>
				http.get<SearchResponse>('/search', { query: { q, limit }, signal, anonymous: true })
		},

		stats: {
			get: async () => normalizeStats(await http.get<unknown>('/stats'))
		},

		collections: {
			list: async () => unwrapList<CollectionRead>(await http.get<unknown>('/collections')),
			get: (id: string) => http.get<CollectionRead>(`/collections/${encodeSegment(id)}`),
			create: (body: CollectionWrite & { name: string }) =>
				http.post<CollectionRead>('/collections', { body }),
			update: (id: string, body: CollectionWrite) =>
				http.patch<CollectionRead>(`/collections/${encodeSegment(id)}`, { body }),
			addItem: (id: string, source_id: string, note?: string) =>
				http.post(`/collections/${encodeSegment(id)}/items`, { body: { source_id, note } }),
			updateItem: (id: string, sourceId: string, body: { note?: string; position?: number }) =>
				http.patch(`/collections/${encodeSegment(id)}/items/${encodeSegment(sourceId)}`, { body }),
			removeItem: (id: string, sourceId: string) =>
				http.delete<void>(`/collections/${encodeSegment(id)}/items/${encodeSegment(sourceId)}`)
		},

		favorites: {
			/** `GET /favorites` is paginated (`{items: [...]}`); the page shape is tolerated. */
			list: async () => unwrapList<FavoriteRead>(await http.get<unknown>('/favorites')),
			add: (sourceId: string) => http.post(`/favorites/${encodeSegment(sourceId)}`),
			remove: (sourceId: string) => http.delete<void>(`/favorites/${encodeSegment(sourceId)}`)
		},

		workflows: {
			list: async () => unwrapList<WorkflowRead>(await http.get<unknown>('/workflows')),
			get: async (slug: string) => {
				const payload = await http.get<unknown>(`/workflows/${encodeSegment(slug)}`);
				return unwrapList<WorkflowRead>(payload)[0] ?? (payload as WorkflowRead);
			}
		},

		submissions: {
			/** `GET /submissions`: one page (`{items,total,page,per_page}`), bare lists tolerated. */
			list: async (params?: { status?: string; page?: number; per_page?: number }): Promise<Paginated<SubmissionRead>> => {
				const payload = await http.get<unknown>('/submissions', { query: params });
				const items = unwrapList<SubmissionRead>(payload);
				const meta = isRecord(payload) ? payload : {};
				return {
					items,
					total: toIntOr(meta.total, items.length),
					page: toIntOr(meta.page, 1),
					per_page: toIntOr(meta.per_page, items.length || 20)
				};
			},
			get: (id: string) => http.get<SubmissionRead>(`/submissions/${encodeSegment(id)}`),
			create: (body: SubmissionCreate) => http.post<SubmissionRead>('/submissions', { body }),
			approve: (id: string, body: { notes?: string; source_id?: string } = {}) =>
				http.post<SubmissionRead>(`/submissions/${encodeSegment(id)}/approve`, { body }),
			/** Backend contract: `SubmissionReject { reason }` (not `rejection_reason`). */
			reject: (id: string, body: { reason?: string; notes?: string }) =>
				http.post<SubmissionRead>(`/submissions/${encodeSegment(id)}/reject`, { body }),
			review: (id: string, body: ReviewDecision) =>
				http.post<SubmissionRead>(`/submissions/${encodeSegment(id)}/review`, { body })
		},

		verification: {
			queue: async () => unwrapList<VerificationRead>(await http.get<unknown>('/verification/queue')),
			results: async (params?: {
				source_id?: string;
				check_type?: string;
				status?: string;
				page?: number;
				per_page?: number;
			}): Promise<Paginated<VerificationRead>> => {
				const payload = await http.get<unknown>('/verification/results', { query: params });
				const items = unwrapList<VerificationRead>(payload);
				const meta = isRecord(payload) ? payload : {};
				return {
					items,
					total: toIntOr(meta.total, items.length),
					page: toIntOr(meta.page, 1),
					per_page: toIntOr(meta.per_page, 20)
				};
			}
		},

		/** `GET /changes`: the audit feed, paginated (`{items,total,page,per_page}`). */
		changes: async (params?: { page?: number; per_page?: number; entity_type?: string; action?: string }) => {
			const payload = await http.get<unknown>('/changes', { query: params });
			const items = unwrapList<AuditEntry>(payload);
			const meta = isRecord(payload) ? payload : {};
			return {
				items,
				total: toIntOr(meta.total, items.length),
				page: toIntOr(meta.page, 1),
				per_page: toIntOr(meta.per_page, items.length || 20)
			};
		},

		admin: {
			users: async (params?: { page?: number; per_page?: number; q?: string }) =>
				unwrapList<AdminUser>(await http.get<unknown>('/admin/users', { query: params })),
			/** Mirrors `AdminUserCreate` (`extra="forbid"` server-side: no `username`). */
			createUser: (body: {
				email: string;
				password: string;
				display_name?: string;
				is_admin?: boolean;
			}) => http.post<AdminUser>('/admin/users', { body }),
			updateUser: (
				id: string,
				body: { is_active?: boolean; is_admin?: boolean; display_name?: string; password?: string }
			) => http.patch<AdminUser>(`/admin/users/${encodeSegment(id)}`, { body }),
			jobs: async () => unwrapList<JobRow>(await http.get<unknown>('/admin/jobs')),
			updateJob: (id: string, body: { enabled?: boolean; schedule_cron?: string }) =>
				http.patch<JobRow>(`/admin/jobs/${encodeSegment(id)}`, { body }),
			getSettings: async () => (await http.get<AdminSettings>('/admin/settings')) ?? {},
			updateSettings: (body: AdminSettings) => http.patch<AdminSettings>('/admin/settings', { body }),
			/** Every token of every user (`GET /admin/tokens`), administrator only. */
			tokens: async () => unwrapList<AdminToken>(await http.get<unknown>('/admin/tokens')),
			revokeToken: (id: string) => http.post<AdminToken>(`/admin/tokens/${encodeSegment(id)}/revoke`)
		},

		imp: {
			preview: (body: { format: string; content: string }) => http.post<Record<string, unknown>>('/import/preview', { body }),
			run: (body: { format: string; content: string }) => http.post<Record<string, unknown>>('/import', { body })
		},

		exportUrl
	};
}

export type Api = ReturnType<typeof createApi>;

function toIntOr(value: unknown, fallback: number): number {
	return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}

export const api = createApi();
