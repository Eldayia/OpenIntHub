<script lang="ts">
	import { navigating, page } from '$app/state';
	import { refreshAll } from '$app/navigation';
	import {
		BadgeCheck,
		ClipboardCheck,
		Coins,
		Compass,
		FolderTree,
		Gift,
		GitBranch,
		Inbox,
		LayoutGrid,
		Lightbulb,
		RefreshCw,
		Sparkles,
		Star,
		TriangleExclamationPoint
	} from '@lucide/svelte';
	import type { PageData } from './$types';
	import { t, intlLocale } from '#lib/i18n/index.svelte';
	import { describeCron, formatDateTime, formatNumber, relativeTime } from '#lib/utils/format';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';

	let { data }: { data: PageData } = $props();

	const loading = $derived(navigating.to?.url.pathname === page.url.pathname);
	const stats = $derived(data.stats.data);

	const cards = $derived.by(() => {
		const totals = stats?.totals;
		return [
			{ label: t('dashboard.totals.sources'), value: totals?.sources, icon: LayoutGrid, tone: 'bg-accent-soft text-accent', href: '/explorer' },
			{ label: t('dashboard.totals.categories'), value: totals?.categories, icon: FolderTree, tone: 'bg-info-soft text-info', href: '/arborescence' },
			{ label: t('dashboard.totals.free'), value: totals?.free, icon: Gift, tone: 'bg-success-soft text-success', href: '/explorer?pricing_model=free' },
			{ label: t('dashboard.totals.openSource'), value: totals?.open_source, icon: GitBranch, tone: 'bg-success-soft text-success', href: '/explorer?open_source=true' },
			{ label: t('dashboard.totals.recent'), value: totals?.recent, icon: Sparkles, tone: 'bg-accent-soft text-accent', href: '/nouveautes' },
			{ label: t('dashboard.totals.verified'), value: totals?.verified, icon: BadgeCheck, tone: 'bg-success-soft text-success', href: '/explorer?verification_status=verified' },
			{ label: t('dashboard.totals.unavailable'), value: totals?.unavailable, icon: TriangleExclamationPoint, tone: 'bg-danger-soft text-danger', href: '/explorer?availability_status=temporarily_unavailable' },
			{ label: t('dashboard.totals.pricingUnknown'), value: totals?.pricing_unknown, icon: Coins, tone: 'bg-warning-soft text-warning', href: '/explorer?pricing_model=unknown' },
			{ label: t('dashboard.totals.pendingSubmissions'), value: totals?.pending_submissions, icon: Inbox, tone: 'bg-info-soft text-info', href: '/suggestions' },
			{ label: t('dashboard.totals.favorites'), value: stats?.favorites_count, icon: Star, tone: 'bg-warning-soft text-warning', href: '/favoris' }
		];
	});

	const quickLinks = $derived([
		{ href: '/explorer', label: t('dashboard.explore'), hint: t('dashboard.exploreHint'), icon: Compass },
		{ href: '/arborescence', label: t('dashboard.tree'), hint: t('dashboard.treeHint'), icon: FolderTree },
		{ href: '/a-verifier', label: t('dashboard.verify'), hint: t('dashboard.verifyHint'), icon: ClipboardCheck },
		{ href: '/suggestions', label: t('dashboard.suggest'), hint: t('dashboard.suggestHint'), icon: Lightbulb }
	]);
</script>

