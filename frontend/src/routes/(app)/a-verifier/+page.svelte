<script lang="ts">
	import { goto, refreshAll } from '$app/navigation';
	import { navigating, page } from '$app/state';
	import { RefreshCw } from '@lucide/svelte';
	import type { PageData } from './$types';
	import type { Paginated, SourceListItem } from '#lib/api/types';
	import { t } from '#lib/i18n/index.svelte';
	import { formatNumber } from '#lib/utils/format';
	import { isNotFound, type Safe } from '#lib/utils/load';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import SourceTable from '#lib/components/SourceTable.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';

	type Tab = 'manual' | 'unverified' | 'pricing';

	interface TabDef {
		value: Tab;
		label: string;
		hint: string;
		/** The same filter in the explorer (sorting, more filters, every page). */
		explorer: string;
		result: Safe<Paginated<SourceListItem>>;
	}

	let { data }: { data: PageData } = $props();

	const tabs = $derived<TabDef[]>([
		{
			value: 'manual',
			label: t('verify.tab.manual'),
			hint: t('verify.manualHint'),
			explorer: '/explorer?availability_status=manual_check_required',
			result: data.manual
		},
		{
			value: 'unverified',
			label: t('verify.tab.unverified'),
			hint: t('verify.unverifiedHint'),
			explorer: '/explorer?verification_status=unverified',
			result: data.unverified
		},
		{
			value: 'pricing',
			label: t('verify.tab.pricing'),
			hint: t('verify.pricingHint'),
			explorer: '/explorer?pricing_status=unknown',
			result: data.pricing
		}
	]);
	/** The tab lives in the URL (`?tab=`); `manual` is the default and left implicit. */
	const active = $derived(tabs.find((tab) => tab.value === page.url.searchParams.get('tab')) ?? tabs[0]);
	const loading = $derived(navigating.to?.url.pathname === page.url.pathname);

	/** Tab label count: `…` while loading, `-` when the list could not be read. */
	function count(result: Safe<Paginated<SourceListItem>>): string {
		if (result.error) return '-';
		return result.data ? formatNumber(result.data.total) : '…';
	}

	function select(tab: Tab) {
		const next = new URL(page.url.href);
		if (tab === 'manual') next.searchParams.delete('tab');
		else next.searchParams.set('tab', tab);
		void goto(`${next.pathname}${next.search}`, { replace: true, reset: false });
	}
</script>

<svelte:head>
	<title>{t('verify.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('verify.title')} subtitle={t('verify.subtitle')}>
	{#snippet actions()}
		<button type="button" class="btn btn-ghost" onclick={() => refreshAll()} disabled={loading}>
			<RefreshCw class="size-4 {loading ? 'animate-spin' : ''}" aria-hidden="true" />
			{t('verify.refresh')}
		</button>
	{/snippet}
</PageHeader>

<!-- Same markup as the `Tabs` component, with the count of each list in the label. -->
<div
	class="inline-flex max-w-full flex-wrap gap-1 rounded-lg border border-border bg-surface-2 p-1"
	role="tablist"
	aria-label={t('verify.title')}
>
	{#each tabs as tab (tab.value)}
		<button
			type="button"
			role="tab"
			id="verify-tab-{tab.value}"
			aria-selected={active.value === tab.value}
			aria-controls="verify-panel"
			class="tab {active.value === tab.value ? 'tab-active' : ''}"
			onclick={() => select(tab.value)}
		>
			{tab.label}
			<span class="chip chip-muted ml-1.5 tabular-nums">{count(tab.result)}</span>
		</button>
	{/each}
</div>

<div class="mt-4" role="tabpanel" id="verify-panel" aria-labelledby="verify-tab-{active.value}">
	<p class="mb-3 text-sm text-text-muted">{active.hint}</p>

	{#if active.result.error}
		{#if isNotFound(active.result.error)}
			<FeatureUnavailable message={t('verify.unavailable')} />
		{:else}
			<ApiDown />
		{/if}
	{:else if !active.result.data}
		<Skeleton class="h-96" />
	{:else if active.result.data.items.length === 0}
		<EmptyState title={t('verify.empty')} />
	{:else}
		<SourceTable items={active.result.data.items} />
		<p class="mt-3 flex flex-wrap gap-x-2 text-sm text-text-muted">
			<span>
				{active.result.data.total === 1
					? t('explorer.resultsOne')
					: t('explorer.results', { n: formatNumber(active.result.data.total) })}
			</span>
			{#if active.result.data.total > active.result.data.items.length}
				<span aria-live="polite">
					·
					{t('common.items', { n: formatNumber(active.result.data.items.length) })}
					{t('common.of')}
					{formatNumber(active.result.data.total)}
				</span>
			{/if}
			<span>· <a href={active.explorer} class="link">{t('tree.panel.openExplorer')}</a></span>
		</p>
	{/if}
</div>
