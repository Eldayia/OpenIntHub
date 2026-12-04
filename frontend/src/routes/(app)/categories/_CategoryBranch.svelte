<script lang="ts">
	import { ArchiveArrowDown, ArchiveArrowUp, ChevronRight, Pencil, Plus, Save, X } from '@lucide/svelte';
	import type { CategoryNode } from '#lib/api/types';
	import { t } from '#lib/i18n/index.svelte';
	// Recursive: renders the node, then its children with the same component.
	import Branch from './_CategoryBranch.svelte';

	interface BranchActions {
		toggle(id: string): void;
		startRename(node: CategoryNode): void;
		setDraft(value: string): void;
		saveRename(): void;
		cancelRename(): void;
		openCreate(parent: CategoryNode): void;
		confirmArchive(node: CategoryNode): void;
		confirmUnarchive(node: CategoryNode): void;
	}

	let {
		node,
		expanded,
		isAdmin,
		busy,
		editingId,
		draft,
		actions
	}: {
		node: CategoryNode;
		expanded: ReadonlySet<string>;
		isAdmin: boolean;
		busy: boolean;
		/** Id of the node being renamed, `null` when none is. */
		editingId: string | null;
		/** Rename draft owned by the parent page. */
		draft: string;
		actions: BranchActions;
	} = $props();

	const isExpanded = $derived(expanded.has(node.id));
</script>

<li>
	<div class="group flex flex-wrap items-center gap-1.5 rounded-lg py-1 pr-2 hover:bg-surface-2/60">
		{#if node.children.length > 0}
			<button
				type="button"
				class="btn btn-ghost btn-icon size-7"
				onclick={() => actions.toggle(node.id)}
				aria-expanded={isExpanded}
				aria-label={t('categories.toggle')}
			>
				<ChevronRight class="size-3.5 transition-transform {isExpanded ? 'rotate-90' : ''}" aria-hidden="true" />
			</button>
		{:else}
			<span class="w-7 shrink-0" aria-hidden="true"></span>
		{/if}

		{#if editingId === node.id}
			<input
				class="input h-8 max-w-56 py-1 text-sm"
				value={draft}
				oninput={(event) => actions.setDraft(event.currentTarget.value)}
				onkeydown={(event) => {
					if (event.key === 'Enter') actions.saveRename();
					if (event.key === 'Escape') actions.cancelRename();
				}}
				onblur={() => actions.saveRename()}
				aria-label={t('categories.rename')}
			/>
			<button
				type="button"
				class="btn btn-ghost btn-icon size-7"
				onclick={() => actions.saveRename()}
				disabled={busy}
				aria-label={t('common.save')}
				title={t('common.save')}
			>
				<Save class="size-3.5" aria-hidden="true" />
			</button>
			<button
				type="button"
				class="btn btn-ghost btn-icon size-7"
				onclick={() => actions.cancelRename()}
				disabled={busy}
				aria-label={t('common.cancel')}
				title={t('common.cancel')}
			>
				<X class="size-3.5" aria-hidden="true" />
			</button>
		{:else if isAdmin}
			<button
				type="button"
				class="max-w-56 truncate text-left text-sm font-medium text-text hover:text-accent"
				onclick={() => actions.startRename(node)}
				title={t('categories.rename')}
			>
				{node.name}
			</button>
		{:else}
			<span class="max-w-56 truncate text-left text-sm font-medium text-text">{node.name}</span>
		{/if}

		<span class="badge font-mono text-[11px]" title={node.slug}>{node.slug}</span>
		{#if node.source_count > 0}
			<span class="chip chip-muted">
				{node.source_count === 1 ? t('categories.sourcesOne') : t('categories.sources', { n: node.source_count })}
			</span>
		{/if}
		{#if node.children.length > 0}
			<span class="text-xs text-text-muted">{t('categories.childCount', { n: node.children.length })}</span>
		{/if}
		{#if node.is_archived}
			<span class="chip chip-warning">{t('common.archived')}</span>
		{/if}

		{#if isAdmin}
			<span class="ml-auto flex items-center gap-0.5">
				{#if editingId !== node.id}
					<button
						type="button"
						class="btn btn-ghost btn-icon size-7"
						onclick={() => actions.startRename(node)}
						disabled={busy}
						aria-label={t('categories.rename')}
						title={t('categories.rename')}
					>
						<Pencil class="size-3.5" aria-hidden="true" />
					</button>
				{/if}
				<button
					type="button"
					class="btn btn-ghost btn-icon size-7"
					onclick={() => actions.openCreate(node)}
					disabled={busy}
					aria-label={t('categories.newChild')}
					title={t('categories.newChild')}
				>
					<Plus class="size-3.5" aria-hidden="true" />
				</button>
				{#if node.is_archived}
					<button
						type="button"
						class="btn btn-ghost btn-icon size-7"
						onclick={() => actions.confirmUnarchive(node)}
						disabled={busy}
						aria-label={t('categories.unarchive')}
						title={t('categories.unarchive')}
					>
						<ArchiveArrowUp class="size-3.5" aria-hidden="true" />
					</button>
				{:else}
					<button
						type="button"
						class="btn btn-ghost btn-icon size-7 text-danger"
						onclick={() => actions.confirmArchive(node)}
						disabled={busy}
						aria-label={t('categories.archive')}
						title={t('categories.archive')}
					>
						<ArchiveArrowDown class="size-3.5" aria-hidden="true" />
					</button>
				{/if}
			</span>
		{/if}
	</div>

	{#if isExpanded && node.children.length > 0}
		<ul class="ml-3.5 space-y-0.5 border-l border-border pl-1.5">
			{#each node.children as child (child.id)}
				<Branch node={child} {expanded} {isAdmin} {busy} {editingId} {draft} {actions} />
			{/each}
		</ul>
	{/if}
</li>
