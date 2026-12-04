<script lang="ts">
	import { fade, fly } from 'svelte/transition';
	import { ChevronsDown, ChevronsUp, RotateCcw, Search, X, ZoomIn, ZoomOut } from '@lucide/svelte';
	import type { PageProps } from './$types';
	import { hierarchy, tree as d3tree } from 'd3-hierarchy';
	import { select } from 'd3-selection';
	import { zoom, zoomIdentity } from 'd3-zoom';
	import type { ZoomBehavior, ZoomTransform } from 'd3-zoom';
	import { api } from '#lib/api/endpoints';
	import type { AvailabilityStatus, CategoryNode, SourceListItem } from '#lib/api/types';
	import { t } from '#lib/i18n/index.svelte';
	import { toast } from '#lib/stores/toast.svelte';
	import { isNotFound, safe } from '#lib/utils/load';
	import { statusMeta } from '#lib/utils/status';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import SourceCard from '#lib/components/SourceCard.svelte';

	let { data }: PageProps = $props();

	interface TreeNode {
		id: string;
		slug: string | null;
		name: string;
		description: string | null;
		source_count: number;
		archived: boolean;
		children: TreeNode[];
	}

	function toNode(category: CategoryNode): TreeNode {
		return {
			id: category.id,
			slug: category.slug,
			name: category.name,
			description: category.description,
			source_count: category.source_count,
			archived: category.is_archived,
			children: category.children.map(toNode)
		};
	}

	/* A synthetic root turns the category forest into a single tree.
	 * `source_count` already includes descendants, so the root badge stays
	 * empty rather than double-counting. */
	const root = $derived.by(() => {
		const children = (data.tree.data ?? []).map(toNode);
		return {
			id: 'root',
			slug: null,
			name: 'OpenINT Hub',
			description: null,
			source_count: 0,
			archived: false,
			children
		} satisfies TreeNode;
	});

	const nodesById = $derived.by(() => {
		const map = new Map<string, TreeNode>();
		const visit = (node: TreeNode) => {
			map.set(node.id, node);
			for (const child of node.children) visit(child);
		};
		visit(root);
		return map;
	});

	const parentById = $derived.by(() => {
		const map = new Map<string, string | null>();
		const visit = (node: TreeNode, parent: string | null) => {
			map.set(node.id, parent);
			for (const child of node.children) visit(child, node.id);
		};
		visit(root, null);
		return map;
	});

	/* Collapsed nodes hide their descendants. */
	let expanded = $state(new Set<string>(['root']));

	function toggleNode(id: string) {
		if (expanded.has(id)) expanded.delete(id);
		else expanded.add(id);
	}

	function expandAll() {
		expanded = new Set(nodesById.keys());
	}

	function collapseAll() {
		expanded = new Set<string>(['root']);
	}

	/* Search: matches get an accent ring, and their ancestors expand so the
	 * matched nodes become visible. */
	let query = $state('');

	const matches = $derived.by(() => {
		const needle = query.trim().toLowerCase();
		const set = new Set<string>();
		if (!needle) return set;
		const visit = (node: TreeNode) => {
			if (node.name.toLowerCase().includes(needle)) set.add(node.id);
			for (const child of node.children) visit(child);
		};
		visit(root);
		return set;
	});

	$effect(() => {
		if (matches.size === 0) return;
		const ids = new Set<string>();
		for (const match of matches) {
			let current: string | null = match;
			while (current) {
				ids.add(current);
				current = parentById.get(current) ?? null;
			}
		}
		for (const id of ids) expanded.add(id);
	});

	/* d3-hierarchy layout, filtered by the expanded set. */
	const layout = d3tree<TreeNode>().nodeSize([44, 320]);

	const view = $derived.by(() => {
		const hierarchyRoot = hierarchy<TreeNode>(
			root,
			(node) => (expanded.has(node.id) && node.children.length > 0 ? node.children : null)
		);
		const laid = layout(hierarchyRoot);
		return { nodes: laid.descendants(), links: laid.links() };
	});

	function linkPath(source: { x: number; y: number }, target: { x: number; y: number }): string {
		const midX = (source.y + target.y) / 2;
		return `M ${source.y} ${source.x} C ${midX} ${source.x}, ${midX} ${target.x}, ${target.y} ${target.x}`;
	}

	function sourcesLabel(count: number): string {
		return count === 1 ? t('tree.sourcesOne') : t('tree.sources', { n: count });
	}

	function statusFill(status: AvailabilityStatus | null | undefined): string {
		const meta = statusMeta('availability', status);
		return `var(--${meta.tone})`;
	}

	/* d3-zoom, driven through an action so the whole tree stays
	 * Svelte-rendered. */
	let svgEl = $state<SVGSVGElement | undefined>(undefined);
	let viewport = $state<ZoomTransform>(zoomIdentity);
	let zoomBehavior: ZoomBehavior<SVGSVGElement, unknown> | null = null;

	function zoomable(element: SVGSVGElement) {
		const behavior = zoom<SVGSVGElement, unknown>()
			.scaleExtent([0.2, 4])
			.on('zoom', (event) => {
				viewport = event.transform;
			});
		zoomBehavior = behavior;
		select(element).call(behavior);
		return {
			destroy() {
				select(element).on('.zoom', null);
				zoomBehavior = null;
			}
		};
	}

	function zoomBy(factor: number) {
		if (!svgEl || !zoomBehavior) return;
		select(svgEl).call(zoomBehavior.scaleBy, factor);
	}

	/* Narrow canvases fit the width as well. The fitted box counts what
	 * extends past the node centres: the expand button left of the root and
	 * the badge + name label right of the deepest nodes (224px measured on the
	 * longest label of the catalog). */
	const NARROW_WIDTH = 640;
	const BUTTON_EXTENT = 28;
	const LABEL_EXTENT = 224;

	function fitView() {
		if (!svgEl || !zoomBehavior) return;
		const nodes = view.nodes;
		if (nodes.length === 0) return;
		const rect = svgEl.getBoundingClientRect();
		const xs = nodes.map((node) => node.x);
		const ys = nodes.map((node) => node.y);
		const minX = Math.min(...xs);
		const maxX = Math.max(...xs);
		const minY = Math.min(...ys);
		const maxY = Math.max(...ys);
		const padding = 40;
		const narrow = rect.width < NARROW_WIDTH;
		const spanX = Math.max(maxY - minY, 1) + (narrow ? BUTTON_EXTENT + LABEL_EXTENT : 0);
		const spanY = Math.max(maxX - minX, 1);
		const k = Math.min(
			1.25,
			Math.max(0.2, Math.min((rect.width - padding * 2) / spanX, (rect.height - padding * 2) / spanY))
		);
		const centerX = (minX + maxX) / 2;
		/* Midpoint of the fitted box: the node centres, or that span extended
		 * by the button and the label on narrow canvases. */
		const centerY = (minY + maxY) / 2 + (narrow ? (LABEL_EXTENT - BUTTON_EXTENT) / 2 : 0);
		const next = zoomIdentity
			.translate(rect.width / 2 - k * centerY, rect.height / 2 - k * centerX)
			.scale(k);
		select(svgEl).call(zoomBehavior.transform, next);
	}

	let centered = false;
	$effect(() => {
		if (!svgEl || centered) return;
		centered = true;
		fitView();
	});

	/* Below the `sm` breakpoint (Tailwind's 640px) the canvas is too narrow
	 * for corner controls: they move into the toolbar row. The server renders
	 * the wide layout and the effect switches on the client, so the group is
	 * never in the DOM twice. */
	let narrow = $state(false);

	$effect(() => {
		const query = window.matchMedia('(min-width: 640px)');
		const sync = () => {
			narrow = !query.matches;
		};
		sync();
		query.addEventListener('change', sync);
		return () => query.removeEventListener('change', sync);
	});

	/* Right slide-over with the sources of the clicked category. */
	let panelNode = $state<TreeNode | null>(null);
	let panelSources = $state<SourceListItem[] | null>(null);
	let panelLoading = $state(false);
	let panelSeq = 0;

	async function openPanel(node: TreeNode) {
		panelNode = node;
		panelLoading = true;
		panelSources = null;
		const seq = ++panelSeq;
		const result = await safe(() =>
			api.sources.list(node.slug ? { category_slug: node.slug, per_page: 50 } : { per_page: 50 })
		);
		if (seq !== panelSeq) return;
		panelLoading = false;
		if (result.error) {
			panelSources = [];
			toast.error(t('error.default'));
			return;
		}
		panelSources = result.data?.items ?? [];
	}

	function closePanel() {
		panelSeq++;
		panelNode = null;
		panelSources = null;
		panelLoading = false;
	}

	function parentName(id: string): string | null {
		const parentId = parentById.get(id) ?? null;
		if (!parentId) return null;
		return nodesById.get(parentId)?.name ?? null;
	}

	const panelWorst = $derived(
		panelNode ? statusMeta('availability', data.statuses.get(panelNode.id) ?? null) : null
	);
