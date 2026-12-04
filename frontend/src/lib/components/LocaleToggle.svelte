<script lang="ts">
	import { Languages } from '@lucide/svelte';
	import { i18n } from '#lib/i18n/index.svelte';
	import { t } from '#lib/i18n/index.svelte';

	let { withLabel = false }: { withLabel?: boolean } = $props();
	const next = $derived(i18n.locale === 'fr' ? 'en' : 'fr');
</script>

<button
	type="button"
	class="btn btn-ghost {withLabel ? '' : 'btn-icon'}"
	onclick={() => i18n.toggle()}
	aria-label="{t('layout.language')} : {next.toUpperCase()}"
	title="{t('layout.language')} : {next.toUpperCase()}"
	lang={next}
>
	<Languages class="size-4" aria-hidden="true" />
	{#if withLabel}{next.toUpperCase()}{/if}
</button>
