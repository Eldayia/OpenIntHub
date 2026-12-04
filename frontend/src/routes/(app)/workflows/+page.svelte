<script lang="ts">
	import { ListOrdered } from '@lucide/svelte';
	import type { PageData } from './$types';
	import { t } from '#lib/i18n/index.svelte';
	import { isNotFound } from '#lib/utils/load';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import StatusChip from '#lib/components/StatusChip.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';

	let { data }: { data: PageData } = $props();

	const workflows = $derived(data.workflows.data ?? []);

	function stepCount(n: number): string {
		return n === 1 ? '1 étape' : t('workflows.steps', { n });
	}
</script>

<svelte:head>
	<title>{t('workflows.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('workflows.title')} subtitle={t('workflows.subtitle')} />

{#if data.workflows.error}
	{#if isNotFound(data.workflows.error)}
		<FeatureUnavailable message={t('workflows.unavailable')} />
	{:else}
		<ApiDown />
	{/if}
{:else if !data.workflows.data}
	<p class="mb-4 text-sm text-text-muted">{t('workflows.loading')}</p>
	<ul class="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-busy="true">
		{#each Array(3) as _}
			<li><Skeleton class="h-36" /></li>
		{/each}
	</ul>
{:else if workflows.length === 0}
	<EmptyState title={t('workflows.empty')} />
{:else}
	<ul class="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
		{#each workflows as workflow (workflow.id)}
			<li>
				<a
					href="/workflows/{encodeURIComponent(workflow.slug)}"
					class="card card-hover flex h-full flex-col p-4"
				>
					<div class="flex flex-wrap items-start gap-2">
						<h2 class="min-w-0 flex-1 font-semibold text-text">{workflow.title}</h2>
						<StatusChip kind="difficulty" value={workflow.difficulty_level} />
					</div>
					{#if workflow.objective}
						<p class="mt-1.5 line-clamp-3 text-sm text-text-muted">{workflow.objective}</p>
					{/if}
					<p class="mt-auto flex items-center gap-1.5 pt-3 text-xs text-text-muted">
						<ListOrdered class="size-3.5 shrink-0" aria-hidden="true" />
						{stepCount(workflow.steps.length)}
					</p>
				</a>
			</li>
		{/each}
	</ul>
{/if}
