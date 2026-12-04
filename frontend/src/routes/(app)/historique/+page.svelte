<script lang="ts">
	import { goto, refreshAll } from '$app/navigation';
	import { navigating, page } from '$app/state';
	import { RefreshCw } from '@lucide/svelte';
	import type { PageData } from './$types';
	import { t, intlLocale } from '#lib/i18n/index.svelte';
	import { formatDateTime, formatNumber, relativeTime, truncate } from '#lib/utils/format';
	import { isNotFound } from '#lib/utils/load';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import FilterSelect from '#lib/components/FilterSelect.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';

	let { data }: { data: PageData } = $props();

	/** Entity types and actions the backend writes to the audit trail (its `record_audit` calls). */
	const ENTITY_TYPES = [
		'source',
		'collection',
		'favorite',
		'personal_note',
		'workflow',
		'submission',
		'user',
		'api_token',
		'scheduled_job',
		'app_setting',
		'import_job'
	];
	const ACTIONS = [
		'source.create',
		'source.update',
		'source.archive',
		'source.unarchive',
		'source.revert',
		'collection.create',
		'collection.update',
		'collection.delete',
		'collection.item_add',
		'collection.item_update',
		'collection.item_remove',
		'favorite.add',
		'favorite.remove',
		'note.create',
		'note.update',
		'note.delete',
		'workflow.create',
		'workflow.update',
		'workflow.delete',
		'submission.create',
		'submission.approve',
		'submission.reject',
		'admin.user_create',
		'admin.user_update',
		'admin.job_update',
		'admin.settings_update',
		'admin.token_revoke',
		'token.create',
		'token.revoke',
		'auth.login',
		'auth.login_failed',
		'auth.logout',
		'auth.change_password',
		'auth.totp_enable',
		'auth.totp_disable',
		'import.preview',
		'import.commit'
	];

	/** `details` keys naming the entity of an entry (the dashboard does the same). */
	const NAME_KEYS = ['name', 'title', 'email', 'slug'];

	const result = $derived(data.result.data);
	const entries = $derived(result?.items ?? []);
	const pages = $derived(result ? Math.max(1, Math.ceil(result.total / result.per_page)) : 1);
	const loading = $derived(
		navigating.to?.url.pathname === page.url.pathname && navigating.to?.url.search !== page.url.search
	);
	const locale = $derived(intlLocale());

	/** Known values first, then the ones met in the current page (newer backend) and the selected one. */
	function options(known: readonly string[], allLabel: string, seen: (string | null)[], current: string) {
		const values = [...known];
		for (const value of [...seen, current]) {
			if (value && !values.includes(value)) values.push(value);
		}
		return [{ value: '', label: allLabel }, ...values.map((value) => ({ value, label: value }))];
	}

	const entityOptions = $derived(
		options(ENTITY_TYPES, t('history.allEntities'), entries.map((entry) => entry.entity_type), data.filters.entity_type)
	);
	const actionOptions = $derived(
		options(ACTIONS, t('history.allActions'), entries.map((entry) => entry.action), data.filters.action)
	);

	/** Same page with `patch` applied to the filters (back to page 1 unless it gives one). */
	function apply(patch: { entity_type?: string; action?: string; page?: number }) {
		const next = { ...data.filters, page: 1, ...patch };
		const url = new URL(page.url.href);
		for (const key of ['entity_type', 'action', 'page']) url.searchParams.delete(key);
		if (next.entity_type) url.searchParams.set('entity_type', next.entity_type);
		if (next.action) url.searchParams.set('action', next.action);
		if (next.page > 1) url.searchParams.set('page', String(next.page));
		void goto(`${url.pathname}${url.search}`, { replace: true, reset: false });
	}

	/** Name of the entity and a short `key: value` summary of the `details` payload. */
	function describe(raw: Record<string, unknown>): { name: string | null; summary: string } {
		let name: string | null = null;
		const parts: string[] = [];
		for (const [key, value] of Object.entries(raw ?? {})) {
			if (value === null || value === undefined || value === '') continue;
			const text = Array.isArray(value)
				? value.join(', ')
				: typeof value === 'object'
					? JSON.stringify(value)
					: String(value);
			if (name === null && NAME_KEYS.includes(key)) name = text;
			else parts.push(`${key} : ${text}`);
		}
		return { name, summary: truncate(parts.join(' ; '), 160) };
	}
