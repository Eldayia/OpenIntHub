<script lang="ts">
	import type { Snippet } from 'svelte';

	let {
		title,
		hint = '',
		children = undefined,
		class: className = ''
	}: { title: string; hint?: string; children?: Snippet; class?: string } = $props();
</script>

<div class="card flex flex-col items-center gap-2 p-10 text-center {className}">
	<p class="font-medium text-text">{title}</p>
	{#if hint}
		<p class="max-w-md text-sm text-text-muted">{hint}</p>
	{/if}
	{#if children}
		<div class="mt-3 flex flex-wrap justify-center gap-2">{@render children()}</div>
	{/if}
</div>
