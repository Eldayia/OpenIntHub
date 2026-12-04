<script lang="ts">
	import { ChevronLeft, ChevronRight } from '@lucide/svelte';
	import { t } from '#lib/i18n/index.svelte';

	let {
		page,
		pages,
		onchange
	}: {
		page: number;
		pages: number;
		onchange: (page: number) => void;
	} = $props();

	/** Windowed page numbers with gaps rendered as `null`. */
	const items = $derived.by(() => {
		const out: (number | null)[] = [];
		if (pages <= 7) {
			for (let i = 1; i <= pages; i++) out.push(i);
			return out;
		}
		const start = Math.max(2, Math.min(page - 1, pages - 4));
		const end = Math.min(pages - 1, Math.max(page + 1, 5));
		out.push(1);
		if (start > 2) out.push(null);
		for (let i = start; i <= end; i++) out.push(i);
		if (end < pages - 1) out.push(null);
		out.push(pages);
		return out;
	});

	function go(target: number) {
		if (target !== page && target >= 1 && target <= pages) onchange(target);
	}
</script>

{#if pages > 1}
	<nav class="flex flex-wrap items-center justify-between gap-3" aria-label={t('common.page')}>
		<p class="text-sm text-text-muted" aria-live="polite">{t('explorer.pagination', { page, pages })}</p>
		<ul class="flex flex-wrap items-center justify-center gap-1">
			<li>
				<button
					type="button"
					class="btn btn-ghost btn-icon"
					onclick={() => go(page - 1)}
					disabled={page <= 1}
					aria-label={t('common.previous')}
				>
					<ChevronLeft class="size-4" aria-hidden="true" />
				</button>
			</li>
			{#each items as item, index (item ?? `gap-${index}`)}
				<li>
					{#if item === null}
						<span class="px-1 text-text-muted" aria-hidden="true">…</span>
					{:else}
						<button
							type="button"
							class="size-9 rounded-md text-sm font-medium transition-colors {item === page
								? 'bg-accent text-accent-fg'
								: 'text-text-muted hover:bg-surface-2 hover:text-text'}"
							onclick={() => go(item)}
							aria-current={item === page ? 'page' : undefined}
							aria-label={t('common.page') + ' ' + item}
						>
							{item}
						</button>
					{/if}
				</li>
			{/each}
			<li>
				<button
					type="button"
					class="btn btn-ghost btn-icon"
					onclick={() => go(page + 1)}
					disabled={page >= pages}
					aria-label={t('common.next')}
				>
					<ChevronRight class="size-4" aria-hidden="true" />
				</button>
			</li>
		</ul>
	</nav>
{/if}
