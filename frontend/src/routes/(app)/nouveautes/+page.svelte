<script lang="ts">
	import { goto } from '$app/navigation';
	import { navigating, page } from '$app/state';
	import type { PageData } from './$types';
	import { t } from '#lib/i18n/index.svelte';
	import { formatNumber } from '#lib/utils/format';
	import { isNotFound } from '#lib/utils/load';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import Tabs from '#lib/components/Tabs.svelte';
	import SourceCard from '#lib/components/SourceCard.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';

	let { data }: { data: PageData } = $props();

	const result = $derived(data.result.data);
	/** A navigation that only changes the query string keeps the current list on screen. */
	const loading = $derived(
		navigating.to?.url.pathname === page.url.pathname && navigating.to?.url.search !== page.url.search
	);
	const pages = $derived(result ? Math.max(1, Math.ceil(result.total / result.per_page)) : 1);

	const sortTabs = [
		{ value: 'created_at', labelKey: 'news.sortAdded' },
		{ value: 'updated_at', labelKey: 'news.sortUpdated' }
	];

	/** Same page with `sort` and `target` in the query string (defaults left out). */
	function href(sort: string, target: number): string {
		const next = new URL(page.url.href);
		next.searchParams.set('sort', sort);
		if (target > 1) next.searchParams.set('page', String(target));
		else next.searchParams.delete('page');
		return `${next.pathname}${next.search}`;
	}

	function apply(sort: string, target: number) {
		void goto(href(sort, target), { replace: true, reset: false });
	}
</script>

<svelte:head>
	<title>{t('news.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('news.title')} subtitle={t('news.subtitle')} />

<div class="mb-4 flex flex-wrap items-center justify-between gap-3">
	<Tabs tabs={sortTabs} value={data.sort} onchange={(sort) => apply(sort, 1)} label={t('news.sort')} />
	<p class="text-sm text-text-muted" aria-live="polite">
		{#if loading}
			{t('common.loading')}
		{:else if result}
			{result.total === 1 ? t('explorer.resultsOne') : t('explorer.results', { n: formatNumber(result.total) })}
		{/if}
	</p>
</div>

{#if data.result.error}
	{#if isNotFound(data.result.error)}
		<FeatureUnavailable />
	{:else}
		<ApiDown />
	{/if}
{:else if !result}
	<div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-busy="true">
		{#each Array(6) as _}
			<Skeleton class="h-56" />
		{/each}
	</div>
{:else if result.items.length === 0}
	<EmptyState title={t('news.empty')} />
{:else}
	<div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 {loading ? 'opacity-60' : ''}">
		{#each result.items as source (source.id)}
			<SourceCard {source} view="grid" />
		{/each}
	</div>

	<div class="mt-6">
		<Pagination page={data.page} {pages} onchange={(target) => apply(data.sort, target)} />
	</div>
{/if}
