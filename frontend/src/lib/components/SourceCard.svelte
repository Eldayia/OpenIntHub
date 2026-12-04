<script lang="ts">
	import { ExternalLink, Star } from '@lucide/svelte';
	import type { SourceListItem } from '#lib/api/types';
	import { t } from '#lib/i18n/index.svelte';
	import { formatDateTime, hostname } from '#lib/utils/format';
	import { sourceTypeMeta } from '#lib/utils/status';
	import StatusChip from './StatusChip.svelte';
	import SourceBadges from './SourceBadges.svelte';

	let {
		source,
		view = 'grid',
		favorite = false,
		onToggleFavorite = undefined,
		hrefBase = '/sources'
	}: {
		source: SourceListItem;
		view?: 'grid' | 'list';
		favorite?: boolean;
		onToggleFavorite?: (source: SourceListItem) => void;
		/** Base path of the detail page (route ids are `/sources/[id]`). */
		hrefBase?: string;
	} = $props();

	const href = $derived(`${hrefBase}/${encodeURIComponent(source.id)}`);
	const updated = $derived(formatDateTime(source.updated_at));
</script>

{#if view === 'list'}
	<article class="card card-hover flex gap-4 p-4">
		<div class="min-w-0 flex-1">
			<div class="flex flex-wrap items-center gap-2">
				<h3 class="font-semibold text-text">
					<a href={href} class="hover:underline">{source.name}</a>
				</h3>
				<span class="badge">{t(sourceTypeMeta[source.source_type]?.labelKey ?? 'status.sourceType.other')}</span>
				{#if source.is_archived}
					<span class="chip chip-muted">{t('common.archived')}</span>
				{/if}
			</div>
			<p class="mt-1 line-clamp-2 text-sm text-text-muted">{source.description}</p>
			<div class="mt-2 flex flex-wrap items-center gap-1.5">
				<StatusChip kind="availability" value={source.availability_status} />
				<StatusChip kind="pricingModel" value={source.pricing_model} />
				{#if source.maintenance_status}<StatusChip kind="maintenance" value={source.maintenance_status} />{/if}
				<StatusChip kind="difficulty" value={source.difficulty_level} />
				<SourceBadges {source} />
			</div>
		</div>
		<div class="hidden flex-col items-end gap-2 text-xs text-text-muted sm:flex">
			<span class="line-clamp-1">{hostname(source.homepage_url)}</span>
			<span>{t('common.updated')} {updated}</span>
			<div class="flex gap-1">
				{#if onToggleFavorite}
					<button
						type="button"
						class="btn btn-ghost btn-icon"
						onclick={() => onToggleFavorite(source)}
						aria-pressed={favorite}
						aria-label={favorite ? t('source.action.unfavorite') : t('source.action.favorite')}
					>
						<Star class="size-4 {favorite ? 'fill-warning text-warning' : ''}" aria-hidden="true" />
					</button>
				{/if}
				<a href={source.homepage_url} target="_blank" rel="noopener noreferrer" class="btn btn-ghost btn-icon" aria-label={`${t('explorer.visit')} (${hostname(source.homepage_url)})`}>
					<ExternalLink class="size-4" aria-hidden="true" />
				</a>
			</div>
		</div>
	</article>
{:else}
	<article class="card card-hover flex h-full flex-col p-4">
		<div class="flex items-start gap-2">
			<h3 class="min-w-0 flex-1 font-semibold text-text">
				<a href={href} class="line-clamp-2 hover:underline">{source.name}</a>
			</h3>
			{#if onToggleFavorite}
				<button
					type="button"
					class="btn btn-ghost btn-icon -mr-2 -mt-1 shrink-0"
					onclick={() => onToggleFavorite(source)}
					aria-pressed={favorite}
					aria-label={favorite ? t('source.action.unfavorite') : t('source.action.favorite')}
				>
					<Star class="size-4 {favorite ? 'fill-warning text-warning' : ''}" aria-hidden="true" />
				</button>
			{/if}
		</div>
		<p class="mt-1.5 line-clamp-2 min-h-10 text-sm text-text-muted">{source.description}</p>
		{#if source.categories.length > 0}
			<ul class="mt-2 flex flex-wrap gap-1" aria-label={t('source.field.categories')}>
				{#each source.categories as category (category.id)}
					<li><span class="badge">{category.name}</span></li>
				{/each}
			</ul>
		{:else}
			<p class="mt-2 text-xs text-text-muted">{t('explorer.noCategory')}</p>
		{/if}
		<div class="mt-3 flex flex-wrap items-center gap-1.5">
			<StatusChip kind="availability" value={source.availability_status} dot />
			<StatusChip kind="pricingModel" value={source.pricing_model} />
			<StatusChip kind="difficulty" value={source.difficulty_level} />
			{#if source.maintenance_status}<StatusChip kind="maintenance" value={source.maintenance_status} />{/if}
		</div>
		<div class="mt-auto flex items-center justify-between gap-2 pt-3">
			<SourceBadges {source} />
			<span class="truncate text-[11px] text-text-muted">{hostname(source.homepage_url)}</span>
		</div>
	</article>
{/if}
