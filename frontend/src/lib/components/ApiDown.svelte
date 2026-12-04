<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { RefreshCw, WifiOff } from '@lucide/svelte';
	import { t } from '#lib/i18n/index.svelte';

	let { compact = false }: { compact?: boolean } = $props();
</script>

{#if compact}
	<div class="alert alert-danger" role="alert">
		<WifiOff class="size-4 shrink-0" aria-hidden="true" />
		<div class="min-w-0 flex-1">
			<p class="font-medium">{t('common.apiDown')}</p>
			<p class="mt-0.5 text-xs opacity-90">{t('common.apiDownHint')}</p>
		</div>
		<button type="button" class="btn btn-ghost btn-sm shrink-0" onclick={() => refreshAll()}>
			<RefreshCw class="size-3.5" aria-hidden="true" />
			{t('common.retry')}
		</button>
	</div>
{:else}
	<div class="card p-8">
		<div class="mx-auto flex max-w-md flex-col items-center gap-3 text-center">
			<span class="flex size-12 items-center justify-center rounded-full bg-danger-soft text-danger">
				<WifiOff class="size-6" aria-hidden="true" />
			</span>
			<h2 class="text-lg font-semibold text-text">{t('common.apiDown')}</h2>
			<p class="text-sm text-text-muted">{t('common.apiDownHint')}</p>
			<button type="button" class="btn btn-primary mt-2" onclick={() => refreshAll()}>
				<RefreshCw class="size-4" aria-hidden="true" />
				{t('common.retry')}
			</button>
		</div>
	</div>
{/if}
