<script lang="ts">
	import { Moon, Sun } from '@lucide/svelte';
	import { theme } from '#lib/stores/theme.svelte';
	import { t } from '#lib/i18n/index.svelte';

	let { withLabel = false }: { withLabel?: boolean } = $props();

	const modeLabel = $derived(
		theme.value === 'light'
			? t('layout.theme.light')
			: theme.value === 'dark'
				? t('layout.theme.dark')
				: t('layout.theme.system')
	);
</script>

<button
	type="button"
	class="btn btn-ghost {withLabel ? '' : 'btn-icon'}"
	onclick={() => theme.cycle()}
	aria-label="{t('layout.theme')} : {modeLabel}"
	title="{t('layout.theme')} : {modeLabel}"
>
	{#if theme.resolved}
		<Sun class="size-4" aria-hidden="true" />
		{#if withLabel}{modeLabel}{/if}
	{:else}
		<Moon class="size-4" aria-hidden="true" />
		{#if withLabel}{modeLabel}{/if}
	{/if}
</button>
