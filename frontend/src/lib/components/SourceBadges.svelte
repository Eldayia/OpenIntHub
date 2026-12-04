<script lang="ts">
	import { Braces, Gift, GitBranch, Lock, Server } from '@lucide/svelte';
	import { t } from '#lib/i18n/index.svelte';

	interface Flags {
		open_source?: boolean | null;
		self_hostable?: boolean | null;
		api_available?: boolean | null;
		free_api_available?: boolean | null;
		account_required?: boolean | null;
	}

	let { source, withLabels = false }: { source: Flags; withLabels?: boolean } = $props();

	const items = $derived([
		{ on: source.open_source === true, icon: GitBranch, label: t('source.field.openSource') },
		{ on: source.self_hostable === true, icon: Server, label: t('source.field.selfHostable') },
		{ on: source.api_available === true, icon: Braces, label: t('source.field.apiAvailable') },
		{ on: source.free_api_available === true, icon: Gift, label: t('source.field.freeApi') },
		{ on: source.account_required === true, icon: Lock, label: t('source.field.accountRequired') }
	].filter((item) => item.on));
</script>

<ul class="inline-flex flex-wrap items-center gap-1.5" aria-label={t('source.section.access')}>
	{#each items as item (item.label)}
		{@const Icon = item.icon}
		<li
			class="inline-flex items-center gap-1 rounded-md border border-border bg-surface-2 px-1.5 py-0.5 text-[11px] text-text-muted"
			title={item.label}
		>
			<Icon class="size-3.5" aria-hidden="true" />
			{#if withLabels}<span>{item.label}</span>{:else}<span class="sr-only">{item.label}</span>{/if}
		</li>
	{/each}
</ul>