</script>

<svelte:head>
	<title>{t('history.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('history.title')} subtitle={t('history.subtitle')}>
	{#snippet actions()}
		<button type="button" class="btn btn-ghost" onclick={() => refreshAll()} disabled={loading}>
			<RefreshCw class="size-4 {loading ? 'animate-spin' : ''}" aria-hidden="true" />
			{t('history.refresh')}
		</button>
	{/snippet}
</PageHeader>

{#if data.result.error?.status === 403}
	<EmptyState title={t('error.403')} hint="Le journal des modifications est réservé aux administrateurs." />
{:else if data.result.error}
	{#if isNotFound(data.result.error)}
		<FeatureUnavailable message={t('history.unavailable')} />
	{:else}
		<ApiDown />
	{/if}
{:else}
	<section class="card mb-4 flex flex-wrap items-end gap-3 p-4" aria-label={t('common.filter')}>
		<FilterSelect
			label={t('history.entityType')}
			value={data.filters.entity_type}
			options={entityOptions}
			onchange={(value) => apply({ entity_type: value })}
			class="min-w-48"
		/>
		<FilterSelect
			label={t('history.action')}
			value={data.filters.action}
			options={actionOptions}
			onchange={(value) => apply({ action: value })}
			class="min-w-56"
		/>
		{#if data.filters.entity_type || data.filters.action}
			<button type="button" class="btn btn-ghost" onclick={() => apply({ entity_type: '', action: '' })}>
				{t('common.reset')}
			</button>
		{/if}
		<p class="ml-auto text-sm text-text-muted" aria-live="polite">
			{#if loading}
				{t('common.loading')}
			{:else if result}
				{result.total === 1
					? t('common.result', { n: 1 })
					: t('common.results', { n: formatNumber(result.total) })}
			{/if}
		</p>
	</section>

	{#if !result}
		<Skeleton class="h-96" />
	{:else if entries.length === 0}
		<EmptyState title={t('history.empty')} />
	{:else}
		<div class="card overflow-x-auto {loading ? 'opacity-60' : ''}">
			<table class="w-full text-left text-sm">
				<thead class="border-b border-border bg-surface-2">
					<tr>
						<th scope="col" class="th">{t('history.date')}</th>
						<th scope="col" class="th">{t('history.user')}</th>
						<th scope="col" class="th">{t('history.action')}</th>
						<th scope="col" class="th">{t('history.entity')}</th>
						<th scope="col" class="th">{t('history.details')}</th>
					</tr>
				</thead>
				<tbody>
					{#each entries as entry (entry.id)}
						{@const info = describe(entry.details)}
						<tr class="border-b border-border last:border-0 hover:bg-surface-2/60">
							<td class="td whitespace-nowrap text-xs text-text-muted">
								<time datetime={entry.created_at} title={formatDateTime(entry.created_at, locale)}>
									{relativeTime(entry.created_at, locale)}
								</time>
							</td>
							<td class="td whitespace-nowrap">
								<span class="block">{entry.user_email ?? t('history.unknownUser')}</span>
								{#if entry.ip}
									<span class="block font-mono text-[11px] text-text-muted" title={t('history.ip')}>{entry.ip}</span>
								{/if}
							</td>
							<td class="td"><span class="chip chip-accent font-mono">{entry.action}</span></td>
							<td class="td max-w-xs">
								<span class="block truncate font-medium text-text">{info.name ?? entry.entity_type ?? '-'}</span>
								{#if info.name && entry.entity_type}
									<span class="block text-[11px] text-text-muted">{entry.entity_type}</span>
								{/if}
								{#if entry.entity_id}
									<span class="block font-mono text-[11px] text-text-muted" title={t('history.entityId')}>
										{entry.entity_id.slice(0, 8)}
									</span>
								{/if}
							</td>
							<td class="td max-w-sm text-xs text-text-muted">
								{#if info.summary}
									<details>
										<summary class="cursor-pointer">{info.summary}</summary>
										<pre class="mt-2 overflow-x-auto rounded-lg bg-surface-2 p-3 text-[11px] text-text">{JSON.stringify(entry.details, null, 2)}</pre>
									</details>
								{:else}
									-
								{/if}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>

		<div class="mt-6">
			<Pagination page={data.filters.page} {pages} onchange={(target) => apply({ page: target })} />
		</div>
	{/if}
{/if}
