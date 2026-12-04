<script lang="ts">
	import { goto } from '$app/navigation';
	import { untrack } from 'svelte';
	import { navigating, page } from '$app/state';
	import { Hash, Search, Tag, X, FolderTree } from '@lucide/svelte';
	import type { PageData } from './$types';
	import { t } from '#lib/i18n/index.svelte';
	import { formatNumber } from '#lib/utils/format';
import { isNotFound } from '#lib/utils/load';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import SourceCard from '#lib/components/SourceCard.svelte';
	import SourceTable from '#lib/components/SourceTable.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';

	let { data }: { data: PageData } = $props();

	// Only the initial value matters: the effect below keeps it in sync with the URL.
	let input = $state(untrack(() => data.q));
	let view = $state<'list' | 'table'>('list');

	// Keep the text box in sync with the URL (back button, palette...).
	$effect(() => {
		input = data.q;
	});

	const loading = $derived(navigating.to?.url.pathname === page.url.pathname && navigating.to?.url.search !== page.url.search);
	const results = $derived(data.result?.data ?? null);
	const total = $derived(results ? results.sources.length + results.categories.length + results.tags.length : 0);

	function submit(event: SubmitEvent) {
		event.preventDefault();
		const q = input.trim();
		void goto(q ? `/recherche?q=${encodeURIComponent(q)}` : '/recherche', { reset: false });
	}
</script>

<svelte:head>
	<title>{t('search.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('search.title')} subtitle={t('search.subtitle')} />

<form class="card mb-6 p-4" onsubmit={submit} role="search" aria-label={t('search.title')}>
	<div class="flex flex-wrap items-center gap-3">
		<div class="min-w-48 flex-1">
			<label class="label" for="search-q">{t('common.search')}</label>
			<div class="relative">
				<Search class="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-text-muted" aria-hidden="true" />
				<input
					id="search-q"
					type="search"
					class="input pl-9"
					placeholder={t('search.placeholder')}
					bind:value={input}
					maxlength="200"
					autocomplete="off"
				/>
				{#if input}
					<button
						type="button"
						class="absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 text-text-muted hover:text-text"
						onclick={() => {
							input = '';
							void goto('/recherche', { reset: false });
						}}
						aria-label={t('common.clear')}
					>
						<X class="size-4" aria-hidden="true" />
					</button>
				{/if}
			</div>
		</div>
		<button type="submit" class="btn btn-primary self-end">
			<Search class="size-4" aria-hidden="true" />
			{t('search.submit')}
		</button>
	</div>
</form>

{#if !data.q || data.q.length < 2}
	<EmptyState title={t('search.hint')} />
{:else if data.result?.error}
	{#if isNotFound(data.result.error)}
		<FeatureUnavailable />
	{:else}
		<ApiDown />
	{/if}
{:else}
	<div class="mb-4 flex flex-wrap items-center justify-between gap-3" aria-live="polite">
		<p class="text-sm text-text-muted">
			{loading ? t('common.loading') : t('search.resultsFor', { q: data.q })}
			{#if results && !loading}
				<span class="ml-1">({t('common.results', { n: formatNumber(total) })})</span>
			{/if}
		</p>
		{#if results && results.sources.length > 0}
			<div class="flex gap-0.5 rounded-lg border border-border p-0.5" role="group" aria-label={t('explorer.view')}>
				<button type="button" class="btn btn-ghost btn-sm {view === 'list' ? 'bg-accent-soft text-accent hover:bg-accent-soft' : ''}" onclick={() => (view = 'list')} aria-pressed={view === 'list'}>
					{t('explorer.view.list')}
				</button>
				<button type="button" class="btn btn-ghost btn-sm {view === 'table' ? 'bg-accent-soft text-accent hover:bg-accent-soft' : ''}" onclick={() => (view = 'table')} aria-pressed={view === 'table'}>
					{t('explorer.view.table')}
				</button>
			</div>
		{/if}
	</div>

	{#if !results}
		<div class="space-y-6" aria-busy="true">
			<Skeleton class="h-64" />
			<Skeleton class="h-24" />
		</div>
	{:else if total === 0}
		<EmptyState title={t('search.none')} />
	{:else}
		<div class="space-y-8">
			{#if results.sources.length > 0}
				<section aria-labelledby="search-sources">
					<h2 id="search-sources" class="mb-3 flex items-center gap-2 font-semibold text-text">
						<Search class="size-4 text-accent" aria-hidden="true" />
						{t('search.sources')}
						<span class="chip chip-muted">{formatNumber(results.sources.length)}</span>
					</h2>
					{#if view === 'table'}
						<SourceTable items={results.sources} />
					{:else}
						<div class="flex flex-col gap-3">
							{#each results.sources as source (source.id)}
								<SourceCard {source} view="list" />
							{/each}
						</div>
					{/if}
					<p class="mt-3">
						<a href="/explorer?q={encodeURIComponent(data.q)}" class="link text-sm">{t('search.openExplorer')}</a>
					</p>
				</section>
			{/if}

			{#if results.categories.length > 0}
				<section aria-labelledby="search-categories">
					<h2 id="search-categories" class="mb-3 flex items-center gap-2 font-semibold text-text">
						<FolderTree class="size-4 text-accent" aria-hidden="true" />
						{t('search.categories')}
						<span class="chip chip-muted">{formatNumber(results.categories.length)}</span>
					</h2>
					<ul class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
						{#each results.categories as category (category.id)}
							<li>
								<a href="/explorer?category_slug={encodeURIComponent(category.slug)}" class="card card-hover flex items-center justify-between gap-3 p-3">
									<span class="min-w-0 truncate font-medium text-text">{category.name}</span>
									<span class="chip chip-accent shrink-0" title={t('search.rank', { rank: category.rank })}>{t('search.rank', { rank: category.rank })}</span>
								</a>
							</li>
						{/each}
					</ul>
				</section>
			{/if}

			{#if results.tags.length > 0}
				<section aria-labelledby="search-tags">
					<h2 id="search-tags" class="mb-3 flex items-center gap-2 font-semibold text-text">
						<Tag class="size-4 text-accent" aria-hidden="true" />
						{t('search.tags')}
						<span class="chip chip-muted">{formatNumber(results.tags.length)}</span>
					</h2>
					<ul class="flex flex-wrap gap-2">
						{#each results.tags as tag (tag.id)}
							<li>
								<a href="/explorer?tag={encodeURIComponent(tag.slug)}" class="badge hover:bg-accent-soft hover:text-accent" title={t('search.rank', { rank: tag.rank })}>
									<Hash class="size-3" aria-hidden="true" />
									{tag.name}
								</a>
							</li>
						{/each}
					</ul>
				</section>
			{/if}
		</div>
	{/if}
{/if}
