<script lang="ts">
	import { goto, refreshAll } from '$app/navigation';
	import { Check, ExternalLink, Plus, TriangleExclamationPoint, X } from '@lucide/svelte';
	import type { PageData } from './$types';
	import { api } from '#lib/api/endpoints';
	import type { DiscoveryOrigin, SubmissionKind, SubmissionRead } from '#lib/api/types';
	import { auth } from '#lib/stores/auth.svelte';
	import { t, intlLocale } from '#lib/i18n/index.svelte';
	import { toast } from '#lib/stores/toast.svelte';
	import { useAction } from '#lib/utils/action.svelte';
	import { formatDate, formatDateTime, hostname, isValidDate } from '#lib/utils/format';
	import { DISCOVERY_ORIGINS } from '#lib/utils/status';
	import { isNotFound } from '#lib/utils/load';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import Tabs from '#lib/components/Tabs.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import StatusChip from '#lib/components/StatusChip.svelte';
	import DetailField from '#lib/components/DetailField.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import Modal from '#lib/components/Modal.svelte';

	let { data }: { data: PageData } = $props();

	const action = useAction();
	const locale = $derived(intlLocale());

	const tabs = [
		{ value: 'pending', labelKey: 'suggestions.filter.pending' },
		{ value: 'approved', labelKey: 'suggestions.filter.approved' },
		{ value: 'rejected', labelKey: 'suggestions.filter.rejected' },
		{ value: 'all', labelKey: 'suggestions.filter.all' }
	];

	/** Every kind the backend reviews; the REST intake and the extension submit plain `source`s. */
	const SUBMISSION_KINDS = ['source', 'update', 'category', 'note', 'evidence', 'broken'] as const;

	/** Chip tone per kind: neutral, except the two that change or flag an existing source. */
	const KIND_CHIP: Record<SubmissionKind, string> = {
		source: 'chip-muted',
		update: 'chip-accent',
		category: 'chip-muted',
		note: 'chip-muted',
		evidence: 'chip-muted',
		broken: 'chip-warning'
	};

	/** The top-level kind wins; older servers only expose it inside the payload. */
	function kindOf(submission: Pick<SubmissionRead, 'kind' | 'payload'>): SubmissionKind {
		const raw = submission.kind ?? submission.payload?.kind;
		return typeof raw === 'string' && (SUBMISSION_KINDS as readonly string[]).includes(raw)
			? (raw as SubmissionKind)
			: 'source';
	}

	const submissions = $derived(data.result.data);
	const pages = $derived(submissions ? Math.max(1, Math.ceil(submissions.total / submissions.per_page)) : 1);

	function go(status: string, page = 1) {
		void goto(`/suggestions?status=${status}${page > 1 ? `&page=${page}` : ''}`, { reset: false });
	}

	/** `submitted_by` carries the discovery origin (defensive: any string is shown as is). */
	function originLabel(value: string): string {
		return (DISCOVERY_ORIGINS as readonly string[]).includes(value)
			? t(`status.discoveryOrigin.${value as DiscoveryOrigin}`)
			: value;
	}

	/** Only a `source` proposal duplicates a catalog source: the other kinds reuse the URL of their target. */
	function duplicateOf(submission: Pick<SubmissionRead, 'payload'>): string | null {
		if (kindOf(submission) !== 'source') return null;
		const value = submission.payload?.duplicate_of;
		return typeof value === 'string' && value ? value : null;
	}

	/** A non-empty string from the payload, else `''`. */
	function str(payload: Record<string, unknown> | undefined, key: string): string {
		const value = payload?.[key];
		return typeof value === 'string' ? value.trim() : '';
	}

	/** Text of a payload value; `json` marks a structure to show in a `<pre>`. */
	function valueOf(value: unknown): { text: string; json: boolean } {
		if (value === null || value === undefined || value === '') return { text: '', json: false };
		if (typeof value === 'boolean') {
			return { text: t(value ? 'source.field.yes' : 'source.field.no'), json: false };
		}
		if (typeof value === 'object') return { text: JSON.stringify(value, null, 2), json: true };
		return { text: String(value), json: false };
	}

	/** `payload.tags` when it is a list of strings (rendered as badges). */
	function tagsOf(payload: Record<string, unknown> | undefined): string[] {
		const value = payload?.tags;
		return Array.isArray(value) && value.every((item) => typeof item === 'string') ? (value as string[]) : [];
	}

	/** The parent of a category proposal: its slug, else the id the tool recorded. */
	function parentOf(payload: Record<string, unknown> | undefined): string {
		return str(payload, 'parent_slug') || str(payload, 'parent_id');
	}

	/** `observed_at` is recorded verbatim: formatted when it parses as a date, shown as is otherwise. */
	function observedAt(payload: Record<string, unknown> | undefined): string {
		const value = str(payload, 'observed_at');
		if (!isValidDate(value)) return value;
		return value.length <= 10 ? formatDate(value, locale) : formatDateTime(value, locale);
	}

	/** Source the submission acts on: set by the review, or carried by the payload until then. */
	function sourceIdOf(submission: SubmissionRead): string | null {
		if (submission.source_id) return submission.source_id;
		const kind = kindOf(submission);
		return kind === 'source' || kind === 'category' ? null : str(submission.payload, 'source_id') || null;
	}

	/** Modal title: the submission name, else the host of its URL (the slug for a category). */
	function titleOf(submission: SubmissionRead): string {
		if (submission.name) return submission.name;
		return kindOf(submission) === 'category' ? str(submission.payload, 'slug') : hostname(submission.url);
	}

	/** One-line preview under the name (table rows): what the submission proposes. */
	function hintOf(submission: SubmissionRead): string {
		const payload = submission.payload ?? {};
		switch (kindOf(submission)) {
			case 'update':
				return t('suggestions.hint.update', {
					field: str(payload, 'field'),
					value: valueOf(payload.value).text.replace(/\s+/g, ' ')
				});
			case 'category': {
				const parent = parentOf(payload);
				return parent ? t('suggestions.hint.category', { parent }) : '';
			}
			case 'note':
				return str(payload, 'note');
			case 'broken':
				return str(payload, 'reason');
			case 'evidence': {
				const note = str(payload, 'note');
				if (note) return note;
				const evidence = payload.evidence;
				return typeof evidence === 'object' && evidence !== null
					? Object.keys(evidence).slice(0, 3).join(', ')
					: '';
			}
			default:
				return '';
		}
	}

	/* --------------------------------------------------------- detail modal */
	let detail = $state<SubmissionRead | null>(null);

	const detailTitle = $derived(detail ? titleOf(detail) || t('common.untitled') : t('common.untitled'));

	/** The raw payload, collapsed under the kind summary (`kind` is the chip, `duplicate_of` the warning). */
	const payloadEntries = $derived.by(() => {
		if (!detail) return [];
		const out: { label: string; value: string }[] = [];
		for (const [key, value] of Object.entries(detail.payload ?? {})) {
			if (key === 'duplicate_of' || key === 'kind') continue;
			const text =
				value === null || value === undefined || value === ''
					? ''
					: typeof value === 'object'
						? JSON.stringify(value)
						: String(value);
			out.push({ label: key.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()), value: text });
		}
		return out;
	});

	/* ---------------------------------------------------------- admin review */
	let approving = $state<SubmissionRead | null>(null);
	let rejecting = $state<SubmissionRead | null>(null);
	let rejectReason = $state('');
	let rejectError = $state('');

	/** The kind-specific question, then what approving will do. */
	const approveMessage = $derived.by(() => {
		const kind = approving ? kindOf(approving) : 'source';
		return `${t(`suggestions.approveQuestion.${kind}`)} ${t(`suggestions.approveEffect.${kind}`)}`;
	});

	function openReject(submission: SubmissionRead) {
		rejecting = submission;
		rejectReason = '';
		rejectError = '';
	}

	function approve() {
		const submission = approving;
		if (!submission) return;
		void action.run('approve', async () => {
			await api.submissions.approve(submission.id);
			approving = null;
			detail = null;
			toast.success(t('suggestions.approved'));
			await refreshAll();
		});
	}

	function reject(event: SubmitEvent) {
		event.preventDefault();
		const submission = rejecting;
		if (!submission) return;
		if (!rejectReason.trim()) {
			rejectError = t('suggestions.reasonRequired');
			return;
		}
		void action.run('reject', async () => {
			await api.submissions.reject(submission.id, { reason: rejectReason.trim() });
			rejecting = null;
			detail = null;
			toast.success(t('suggestions.rejected'));
			await refreshAll();
		});
	}
