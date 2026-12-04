<script lang="ts">
	import type { Snippet } from 'svelte';

	let {
		title,
		subtitle = '',
		children = undefined,
		actions = undefined
	}: { title: string; subtitle?: string; children?: Snippet; actions?: Snippet } = $props();
</script>

<header class="mb-6 flex flex-wrap items-start justify-between gap-4">
	<div class="min-w-0">
		<h1 class="text-2xl font-bold tracking-tight text-text">{title}</h1>
		{#if subtitle}
			<p class="mt-1 text-sm text-text-muted">{subtitle}</p>
		{/if}
		{#if children}
			<div class="mt-3">{@render children()}</div>
		{/if}
	</div>
	{#if actions}
		<div class="flex flex-wrap items-center gap-2">{@render actions()}</div>
	{/if}
</header>
