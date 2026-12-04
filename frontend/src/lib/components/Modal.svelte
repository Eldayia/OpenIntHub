<script lang="ts">
	import { tick } from 'svelte';
	import { fade, scale } from 'svelte/transition';
	import type { Snippet } from 'svelte';
	import { X } from '@lucide/svelte';
	import { t } from '#lib/i18n/index.svelte';

	let {
		open = false,
		title = '',
		onClose,
		children,
		footer = undefined,
		size = 'md'
	}: {
		open?: boolean;
		title?: string;
		onClose: () => void;
		children: Snippet;
		footer?: Snippet;
		size?: 'md' | 'lg' | 'xl';
	} = $props();

	const sizes = { md: 'max-w-lg', lg: 'max-w-2xl', xl: 'max-w-4xl' } as const;

	let panel = $state<HTMLElement | null>(null);
	let previouslyFocused: HTMLElement | null = null;

	$effect(() => {
		if (open) {
			previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null;
			void tick().then(() => panel?.focus());
		} else if (previouslyFocused) {
			previouslyFocused.focus();
			previouslyFocused = null;
		}
	});

	function onKey(event: KeyboardEvent) {
		if (open && event.key === 'Escape') {
			event.preventDefault();
			onClose();
		}
	}
</script>

<svelte:window onkeydown={onKey} />

{#if open}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button
			type="button"
			class="absolute inset-0 cursor-default bg-slate-950/60 backdrop-blur-sm"
			aria-label={t('common.close')}
			onclick={onClose}
			transition:fade={{ duration: 150 }}
		></button>
		<div
			bind:this={panel}
			role="dialog"
			aria-modal="true"
			aria-label={title}
			tabindex="-1"
			class="modal-panel relative {sizes[size]} outline-none"
			transition:scale={{ start: 0.96, duration: 150 }}
		>
			<header class="mb-4 flex items-start justify-between gap-4">
				<h2 class="text-lg font-semibold text-text">{title}</h2>
				<button type="button" class="btn btn-ghost btn-icon -mr-2 -mt-1 shrink-0" onclick={onClose} aria-label={t('common.close')}>
					<X class="size-4" aria-hidden="true" />
				</button>
			</header>
			{@render children()}
			{#if footer}
				<footer class="mt-6 flex flex-wrap justify-end gap-2">{@render footer()}</footer>
			{/if}
		</div>
	</div>
{/if}
