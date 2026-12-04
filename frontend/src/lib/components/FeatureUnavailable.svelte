<script lang="ts">
	import { CircleExclamationPoint } from '@lucide/svelte';
	import { t } from '#lib/i18n/index.svelte';

	/** "This feature is not deployed on this server yet" (API answered 404). */
	let { message = '' }: { message?: string } = $props();
</script>

<div class="card p-8">
	<div class="mx-auto flex max-w-md flex-col items-center gap-3 text-center">
		<span class="flex size-12 items-center justify-center rounded-full bg-muted-soft text-muted">
			<CircleExclamationPoint class="size-6" aria-hidden="true" />
		</span>
		<h2 class="text-lg font-semibold text-text">{t('common.featureUnavailable')}</h2>
		<p class="text-sm text-text-muted">{message || t('common.featureUnavailableHint')}</p>
	</div>
</div>