</script>

<svelte:head>
	<title>{t('tree.title')} - {t('app.name')}</title>
</svelte:head>

<svelte:window onkeydown={(event) => event.key === 'Escape' && panelNode && closePanel()} />

<PageHeader title={t('tree.title')} subtitle={t('tree.subtitle')} />

{#if data.tree.error}
	{#if isNotFound(data.tree.error)}
		<FeatureUnavailable />
	{:else}
		<EmptyState title={t('error.apiDown')} />
	{/if}
{:else if (data.tree.data ?? []).length === 0}
	<EmptyState title={t('tree.empty')} />
{:else}
	<div class="mb-3 flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:gap-2">
		<div class="relative min-w-56 flex-1">
			<Search
				class="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-text-muted"
				aria-hidden="true"
			/>
			<input
				class="input pl-9"
				type="search"
				placeholder={t('tree.searchPlaceholder')}
				aria-label={t('tree.searchPlaceholder')}
				bind:value={query}
			/>
		</div>
		{#if query.trim()}
			<span class="text-sm text-text-muted">
				{#if matches.size === 0}
					{t('tree.noMatch')}
				{:else}
					{matches.size === 1 ? t('tree.matchOne') : t('tree.matches', { n: matches.size })}
				{/if}
			</span>
		{/if}
		<div class="ml-auto flex items-center gap-2 sm:gap-1">
			<button
				type="button"
				class="btn btn-ghost size-11"
				onclick={expandAll}
				title={t('tree.expandAll')}
				aria-label={t('tree.expandAll')}
			>
				<ChevronsDown class="size-4" aria-hidden="true" />
			</button>
			<button
				type="button"
				class="btn btn-ghost size-11"
				onclick={collapseAll}
				title={t('tree.collapseAll')}
				aria-label={t('tree.collapseAll')}
			>
				<ChevronsUp class="size-4" aria-hidden="true" />
			</button>
			{#if narrow}
				<div class="flex gap-2">
					{@render zoomButtons()}
				</div>
			{/if}
		</div>
	</div>

	<div class="relative">
		<svg bind:this={svgEl} use:zoomable class="h-[70vh] w-full touch-none" aria-label={t('tree.svgLabel')}>
			<g transform={`translate(${viewport.x},${viewport.y}) scale(${viewport.k})`}>
				{#each view.links as link (link.source.data.id + ':' + link.target.data.id)}
					<path class="fill-none stroke-border" stroke-width="1.5" d={linkPath(link.source, link.target)} />
				{/each}
				{#each view.nodes as node (node.data.id)}
					{@const item = node.data}
					{@const status = data.statuses.get(item.id) ?? null}
					<g
						class="cursor-pointer"
						transform={`translate(${node.y},${node.x})`}
						role="button"
						tabindex="0"
						aria-label={`${item.name} (${sourcesLabel(item.source_count)})`}
						onclick={() => openPanel(item)}
						onkeydown={(event) => {
							if (event.key === 'Enter' || event.key === ' ') {
								event.preventDefault();
								openPanel(item);
							}
						}}
					>
						<title>{item.name} - {sourcesLabel(item.source_count)}</title>
						{#if item.children.length > 0}
							<g
								class="cursor-pointer"
								role="button"
								tabindex="0"
								aria-label={t('tree.toggle')}
								onclick={(event) => {
									event.stopPropagation();
									toggleNode(item.id);
								}}
								onkeydown={(event) => {
									if (event.key === 'Enter' || event.key === ' ') {
										event.preventDefault();
										event.stopPropagation();
										toggleNode(item.id);
									}
								}}
							>
								<rect
									class="fill-surface-2 stroke-border"
									x="-28"
									y="-9"
									width="18"
									height="18"
									rx="4"
									stroke-width="1"
								/>
								<text
									class="fill-text-muted select-none"
									x="-19"
									y="4"
									text-anchor="middle"
									font-size="12"
								>
									{expanded.has(item.id) ? '-' : '+'}
								</text>
							</g>
						{/if}
						<circle r="7" class="stroke-surface" stroke-width="2" style={`fill: ${statusFill(status)}`} />
						{#if matches.has(item.id)}
							<circle r="12" class="fill-none stroke-accent" stroke-width="2.5" />
						{/if}
						{#if item.source_count > 0}
							{@const badgeWidth = 16 + String(item.source_count).length * 7}
							<g transform="translate(12, 0)">
								<rect
									class="fill-surface-2 stroke-border"
									y="-9"
									width={badgeWidth}
									height="18"
									rx="9"
									stroke-width="1"
								/>
								<text
									class="fill-text-muted select-none"
									x={badgeWidth / 2}
									y="3.5"
									text-anchor="middle"
									font-size="10"
								>
									{item.source_count}
								</text>
							</g>
							<text class="fill-text font-medium" x={12 + badgeWidth + 7} y="4.5" font-size="13">
								{item.name}
							</text>
						{:else}
							<text class="fill-text font-medium" x="12" y="4.5" font-size="13">
								{item.name}
							</text>
						{/if}
					</g>
				{/each}
			</g>
		</svg>
		{#if !narrow}
			<div class="absolute top-2 right-2 flex flex-col gap-1">
				{@render zoomButtons()}
			</div>
		{/if}
	</div>
	<p class="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-text-muted">
		<span>{t('tree.panHint')}</span>
		<span>{t('tree.legend')}</span>
		{#if !panelNode}
			<span>{t('tree.selectHint')}</span>
		{/if}
	</p>
{/if}

{#snippet zoomButtons()}
	<button
		type="button"
		class="btn btn-ghost size-11"
		onclick={() => zoomBy(1.25)}
		title={t('tree.zoomIn')}
		aria-label={t('tree.zoomIn')}
	>
		<ZoomIn class="size-4" aria-hidden="true" />
	</button>
	<button
		type="button"
		class="btn btn-ghost size-11"
		onclick={() => zoomBy(1 / 1.25)}
		title={t('tree.zoomOut')}
		aria-label={t('tree.zoomOut')}
	>
		<ZoomOut class="size-4" aria-hidden="true" />
	</button>
	<button
		type="button"
		class="btn btn-ghost size-11"
		onclick={fitView}
		title={t('tree.resetZoom')}
		aria-label={t('tree.resetZoom')}
	>
		<RotateCcw class="size-4" aria-hidden="true" />
	</button>
{/snippet}

{#if panelNode}
	<button
		type="button"
		class="fixed inset-0 z-40 bg-black/40"
		onclick={closePanel}
		aria-label={t('common.close')}
		transition:fade={{ duration: 150 }}
	></button>
	<div
		class="fixed top-0 right-0 z-50 flex h-full w-full max-w-md flex-col border-l border-border bg-surface shadow-2xl"
		role="dialog"
		aria-modal="true"
		aria-label={panelNode.name}
		transition:fly={{ x: 420, duration: 200 }}
	>
		<header class="flex items-start justify-between gap-2 border-b border-border p-4">
			<div class="min-w-0">
				<h2 class="truncate text-base font-semibold text-text">{panelNode.name}</h2>
				{#if parentName(panelNode.id)}
					<p class="text-xs text-text-muted">{t('tree.panel.parent')} : {parentName(panelNode.id)}</p>
				{/if}
			</div>
			<button type="button" class="btn btn-ghost btn-icon" onclick={closePanel} aria-label={t('common.close')}>
				<X class="size-4" aria-hidden="true" />
			</button>
		</header>
		<div class="flex-1 space-y-4 overflow-y-auto p-4">
			{#if panelNode.description}
				<p class="text-sm text-text-muted">{panelNode.description}</p>
			{/if}
			{#if panelNode.archived}
				<span class="chip chip-warning">{t('tree.panel.archived')}</span>
			{/if}
			{#if panelWorst}
				<div class="flex items-center gap-2 text-sm">
					<span class="text-text-muted">{t('tree.panel.worst')}</span>
					<span class="chip chip-{panelWorst.tone}">{t(panelWorst.labelKey)}</span>
				</div>
			{/if}
			{#if panelNode.children.length > 0}
				<div>
					<p class="mb-1 text-xs font-medium text-text-muted">{t('tree.panel.children')}</p>
					<ul class="flex flex-wrap gap-1">
						{#each panelNode.children as child (child.id)}
							<li class="badge">{child.name}</li>
						{/each}
					</ul>
				</div>
			{:else}
				<p class="text-xs text-text-muted">{t('tree.noChildren')}</p>
			{/if}
			<section aria-labelledby="tree-panel-sources-title">
				<h3 id="tree-panel-sources-title" class="mb-2 text-sm font-semibold text-text">
					{t('tree.panel.sources')}
				</h3>
				{#if panelLoading}
					<p class="text-sm text-text-muted">{t('tree.panel.loading')}</p>
				{:else if panelSources !== null && panelSources.length === 0}
					<EmptyState title={t('tree.panel.empty')} />
				{:else if panelSources !== null}
					<ul class="space-y-2">
						{#each panelSources as source (source.id)}
							<li><SourceCard source={source} view="list" /></li>
						{/each}
					</ul>
				{/if}
			</section>
		</div>
	</div>
{/if}
