<script lang="ts">
	import { statusMeta, type StatusKind } from '#lib/utils/status';
	import { t } from '#lib/i18n/index.svelte';

	let {
		kind,
		value,
		label = undefined,
		class: className = '',
		dot = false
	}: {
		kind: StatusKind;
		value: string | null | undefined;
		/** Overrides the translated enum label. */
		label?: string;
		class?: string;
		/** Prefix the label with a small bullet (uses the chip colour). */
		dot?: boolean;
	} = $props();

	const meta = $derived(statusMeta(kind, value));
	const text = $derived(label ?? t(meta.labelKey));
</script>

<span class="chip chip-{meta.tone} {className}">
	{#if dot}<span class="size-1.5 rounded-full bg-current" aria-hidden="true"></span>{/if}
	{text}
</span>
