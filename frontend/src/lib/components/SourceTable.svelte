<script lang="ts">
	import { ExternalLink } from '@lucide/svelte';
	import type { SourceListItem } from '#lib/api/types';
	import { t } from '#lib/i18n/index.svelte';
	import { formatDate } from '#lib/utils/format';
	import { sourceTypeMeta } from '#lib/utils/status';
	import StatusChip from './StatusChip.svelte';
	import SourceBadges from './SourceBadges.svelte';

	let { items, hrefBase = '/sources' }: { items: SourceListItem[]; hrefBase?: string } = $props();
</script>

<div class="card relative overflow-x-auto">
	<table class="w-full text-left text-sm">
		<thead class="border-b border-border bg-surface-2">
			<tr>
				<th scope="col" class="th">{t('explorer.table.name')}</th>
				<th scope="col" class="th">{t('explorer.table.categories')}</th>
				<th scope="col" class="th">{t('explorer.table.pricing')}</th>
				<th scope="col" class="th">{t('explorer.table.availability')}</th>
				<th scope="col" class="th">{t('explorer.table.maintenance')}</th>
				<th scope="col" class="th">{t('explorer.table.difficulty')}</th>
				<th scope="col" class="th">{t('explorer.table.verification')}</th>
				<th scope="col" class="th">{t('explorer.table.updated')}</th>
				<th scope="col" class="th"><span class="sr-only">{t('explorer.visit')}</span></th>
			</tr>
		</thead>
		<tbody>
			{#each items as source (source.id)}
				<tr class="border-b border-border last:border-0 hover:bg-surface-2/60">
					<td class="td max-w-xs">
						<a href="{hrefBase}/{encodeURIComponent(source.id)}" class="font-medium text-text hover:underline">
							{source.name}
						</a>
						<span class="ml-1.5 text-xs text-text-muted">{t(sourceTypeMeta[source.source_type]?.labelKey ?? 'status.sourceType.other')}</span>
						{#if source.is_archived}<span class="chip chip-muted ml-1.5">{t('common.archived')}</span>{/if}
					</td>
					<td class="td">
						<span class="flex flex-wrap gap-1">
							{#each source.categories as category (category.id)}
								<span class="badge">{category.name}</span>
							{/each}
						</span>
					</td>
					<td class="td"><StatusChip kind="pricingModel" value={source.pricing_model} /></td>
					<td class="td"><StatusChip kind="availability" value={source.availability_status} dot /></td>
					<td class="td">
						{#if source.maintenance_status}
							<StatusChip kind="maintenance" value={source.maintenance_status} />
						{:else}
							<span class="text-text-muted">-</span>
						{/if}
					</td>
					<td class="td"><StatusChip kind="difficulty" value={source.difficulty_level} /></td>
					<td class="td"><StatusChip kind="verification" value={source.verification_status} /></td>
					<td class="td whitespace-nowrap text-xs text-text-muted">{formatDate(source.updated_at)}</td>
					<td class="td text-right">
						<div class="flex items-center justify-end gap-1">
							<SourceBadges {source} />
							<a
								href={source.homepage_url}
								target="_blank"
								rel="noopener noreferrer"
								class="btn btn-ghost btn-icon"
								aria-label={t('explorer.visit')}
							>
								<ExternalLink class="size-4" aria-hidden="true" />
							</a>
						</div>
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
</div>
