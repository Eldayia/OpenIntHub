<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { navigating, page } from '$app/state';
	import { ArrowUpDown, LayoutGrid, LayoutList, Plus, Rows3, Search, SlidersHorizontal, X } from '@lucide/svelte';
	import type { PageData } from './$types';
	import { t } from '#lib/i18n/index.svelte';
	import type { CategoryNode } from '#lib/api/types';
	import {
		countActive,
		emptyFilters,
		filtersToUrl,
		readFilters,
		type ExplorerFilters
	} from '#lib/utils/filters';
	import { formatNumber } from '#lib/utils/format';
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
	} from '#lib/utils/status';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import FilterSelect from '#lib/components/FilterSelect.svelte';
	import SourceCard from '#lib/components/SourceCard.svelte';
	import SourceTable from '#lib/components/SourceTable.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';

	let { data }: { data: PageData } = $props();

	type View = 'grid' | 'list' | 'table';
	const VIEW_KEY = 'openint.explorer.view';

	/** Indented option list for the category select. */
	function flattenCategories(nodes: CategoryNode[], depth = 0, out: { value: string; label: string }[] = []) {
		for (const node of nodes) {
			out.push({ value: node.slug, label: `${'   '.repeat(depth)}${depth > 0 ? '- ' : ''}${node.name}` });
			if (node.children?.length) flattenCategories(node.children, depth + 1, out);
		}
		return out;
	}

	const filters = $derived(readFilters(page.url.searchParams));
	const result = $derived(data.result.data);
	const loading = $derived(navigating.to?.url.pathname === page.url.pathname);
	const pages = $derived(result ? Math.max(1, Math.ceil(result.total / result.per_page)) : 1);
	const activeCount = $derived(countActive(filters));

	let view = $state<View>('grid');
	// Open once on load when the URL already carries filters (read from the URL,
	// not from the reactive `activeCount`: only the initial value matters).
	let showFilters = $state(countActive(readFilters(page.url.searchParams)) > 0);
	let searchInput = $state('');

	onMount(() => {
		try {
			const stored = localStorage.getItem(VIEW_KEY);
			if (stored === 'grid' || stored === 'list' || stored === 'table') view = stored;
		} catch {
			// no storage: default view
		}
	});

	// Keep the search box in sync with the URL (back button, clear...).
	$effect(() => {
		searchInput = filters.q;
	});

	function setView(next: View) {
		view = next;
		try {
			localStorage.setItem(VIEW_KEY, next);
		} catch {
			// no storage
		}
	}

	function apply(patch: Partial<ExplorerFilters>) {
		const next = { ...filters, page: 1, ...patch };
		void goto(filtersToUrl(next, new URL(page.url.href)), {
			replace: true,
			reset: false
		});
	}

	let searchTimer: ReturnType<typeof setTimeout> | undefined;
	function onSearchInput() {
		clearTimeout(searchTimer);
		searchTimer = setTimeout(() => {
			const q = searchInput.trim();
			if (q !== filters.q) apply({ q });
		}, 300);
	}

	function clearFilters() {
		void goto(filtersToUrl(emptyFilters(), new URL(page.url.href)), {
			reset: false
		});
	}

	const enumOptions = (values: readonly string[], prefix: string, anyLabel: string) => [
		{ value: '', label: anyLabel },
		...values.map((value) => ({ value, label: t(`${prefix}.${value}`) }))
	];
	const cast = (patch: Record<string, string>) => patch as Partial<ExplorerFilters>;
	const BOOL_OPTIONS = [
		{ value: '', label: t('explorer.bool.any') },
		{ value: 'true', label: t('explorer.bool.yes') },
		{ value: 'false', label: t('explorer.bool.no') }
	];
	const boolValue = (value: boolean | undefined) => (value === undefined ? '' : String(value));

	const categoryOptions = $derived.by(() => flattenCategories(data.categories));
	const tagOptions = $derived([
		{ value: '', label: t('explorer.allTags') },
		...data.tags.map((tag) => ({ value: tag.slug, label: `${tag.name} (${tag.source_count ?? 0})` }))
	]);
	const sortOptions = $derived(SOURCE_SORTS.map((value) => ({ value, label: t(`explorer.sort.${value}`) })));
	const perPageOptions = [12, 24, 48, 96].map((value) => ({ value: String(value), label: String(value) }));

	const enumFilters = $derived([
		{ key: 'pricing_model', label: t('explorer.pricingModel'), options: enumOptions(PRICING_MODELS, 'status.pricingModel', t('explorer.bool.any')) },
		{ key: 'availability_status', label: t('explorer.availability'), options: enumOptions(AVAILABILITY_STATUSES, 'status.availability', t('explorer.bool.any')) },
		{ key: 'maintenance_status', label: t('explorer.maintenance'), options: enumOptions(MAINTENANCE_STATUSES, 'status.maintenance', t('explorer.bool.any')) },
		{ key: 'verification_status', label: t('explorer.verification'), options: enumOptions(VERIFICATION_STATUSES, 'status.verification', t('explorer.bool.any')) },
		{ key: 'pricing_status', label: t('explorer.pricingStatus'), options: enumOptions(PRICING_STATUSES, 'status.pricingStatus', t('explorer.bool.any')) },
		{ key: 'difficulty_level', label: t('explorer.difficulty'), options: enumOptions(DIFFICULTY_LEVELS, 'status.difficulty', t('explorer.bool.any')) },
		{ key: 'source_type', label: t('explorer.sourceType'), options: enumOptions(SOURCE_TYPES, 'status.sourceType', t('explorer.bool.any')) },
		{ key: 'discovery_origin', label: t('explorer.discoveryOrigin'), options: enumOptions(DISCOVERY_ORIGINS, 'status.discoveryOrigin', t('explorer.bool.any')) }
	] as const);

	const boolFilters = [
		{ key: 'open_source', label: t('explorer.openSource') },
		{ key: 'self_hostable', label: t('explorer.selfHostable') },
		{ key: 'account_required', label: t('explorer.accountRequired') },
		{ key: 'api_available', label: t('explorer.apiAvailable') },
		{ key: 'free_api_available', label: t('explorer.freeApi') }
	] as const;

	const views: { value: View; label: string; icon: typeof LayoutGrid }[] = [
		{ value: 'grid', label: t('explorer.view.grid'), icon: LayoutGrid },
		{ value: 'list', label: t('explorer.view.list'), icon: LayoutList },
		{ value: 'table', label: t('explorer.view.table'), icon: Rows3 }
	];
