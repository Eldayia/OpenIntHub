<script lang="ts">
	import {
		ChevronRight,
		Lightbulb,
		ListOrdered,
		TriangleExclamationPoint
	} from '@lucide/svelte';
	import type { PageData } from './$types';
	import type { WorkflowStepRead } from '#lib/api/types';
	import { t } from '#lib/i18n/index.svelte';
	import StatusChip from '#lib/components/StatusChip.svelte';
	import DetailField from '#lib/components/DetailField.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';

	let { data }: { data: PageData } = $props();

	const workflow = $derived(data.workflow.data);
	const error = $derived(data.workflow.error);
	/**
	 * The API answers `workflow_not_found` for a missing (or unpublished) slug;
	 * a bare 404 means the workflows router is not deployed on this server.
	 */
	const notFound = $derived(error?.status === 404 && error.code === 'workflow_not_found');

	/** Recommended ids the API could not resolve into a source. */
	function unresolved(step: WorkflowStepRead): number {
		return Math.max(0, new Set(step.recommended_source_ids).size - (step.recommended_sources?.length ?? 0));
	}

	function stepCount(n: number): string {
		return n === 1 ? '1 étape' : t('workflows.steps', { n });
	}
</script>

<svelte:head>
	<title>{workflow?.title ?? t('workflows.loading')} - {t('app.name')}</title>
</svelte:head>

{#if !workflow}
	{#if notFound}
		<EmptyState title={t('workflows.notFound')}>
			<a href="/workflows" class="btn btn-primary">{t('workflows.back')}</a>
		</EmptyState>
	{:else if error?.status === 404}
		<FeatureUnavailable message={t('workflows.unavailable')} />
	{:else if error}
		<ApiDown />
	{:else}
		<div class="space-y-6" aria-busy="true">
			<p class="text-sm text-text-muted">{t('workflows.loading')}</p>
			<Skeleton class="h-40" />
			<Skeleton class="h-64" />
			<Skeleton class="h-64" />
		</div>
	{/if}
{:else}
	<nav aria-label="breadcrumb" class="mb-4">
		<ol class="flex flex-wrap items-center gap-1 text-xs text-text-muted">
			<li><a href="/workflows" class="link">{t('workflows.back')}</a></li>
			<li class="flex items-center gap-1" aria-hidden="true"><ChevronRight class="size-3" /></li>
			<li aria-current="page" class="max-w-xs truncate font-medium text-text">{workflow.title}</li>
		</ol>
	</nav>

	<article class="space-y-6">
		<header class="card p-5">
			<div class="flex flex-wrap items-center gap-2">
				<h1 class="min-w-0 flex-1 text-2xl font-bold text-text">{workflow.title}</h1>
				<StatusChip kind="difficulty" value={workflow.difficulty_level} />
				<span class="chip chip-muted">
					<ListOrdered class="size-3.5" aria-hidden="true" />
					{stepCount(workflow.steps.length)}
				</span>
			</div>

			<dl class="mt-3">
				<DetailField label={t('workflows.objective')}>
					<p class="whitespace-pre-wrap">{workflow.objective || t('common.noneYet')}</p>
				</DetailField>
				<DetailField label={t('workflows.prerequisites')}>
					<p class="whitespace-pre-wrap">{workflow.prerequisites || t('common.noneYet')}</p>
				</DetailField>
			</dl>

			{#if workflow.steps.length > 1}
				<nav class="mt-4" aria-label={t('workflows.steps', { n: workflow.steps.length })}>
					<ol class="flex flex-wrap gap-1.5">
						{#each workflow.steps as step, index (step.id)}
							{@const n = index + 1}
							<li>
								<a href="#step-{n}" class="badge hover:bg-accent-soft hover:text-accent">
									<span class="text-accent tabular-nums">{n}</span>
									{step.title}
								</a>
							</li>
						{/each}
					</ol>
				</nav>
			{/if}
		</header>

		{#if workflow.steps.length === 0}
			<EmptyState title={t('common.noneYet')} />
		{:else}
			<ol class="space-y-6">
				{#each workflow.steps as step, index (step.id)}
					{@const n = index + 1}
					{@const sources = step.recommended_sources ?? []}
					{@const missing = unresolved(step)}
					<li class="card scroll-mt-24 p-5" id="step-{n}">
						<h2 class="flex items-start gap-3 font-semibold text-text">
							<span
								class="flex size-7 shrink-0 items-center justify-center rounded-full bg-accent-soft text-xs text-accent tabular-nums"
								aria-hidden="true"
							>
								{n}
							</span>
							<span class="min-w-0 pt-0.5">
								<span class="block text-xs font-medium tracking-wide text-text-muted uppercase">
									{t('workflows.step', { n })}
								</span>
								{step.title}
							</span>
						</h2>

						{#if step.description}
							<p class="mt-3 text-sm whitespace-pre-wrap text-text">{step.description}</p>
						{/if}

						<section class="mt-4" aria-labelledby="step-{n}-sources">
							<h3 id="step-{n}-sources" class="mb-1.5 text-xs font-medium tracking-wide text-text-muted uppercase">
								{t('workflows.recommendedSources')}
							</h3>
							{#if sources.length > 0}
								<ul class="flex flex-wrap gap-1">
									{#each sources as source (source.id)}
										<li>
											<a
												href="/sources/{encodeURIComponent(source.id)}"
												class="badge hover:bg-accent-soft hover:text-accent"
											>
												{source.name}
											</a>
										</li>
									{/each}
								</ul>
							{:else if missing === 0}
								<p class="text-sm text-text-muted">{t('workflows.noRecommendedSources')}</p>
							{/if}
							{#if missing > 0}
								<p class="mt-1 text-xs text-text-muted">{missing} {t('workflows.sourcesMissing')}</p>
							{/if}
						</section>

						{#if step.tips}
							<div class="mt-4 flex items-start gap-2 text-sm">
								<Lightbulb class="mt-0.5 size-4 shrink-0 text-info" aria-hidden="true" />
								<div>
									<p class="font-medium text-text">{t('workflows.tips')}</p>
									<p class="mt-0.5 whitespace-pre-wrap text-text-muted">{step.tips}</p>
								</div>
							</div>
						{/if}

						{#if step.precautions}
							<div class="mt-3 flex items-start gap-2 text-sm">
								<TriangleExclamationPoint class="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
								<div>
									<p class="font-medium text-text">{t('workflows.precautions')}</p>
									<p class="mt-0.5 whitespace-pre-wrap text-text-muted">{step.precautions}</p>
								</div>
							</div>
						{/if}
					</li>
				{/each}
			</ol>
		{/if}
	</article>
{/if}
