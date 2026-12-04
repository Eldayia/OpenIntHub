<script lang="ts">
	import { t } from '#lib/i18n/index.svelte';

	let {
		tabs,
		value,
		onchange,
		label = '',
		class: className = ''
	}: {
		tabs: { value: string; labelKey: string }[];
		value: string;
		onchange: (value: string) => void;
		/** Accessible name of the tab list. */
		label?: string;
		class?: string;
	} = $props();
</script>

<div class="inline-flex max-w-full flex-wrap gap-1 rounded-lg border border-border bg-surface-2 p-1 {className}" role="tablist" aria-label={label}>
	{#each tabs as tab (tab.value)}
		<button
			type="button"
			role="tab"
			class="tab {value === tab.value ? 'tab-active' : ''}"
			aria-selected={value === tab.value}
			onclick={() => onchange(tab.value)}
		>
			{t(tab.labelKey)}
		</button>
	{/each}
</div>
