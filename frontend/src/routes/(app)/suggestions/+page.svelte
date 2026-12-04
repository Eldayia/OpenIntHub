<script lang="ts">
	import { goto, refreshAll } from '$app/navigation';
	import { Check, ExternalLink, TriangleExclamationPoint, X } from '@lucide/svelte';
	import type { PageData } from './$types';
	import { api } from '#lib/api/endpoints';
	import type { DiscoveryOrigin, SubmissionRead } from '#lib/api/types';
	import { auth } from '#lib/stores/auth.svelte';
	import { t, intlLocale } from '#lib/i18n/index.svelte';
	import { toast } from '#lib/stores/toast.svelte';
	import { useAction } from '#lib/utils/action.svelte';
	import { formatDate, hostname } from '#lib/utils/format';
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

	function duplicateOf(payload: Record<string, unknown> | undefined): string | null {
		const value = payload?.duplicate_of;
		return typeof value === 'string' && value ? value : null;
	}

	/* --------------------------------------------------------- detail modal */
	let detail = $state<SubmissionRead | null>(null);

	const payloadEntries = $derived.by(() => {
		if (!detail) return [];
		const out: { label: string; value: string }[] = [];
		for (const [key, value] of Object.entries(detail.payload ?? {})) {
			if (key === 'duplicate_of') continue;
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
		<table class="w-full min-w-180">
			<thead>
				<tr>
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
					{@const duplicate = duplicateOf(submission.payload)}
					<tr
						class="cursor-pointer border-t border-border hover:bg-surface-2/60"
						onclick={() => (detail = submission)}
						onkeydown={(event) => {
							if (event.key === 'Enter') detail = submission;
						}}
					>
						<td class="td">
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
						</td>
						<td class="td">
							<span class="block max-w-56 truncate">{submission.name || t('common.untitled')}</span>
						</td>
						<td class="td text-sm text-text-muted">{originLabel(submission.submitted_by)}</td>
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

<Modal
	open={detail !== null}
	title={detail?.name || hostname(detail?.url ?? '') || t('common.untitled')}
	onClose={() => (detail = null)}
	size="lg"
>
	{#if detail}
		<div class="mb-3 flex flex-wrap items-center gap-1.5">
			<StatusChip kind="submission" value={detail.status} />
			{#if duplicateOf(detail.payload)}
				<span class="chip chip-warning" title={t('suggestions.duplicateHint')}>
					<TriangleExclamationPoint class="size-3" aria-hidden="true" />
					{t('suggestions.duplicate')}
				</span>
			{/if}
		</div>
		<dl>
			<DetailField label={t('common.url')}>
				<a href={detail.url} target="_blank" rel="noopener noreferrer" class="link inline-flex max-w-full items-center gap-1">
					<span class="truncate">{detail.url}</span>
					<ExternalLink class="size-3 shrink-0" aria-hidden="true" />
				</a>
			</DetailField>
			<DetailField label={t('suggestions.origin')} value={originLabel(detail.submitted_by)} />
			<DetailField label={t('suggestions.created')} value={formatDate(detail.created_at, locale)} />
			{#if detail.reviewed_at}
				<DetailField label={t('suggestions.reviewedAt')} value={formatDate(detail.reviewed_at, locale)} />
			{/if}
			{#if detail.rejection_reason}
				<DetailField label={t('suggestions.rejectionReason')} value={detail.rejection_reason} />
			{/if}
			{#if detail.notes}
				<DetailField label={t('suggestions.submitterNotes')} value={detail.notes} />
			{/if}
			{#if detail.source_id}
				<DetailField label={t('suggestions.source')}>
					<a href="/sources/{encodeURIComponent(detail.source_id)}" class="link">{t('suggestions.openSource')}</a>
				</DetailField>
			{/if}
		</dl>
		{#if payloadEntries.length > 0}
			<h3 class="mt-4 mb-2 text-xs font-medium tracking-wide text-text-muted uppercase">
				{t('suggestions.payload')}
			</h3>
			<dl>
				{#each payloadEntries as entry (entry.label)}
					<DetailField label={entry.label} value={entry.value} />
				{/each}
			</dl>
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
	message={t('suggestions.approveConfirm')}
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
