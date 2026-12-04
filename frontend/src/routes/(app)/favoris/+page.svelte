<script lang="ts">
	import { untrack } from 'svelte';
	import type { PageData } from './$types';
	import { api } from '#lib/api/endpoints';
	import type { SourceListItem } from '#lib/api/types';
	import { t } from '#lib/i18n/index.svelte';
	import { toast } from '#lib/stores/toast.svelte';
	import { useAction } from '#lib/utils/action.svelte';
	import { isNotFound } from '#lib/utils/load';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import SourceCard from '#lib/components/SourceCard.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';

	let { data }: { data: PageData } = $props();

	const action = useAction();

	// Only the initial value matters: the effect below keeps them in sync with
	// the server data (refresh, back to this page).
	let sources = $state<SourceListItem[]>(untrack(() => data.sources));
	let missing = $state(untrack(() => data.missing));
	$effect(() => {
		sources = data.sources;
		missing = data.missing;
	});

	/** `DELETE /favorites/{source_id}`; the card leaves without reloading the page. */
	function remove(source: SourceListItem) {
		return action.run(source.id, async () => {
			await api.favorites.remove(source.id);
			sources = sources.filter((item) => item.id !== source.id);
			toast.success(t('favorites.removed'));
		});
	}
</script>

<svelte:head>
	<title>{t('favorites.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('favorites.title')} subtitle={t('favorites.subtitle')} />

{#if data.favorites.error}
	{#if isNotFound(data.favorites.error)}
		<FeatureUnavailable message={t('favorites.unavailable')} />
	{:else}
		<ApiDown />
	{/if}
{:else if !data.favorites.data}
	<p class="mb-4 text-sm text-text-muted">{t('favorites.loading')}</p>
	<div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-busy="true">
		{#each Array(6) as _}
			<Skeleton class="h-56" />
		{/each}
	</div>
{:else if sources.length === 0}
	<EmptyState title={t('favorites.empty')} hint={t('favorites.hint')}>
		<a href="/explorer" class="btn btn-primary">{t('nav.explorer')}</a>
	</EmptyState>
{:else}
	<div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
		{#each sources as source (source.id)}
			<SourceCard {source} favorite onToggleFavorite={remove} />
		{/each}
	</div>
{/if}

{#if missing > 0}
	<p class="mt-4 text-sm text-text-muted">{t('favorites.missingHint', { n: missing })}</p>
{/if}
{#if data.hidden > 0}
	<p class="mt-2 text-sm text-text-muted">
		Seuls les {sources.length + missing} favoris les plus récents sont affichés.
	</p>
{/if}
