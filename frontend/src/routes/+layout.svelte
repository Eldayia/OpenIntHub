<script lang="ts">
	import '../app.css';
	import { onMount } from 'svelte';
	import type { Snippet } from 'svelte';
	import { dev } from '$app/env';
	import { theme } from '#lib/stores/theme.svelte';
	import { i18n } from '#lib/i18n/index.svelte';
	import Toaster from '#lib/components/Toaster.svelte';

	let { children }: { children: Snippet } = $props();

	onMount(() => {
		theme.init();
		i18n.init();
		if ('serviceWorker' in navigator && !dev) {
			navigator.serviceWorker.register('/service-worker.js').catch(() => {
				// PWA shell is a nicety: ignore registration failures (private mode...)
			});
		}
	});
</script>

{@render children()}
<Toaster />
