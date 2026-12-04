<script lang="ts">
	import { fly } from 'svelte/transition';
	import { CircleCheck, CircleX, Info, TriangleExclamationPoint, X } from '@lucide/svelte';
	import { toasts, toast, type ToastKind } from '#lib/stores/toast.svelte';
	import { t } from '#lib/i18n/index.svelte';

	const icons: Record<ToastKind, typeof Info> = {
		success: CircleCheck,
		error: CircleX,
		info: Info,
		warning: TriangleExclamationPoint
	};
	const tones: Record<ToastKind, string> = {
		success: 'text-success',
		error: 'text-danger',
		info: 'text-info',
		warning: 'text-warning'
	};
</script>

<div
	class="pointer-events-none fixed inset-x-0 bottom-0 z-[60] flex flex-col items-center gap-2 p-4 sm:items-end"
	aria-live="polite"
>
	{#each toasts.items as item (item.id)}
		{@const Icon = icons[item.kind]}
		<div
			transition:fly={{ y: 16, duration: 200 }}
			class="pointer-events-auto flex w-full max-w-sm items-start gap-3 rounded-xl border border-border bg-surface p-4 shadow-lg"
			role={item.kind === 'error' ? 'alert' : 'status'}
		>
			<Icon class="mt-0.5 size-5 shrink-0 {tones[item.kind]}" aria-hidden="true" />
			<div class="min-w-0 flex-1">
				<p class="text-sm font-medium text-text">{item.message}</p>
				{#if item.detail}
					<p class="mt-0.5 line-clamp-3 text-xs break-words text-text-muted">{item.detail}</p>
				{/if}
			</div>
			<button
				type="button"
				class="btn btn-ghost btn-icon -m-1 size-7 shrink-0"
				onclick={() => toast.dismiss(item.id)}
				aria-label={t('toast.dismiss')}
			>
				<X class="size-4" aria-hidden="true" />
			</button>
		</div>
	{/each}
</div>
