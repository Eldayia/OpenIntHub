<script lang="ts">
	import { goto } from '$app/navigation';
	import type { PageData } from './$types';
	import type { SourceRead } from '#lib/api/types';
	import { t } from '#lib/i18n/index.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import SourceForm from '#lib/components/SourceForm.svelte';

	let { data }: { data: PageData } = $props();

	const categories = $derived(data.categories.data ?? []);
	const tags = $derived(data.tags.data ?? []);

	function onCreated(source: SourceRead) {
		void goto('/sources/' + source.id);
	}
</script>

<svelte:head>
	<title>{t('sources.new.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('sources.new.title')} subtitle={t('sources.new.subtitle')} />

{#if data.categories.error || data.tags.error}
	<p class="mb-4 text-sm text-text-muted">{t('sources.new.partialData')}</p>
{/if}

<SourceForm {categories} {tags} {onCreated} />
