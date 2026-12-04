<script lang="ts">
	import type { Snippet } from 'svelte';
	import { t } from '#lib/i18n/index.svelte';

	let {
		label,
		value = '',
		children = undefined
	}: { label: string; value?: string | string[] | null; children?: Snippet } = $props();
</script>

<div class="grid grid-cols-[9rem_1fr] gap-2 border-b border-border py-2 last:border-0 sm:grid-cols-[11rem_1fr]">
	<dt class="text-xs leading-5 text-text-muted">{label}</dt>
	<dd class="min-w-0 text-sm break-words text-text">
		{#if children}
			{@render children()}
		{:else if Array.isArray(value)}
			<ul class="flex flex-wrap gap-1">
				{#each value as item (item)}
					<li class="badge">{item}</li>
				{/each}
			</ul>
		{:else if value}
			{value}
		{:else}
			<span class="text-text-muted italic">{t('source.field.unspecified')}</span>
		{/if}
	</dd>
</div>
