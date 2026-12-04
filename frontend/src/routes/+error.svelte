<script lang="ts">
	import { page } from '$app/state';
	import { dev } from '$app/env';
	import { House, WifiOff } from '@lucide/svelte';
	import { t } from '#lib/i18n/index.svelte';

	const status = $derived(page.status);
	const isApiDown = $derived(status === 502 || status === 503 || status === 504);
	const title = $derived(
		isApiDown
			? t('error.apiDown')
			: status === 404
				? t('error.404')
				: status === 403
					? t('error.403')
					: t('error.default')
	);
	const hint = $derived(
		isApiDown
			? t('error.apiDownHint')
			: status === 404
				? t('error.404Hint')
				: status === 403
					? t('error.403Hint')
					: t('error.defaultHint')
	);
</script>

<svelte:head>
	<title>{title} - {t('app.name')}</title>
</svelte:head>

<main class="flex min-h-dvh items-center justify-center p-6">
	<div class="card w-full max-w-lg p-8 text-center">
		<span class="mx-auto flex size-14 items-center justify-center rounded-full bg-accent-soft text-accent">
			{#if isApiDown}
				<WifiOff class="size-7" aria-hidden="true" />
			{:else}
				<span class="text-2xl font-bold">{status}</span>
			{/if}
		</span>
		<p class="mt-4 font-mono text-xs tracking-[0.3em] text-accent uppercase">{status}</p>
		<h1 class="mt-1 text-2xl font-bold text-text">{title}</h1>
		<p class="mt-2 text-sm text-text-muted">{hint}</p>
		{#if page.error instanceof Error && dev && page.error.message}
			<pre class="mt-4 overflow-x-auto rounded-lg bg-surface-2 p-3 text-left text-xs text-text-muted">{page.error.message}</pre>
		{/if}
		<a href="/" class="btn btn-primary mt-6">
			<House class="size-4" aria-hidden="true" />
			{t('error.home')}
		</a>
	</div>
</main>