</script>
<svelte:head>
	<title>{t('explorer.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('explorer.title')} subtitle={t('explorer.subtitle')}>
	{#snippet actions()}
		<a class="btn btn-primary" href="/sources/nouveau">
			<Plus class="size-4" aria-hidden="true" />
			{t('sources.new.action')}
		</a>
	{/snippet}
</PageHeader>

<section class="card mb-4 p-4" aria-label={t('explorer.filters')}>
	<div class="flex flex-wrap items-end gap-3">
		<div class="min-w-48 flex-1">
			<label class="label" for="explorer-q">{t('common.search')}</label>
			<div class="relative">
				<Search class="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-text-muted" aria-hidden="true" />
				<input
					id="explorer-q"
					type="search"
					class="input pl-9"
					placeholder={t('explorer.searchPlaceholder')}
					bind:value={searchInput}
					oninput={onSearchInput}
				/>
				{#if searchInput}
					<button
						type="button"
						class="absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 text-text-muted hover:text-text"
						onclick={() => apply({ q: '' })}
						aria-label={t('common.clear')}
					>
						<X class="size-4" aria-hidden="true" />
					</button>
				{/if}
			</div>
		</div>

		<FilterSelect label={t('explorer.sort')} value={filters.sort} options={sortOptions} onchange={(v) => apply({ sort: v as ExplorerFilters['sort'] })} />
		<div>
			<button
				type="button"
				class="btn btn-ghost btn-icon w-full"
				onclick={() => apply({ dir: filters.dir === 'asc' ? 'desc' : 'asc' })}
				aria-label={t('explorer.dir')} title={filters.dir === 'asc' ? t('explorer.dir.asc') : t('explorer.dir.desc')}
			>
				<ArrowUpDown class="size-4 {filters.dir === 'desc' ? 'rotate-180' : ''}" aria-hidden="true" />
			</button>
		</div>
		<FilterSelect
			label={t('common.perPage')}
			value={String(filters.per_page)}
			options={perPageOptions}
			onchange={(v) => apply({ per_page: Number(v) })}
		/>

		<div>
			<span class="label">{t('explorer.view')}</span>
			<div class="flex gap-0.5 rounded-lg border border-border p-0.5" role="group" aria-label={t('explorer.view')}>
				{#each views as item (item.value)}
					<button
						type="button"
						class="btn btn-ghost btn-icon {view === item.value ? 'bg-accent-soft text-accent hover:bg-accent-soft' : ''}"
						onclick={() => setView(item.value)}
						aria-pressed={view === item.value}
						aria-label={item.label}
						title={item.label}
					>
						<item.icon class="size-4" aria-hidden="true" />
					</button>
				{/each}
			</div>
		</div>

		<div>
			<span class="label">{t('explorer.filters')}</span>
			<button
				type="button"
				class="btn btn-ghost w-full"
				onclick={() => (showFilters = !showFilters)}
				aria-expanded={showFilters}
				aria-controls="explorer-filters"
			>
				<SlidersHorizontal class="size-4" aria-hidden="true" />
				{activeCount > 0 ? t('explorer.activeFilters', { n: activeCount }) : t('explorer.showFilters')}
			</button>
		</div>
	</div>

	{#if showFilters}
		<div id="explorer-filters" class="mt-4 grid gap-3 border-t border-border pt-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
			<FilterSelect
				label={t('explorer.category')}
				value={filters.category_slug}
				options={[{ value: '', label: t('explorer.allCategories') }, ...categoryOptions]}
				onchange={(v) => apply({ category_slug: v })}
			/>
			<FilterSelect label={t('explorer.tag')} value={filters.tag} options={tagOptions} onchange={(v) => apply({ tag: v })} />
			{#each enumFilters as filter (filter.key)}
				<FilterSelect
					label={filter.label}
					value={filters[filter.key]}
					options={[...filter.options]}
					onchange={(v) => apply(cast({ [filter.key]: v }))}
				/>
			{/each}
			{#each boolFilters as filter (filter.key)}
				<FilterSelect
					label={filter.label}
					value={boolValue(filters[filter.key])}
					options={BOOL_OPTIONS}
					onchange={(v) => apply({ [filter.key]: v === '' ? undefined : v === 'true' })}
				/>
			{/each}
			<FilterSelect
				label={t('explorer.isArchived')}
				value={boolValue(filters.is_archived)}
				options={[
					{ value: '', label: t('explorer.archived.any') },
					{ value: 'true', label: t('explorer.archived.yes') },
					{ value: 'false', label: t('explorer.archived.no') }
				]}
				onchange={(v) => apply({ is_archived: v === '' ? undefined : v === 'true' })}
			/>
			<label class="flex items-center gap-2 self-end pb-2 text-sm text-text">
				<input
					type="checkbox"
					class="checkbox"
					checked={filters.include_paid}
					onchange={(event) => apply({ include_paid: event.currentTarget.checked })}
				/>
				{t('explorer.includePaid')}
			</label>
			<p class="text-xs text-text-muted self-center sm:col-span-2 lg:col-span-3 xl:col-span-2">{t('explorer.includePaidHint')}</p>
		</div>
	{/if}
</section>

{#if data.result.error}
	<ApiDown />
{:else}
	<div class="mb-4 flex flex-wrap items-center gap-3">
		<p class="text-sm text-text-muted" aria-live="polite">
			{#if result}
				{result.total === 1 ? t('explorer.resultsOne') : t('explorer.results', { n: formatNumber(result.total) })}
			{:else}
				{t('explorer.loading')}
			{/if}
		</p>
		{#if activeCount > 0}
			<button type="button" class="btn btn-ghost btn-sm" onclick={clearFilters}>
				<X class="size-3.5" aria-hidden="true" />
				{t('explorer.clearFilters')}
			</button>
		{/if}
	</div>

	{#if loading}
		{#if view === 'table'}
			<Skeleton class="h-96" />
		{:else if view === 'list'}
			<div class="flex flex-col gap-3">
				{#each Array(5) as _}
					<Skeleton class="h-28" />
				{/each}
			</div>
		{:else}
			<div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
				{#each Array(6) as _}
					<Skeleton class="h-56" />
				{/each}
			</div>
		{/if}
	{:else if !result || result.items.length === 0}
		<EmptyState title={t('explorer.noResults')} hint={t('explorer.noResultsHint')}>
			{#if activeCount > 0}
				<button type="button" class="btn btn-primary" onclick={clearFilters}>{t('explorer.clearFilters')}</button>
			{/if}
		</EmptyState>
	{:else if view === 'table'}
		<SourceTable items={result.items} />
	{:else if view === 'list'}
		<div class="flex flex-col gap-3">
			{#each result.items as source (source.id)}
				<SourceCard {source} view="list" />
			{/each}
		</div>
	{:else}
		<div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
			{#each result.items as source (source.id)}
				<SourceCard {source} view="grid" />
			{/each}
		</div>
	{/if}

	{#if result}
		<div class="mt-6">
			<Pagination page={filters.page} {pages} onchange={(p) => apply({ page: p })} />
		</div>
	{/if}
{/if}
