<script lang="ts">
	import type { Snippet } from 'svelte';
	import { t } from '#lib/i18n/index.svelte';
	import Modal from './Modal.svelte';

	let {
		open = false,
		title = '',
		message = '',
		confirmLabel = '',
		cancelLabel = '',
		danger = false,
		onconfirm,
		oncancel,
		children = undefined
	}: {
		open?: boolean;
		title?: string;
		message?: string;
		confirmLabel?: string;
		cancelLabel?: string;
		danger?: boolean;
		onconfirm: () => void;
		oncancel: () => void;
		children?: Snippet;
	} = $props();
</script>

<Modal {open} {title} onClose={oncancel}>
	<p class="text-sm text-text-muted">{message}</p>
	{#if children}
		<div class="mt-3">{@render children()}</div>
	{/if}
	{#snippet footer()}
		<button type="button" class="btn btn-ghost" onclick={oncancel}>{cancelLabel || t('common.cancel')}</button>
		<button type="button" class="btn {danger ? 'btn-danger' : 'btn-primary'}" onclick={onconfirm}>
			{confirmLabel || t('common.confirm')}
		</button>
	{/snippet}
</Modal>