<svelte:head>
	<title>{t('dashboard.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('dashboard.title')} subtitle={t('dashboard.subtitle')}>
	{#if stats?.generated_at}
		<p class="text-xs text-text-muted">{t('dashboard.generatedAt', { date: formatDateTime(stats.generated_at, intlLocale()) })}</p>
	{/if}
	{#snippet actions()}
		<button type="button" class="btn btn-ghost" onclick={() => refreshAll()} disabled={loading}>
			<RefreshCw class="size-4 {loading ? 'animate-spin' : ''}" aria-hidden="true" />
			{t('common.refresh')}
		</button>
	{/snippet}
</PageHeader>

{#if data.stats.error}
	<ApiDown />
{:else if !stats}
	<p class="mb-4 text-sm text-text-muted">{t('dashboard.loading')}</p>
	<section class="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5" aria-hidden="true">
		{#each Array(10) as _}
			<Skeleton class="h-24" />
		{/each}
	</section>
	<div class="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
		<Skeleton class="h-64 lg:col-span-2" />
		<Skeleton class="h-64" />
	</div>
{:else}
	<section class="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5" aria-label={t('dashboard.stats')}>
		{#each cards as card (card.label)}
			<a href={card.href} class="card card-hover flex items-center gap-3 p-4 {loading ? 'opacity-60' : ''}">
				<span class="flex size-10 shrink-0 items-center justify-center rounded-lg {card.tone}">
					<card.icon class="size-5" aria-hidden="true" />
				</span>
				<span class="min-w-0">
					<span class="block text-2xl font-bold tabular-nums text-text">{formatNumber(card.value, intlLocale())}</span>
					<span class="block text-xs text-text-muted">{card.label}</span>
				</span>
			</a>
		{/each}
	</section>

	<div class="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
		<section class="card p-5 lg:col-span-2" aria-labelledby="recent-title">
			<h2 id="recent-title" class="mb-3 font-semibold text-text">{t('dashboard.recentChanges')}</h2>
			{#if stats.recent_changes.length === 0}
				<p class="text-sm text-text-muted">{t('dashboard.emptyRecent')}</p>
			{:else}
				<ol class="divide-y divide-border">
					{#each stats.recent_changes as entry (`${entry.id}-${entry.created_at}`)}
						{@const details = entry.details as Record<string, unknown>}
						<li class="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5">
							<span class="chip chip-accent font-mono">{entry.action}</span>
							<span class="text-sm font-medium text-text">
								{typeof details.name === 'string' ? details.name : (typeof details.title === 'string' ? details.title : (entry.entity_type ?? '-'))}
							</span>
							{#if entry.entity_id}
								<span class="font-mono text-[11px] text-text-muted">{entry.entity_id.slice(0, 8)}</span>
							{/if}
							<span class="ml-auto flex items-center gap-2 text-xs text-text-muted">
								<span>{entry.user_email ?? t('history.unknownUser')}</span>
								<time datetime={entry.created_at} title={formatDateTime(entry.created_at, intlLocale())}>{relativeTime(entry.created_at, intlLocale())}</time>
							</span>
						</li>
					{/each}
				</ol>
			{/if}
		</section>

		<div class="space-y-6">
			<section class="card p-5" aria-labelledby="upcoming-title">
				<h2 id="upcoming-title" class="mb-3 font-semibold text-text">{t('dashboard.upcoming')}</h2>
				{#if stats.upcoming_verifications.length === 0}
					<p class="text-sm text-text-muted">{t('dashboard.emptyUpcoming')}</p>
				{:else}
					<ul class="space-y-3">
						{#each stats.upcoming_verifications as job (job.id)}
							<li class="flex items-start gap-3">
								<span class="chip chip-info mt-0.5 font-mono">{job.job_type}</span>
								<div class="min-w-0 flex-1">
									<p class="text-sm text-text">
										{formatDateTime(job.next_run_at, intlLocale())}
										<span class="text-xs text-text-muted">({relativeTime(job.next_run_at, intlLocale())})</span>
									</p>
									<p class="text-xs text-text-muted">{describeCron(job.schedule_cron, t)}</p>
								</div>
							</li>
						{/each}
					</ul>
				{/if}
			</section>

			<section class="card p-5" aria-labelledby="quick-title">
				<h2 id="quick-title" class="mb-3 font-semibold text-text">{t('dashboard.quickLinks')}</h2>
				<ul class="space-y-2">
					{#each quickLinks as link (link.href)}
						<li>
							<a href={link.href} class="flex items-center gap-3 rounded-lg border border-border p-3 transition-colors hover:bg-surface-2">
								<link.icon class="size-5 shrink-0 text-accent" aria-hidden="true" />
								<span class="min-w-0">
									<span class="block text-sm font-medium text-text">{link.label}</span>
									<span class="block line-clamp-2 text-xs text-text-muted">{link.hint}</span>
								</span>
							</a>
						</li>
					{/each}
				</ul>
			</section>
		</div>
	</div>
{/if}