</script>

<svelte:head>
	<title>{t('suggestions.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('suggestions.title')} subtitle={t('suggestions.subtitle')}>
	{#snippet children()}
		<Tabs tabs={tabs} value={data.status} onchange={(value) => go(value)} label={t('common.status')} />
	{/snippet}
	{#snippet actions()}
		<a class="btn btn-primary" href="/sources/nouveau">
			<Plus class="size-4" aria-hidden="true" />
			{t('sources.new.action')}
		</a>
	{/snippet}
</PageHeader>

{#if data.result.error}
	{#if isNotFound(data.result.error)}
		<FeatureUnavailable message={t('suggestions.unavailable')} />
	{:else}
		<ApiDown />
	{/if}
{:else if !submissions}
	<p class="text-sm text-text-muted">{t('suggestions.loading')}</p>
{:else if submissions.items.length === 0}
	<EmptyState
		title={data.status === 'all'
			? t('suggestions.emptyAll')
			: t('suggestions.empty', { status: t(`suggestions.filter.${data.status}`) })}
		hint={t('suggestions.howTo')}
	/>
{:else}
	<div class="card overflow-x-auto">
		<table class="w-full min-w-200">
			<thead>
				<tr>
					<th class="th">{t('common.type')}</th>
					<th class="th">{t('common.url')}</th>
					<th class="th">{t('common.name')}</th>
					<th class="th">{t('suggestions.origin')}</th>
					<th class="th">{t('common.status')}</th>
					<th class="th">{t('suggestions.created')}</th>
					<th class="th w-10"></th>
				</tr>
			</thead>
			<tbody>
				{#each submissions.items as submission (submission.id)}
					{@const kind = kindOf(submission)}
					{@const duplicate = duplicateOf(submission)}
					{@const hint = hintOf(submission)}
					<tr
						class="cursor-pointer border-t border-border hover:bg-surface-2/60"
						onclick={() => (detail = submission)}
						onkeydown={(event) => {
							if (event.key === 'Enter') detail = submission;
						}}
					>
						<td class="td">{@render kindChip(kind)}</td>
						<td class="td">
							{#if kind === 'category'}
								<span class="font-mono text-xs">{str(submission.payload, 'slug') || '-'}</span>
							{:else}
								<a
									href={submission.url}
									target="_blank"
									rel="noopener noreferrer"
									class="link inline-flex max-w-64 items-center gap-1"
									onclick={(event) => event.stopPropagation()}
								>
									<span class="truncate">{hostname(submission.url) || submission.url}</span>
									<ExternalLink class="size-3 shrink-0" aria-hidden="true" />
								</a>
							{/if}
						</td>
						<td class="td">
							<span class="block max-w-56 truncate">{submission.name || t('common.untitled')}</span>
							{#if hint}
								<span class="block max-w-56 truncate text-xs text-text-muted">{hint}</span>
							{/if}
						</td>
						<td class="td whitespace-nowrap text-sm text-text-muted">{originLabel(submission.submitted_by)}</td>
						<td class="td">
							<div class="flex flex-wrap items-center gap-1.5">
								<StatusChip kind="submission" value={submission.status} />
								{#if duplicate}
									<span class="chip chip-warning" title={t('suggestions.duplicateHint')}>
										<TriangleExclamationPoint class="size-3" aria-hidden="true" />
										{t('suggestions.duplicate')}
									</span>
								{/if}
							</div>
						</td>
						<td class="td whitespace-nowrap text-xs text-text-muted">
							{formatDate(submission.created_at, locale)}
						</td>
						<td class="td text-right">
							<button
								type="button"
								class="btn btn-ghost btn-sm"
								onclick={(event) => {
									event.stopPropagation();
									detail = submission;
								}}
							>
								{t('suggestions.details')}
							</button>
						</td>
					</tr>
				{/each}
			</tbody>
		</table>
	</div>

	<div class="mt-6">
		<Pagination page={data.page} {pages} onchange={(page) => go(data.status, page)} />
	</div>
{/if}

<Modal open={detail !== null} title={detailTitle} onClose={() => (detail = null)} size="lg">
	{#if detail}
		{@const kind = kindOf(detail)}
		{@const duplicate = duplicateOf(detail)}
		{@const sourceId = sourceIdOf(detail)}
		<div class="mb-3 flex flex-wrap items-center gap-1.5">
			{@render kindChip(kind)}
			<StatusChip kind="submission" value={detail.status} />
			{#if duplicate}
				<span class="chip chip-warning" title={t('suggestions.duplicateHint')}>
					<TriangleExclamationPoint class="size-3" aria-hidden="true" />
					{t('suggestions.duplicate')}
				</span>
			{/if}
		</div>

		<!-- What the submission proposes, per kind -->
		<dl>
			{#if kind === 'source'}
				{@const tags = tagsOf(detail.payload)}
				<DetailField label={t('common.url')}>
					<a href={detail.url} target="_blank" rel="noopener noreferrer" class="link inline-flex max-w-full items-center gap-1">
						<span class="truncate">{detail.url}</span>
						<ExternalLink class="size-3 shrink-0" aria-hidden="true" />
					</a>
				</DetailField>
				<DetailField label={t('common.name')} value={detail.name ?? ''} />
				<DetailField label={t('suggestions.category')} value={str(detail.payload, 'category_slug')} />
				<DetailField label={t('source.field.tags')} value={tags.length > 0 ? tags : ''} />
				{@render freeField(t('suggestions.submitterNotes'), detail.notes)}
			{:else if kind === 'update'}
				{@const proposed = valueOf(detail.payload.value)}
				<DetailField label={t('suggestions.field.field')}>
					<code class="font-mono">{str(detail.payload, 'field')}</code>
				</DetailField>
				{#if proposed.json}
					{@render codeField(t('suggestions.field.value'), proposed.text)}
				{:else}
					<DetailField label={t('suggestions.field.value')} value={proposed.text} />
				{/if}
				{@render freeField(t('suggestions.field.justification'), str(detail.payload, 'justification'))}
			{:else if kind === 'category'}
				<DetailField label={t('common.name')} value={detail.name ?? ''} />
				<DetailField label={t('suggestions.field.slug')} value={str(detail.payload, 'slug')} />
				<DetailField label={t('suggestions.field.parent')} value={parentOf(detail.payload)} />
				{@render freeField(t('suggestions.field.justification'), str(detail.payload, 'justification'))}
			{:else if kind === 'note'}
				{@render freeField(t('suggestions.kind.note'), str(detail.payload, 'note'))}
			{:else if kind === 'evidence'}
				{@const evidence = valueOf(detail.payload.evidence)}
				{@render freeField(t('suggestions.kind.note'), str(detail.payload, 'note'))}
				{@render codeField(t('suggestions.kind.evidence'), evidence.text)}
			{:else if kind === 'broken'}
				{@render freeField(t('suggestions.field.reason'), str(detail.payload, 'reason'))}
				<DetailField label={t('suggestions.field.observedAt')} value={observedAt(detail.payload)} />
			{/if}
		</dl>
		{#if duplicate}
			<p class="alert alert-warning mt-3" role="status">
				<TriangleExclamationPoint class="size-4 shrink-0" aria-hidden="true" />
				<span>
					{t('suggestions.duplicateHint')}
					<a href="/sources/{encodeURIComponent(duplicate)}" class="link">{t('suggestions.openSource')}</a>
				</span>
			</p>
		{/if}

		<!-- Review metadata, common to every kind -->
		<dl>
			<DetailField label={t('suggestions.origin')} value={originLabel(detail.submitted_by)} />
			<DetailField label={t('suggestions.created')} value={formatDate(detail.created_at, locale)} />
			{#if detail.reviewed_at}
				<DetailField label={t('suggestions.reviewedAt')} value={formatDate(detail.reviewed_at, locale)} />
			{/if}
			{#if detail.rejection_reason}
				<DetailField label={t('suggestions.rejectionReason')} value={detail.rejection_reason} />
			{/if}
			{#if sourceId}
				<DetailField label={kind === 'source' ? t('suggestions.source') : t('suggestions.targetSource')}>
					<a href="/sources/{encodeURIComponent(sourceId)}" class="link">{t('suggestions.openSource')}</a>
				</DetailField>
			{/if}
		</dl>
		{#if payloadEntries.length > 0}
			<details class="mt-4">
				<summary class="cursor-pointer text-xs font-medium tracking-wide text-text-muted uppercase">
					{t('suggestions.payload')}
				</summary>
				<dl class="mt-2">
					{#each payloadEntries as entry (entry.label)}
						<DetailField label={entry.label} value={entry.value} />
					{/each}
				</dl>
			</details>
		{/if}
	{/if}
	{#snippet footer()}
		{#if auth.isAdmin && detail?.status === 'pending'}
			<button type="button" class="btn btn-primary mr-auto" onclick={() => (approving = detail)}>
				<Check class="size-4" aria-hidden="true" />
				{t('suggestions.approve')}
			</button>
			<button type="button" class="btn btn-danger" onclick={() => { if (detail) openReject(detail); }}>
				<X class="size-4" aria-hidden="true" />
				{t('suggestions.reject')}
			</button>
		{/if}
	{/snippet}
</Modal>

<ConfirmDialog
	open={approving !== null}
	title={t('suggestions.approve')}
	message={approveMessage}
	confirmLabel={t('suggestions.approve')}
	onconfirm={approve}
	oncancel={() => (approving = null)}
/>

<Modal
	open={rejecting !== null}
	title={t('suggestions.reject')}
	onClose={() => (rejecting = null)}
>
	<form id="reject-form" class="space-y-3" onsubmit={reject} novalidate>
		<div>
			<label class="label" for="reject-reason">{t('suggestions.reason')} *</label>
			<textarea
				id="reject-reason"
				class="textarea"
				placeholder={t('suggestions.reasonPlaceholder')}
				bind:value={rejectReason}
				required
			></textarea>
			{#if rejectError}<p class="text-xs text-danger">{rejectError}</p>{/if}
		</div>
	</form>
	{#snippet footer()}
		<button type="button" class="btn btn-ghost" onclick={() => (rejecting = null)}>
			{t('common.cancel')}
		</button>
		<button type="submit" form="reject-form" class="btn btn-danger" disabled={action.isBusy}>
			{t('suggestions.reject')}
		</button>
	{/snippet}
</Modal>

{#snippet kindChip(kind: SubmissionKind)}
	<span class="chip {KIND_CHIP[kind]}">{t(`suggestions.kind.${kind}`)}</span>
{/snippet}

<!-- Free text keeps its line breaks; an empty one falls back to the "unspecified" placeholder. -->
{#snippet freeField(label: string, text: string)}
	{#if text}
		<DetailField {label}><span class="whitespace-pre-wrap">{text}</span></DetailField>
	{:else}
		<DetailField {label} value={text} />
	{/if}
{/snippet}

<!-- Structured values (pretty JSON) in a block; same fallback as `freeField`. -->
{#snippet codeField(label: string, text: string)}
	{#if text}
		<DetailField {label}>
			<pre class="overflow-x-auto rounded-lg bg-surface-2 p-3 text-xs text-text">{text}</pre>
		</DetailField>
	{:else}
		<DetailField {label} value={text} />
	{/if}
{/snippet}
