<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { ArrowLeft, ChevronDown, ChevronUp, ExternalLink, Plus, Trash } from '@lucide/svelte';
	import type { PageData } from './$types';
	import { api } from '#lib/api/endpoints';
	import { ApiError } from '#lib/api/client';
	import type { CollectionItemRead, SourceListItem, SourceRead } from '#lib/api/types';
	import { t, intlLocale } from '#lib/i18n/index.svelte';
	import { toast } from '#lib/stores/toast.svelte';
	import { useAction } from '#lib/utils/action.svelte';
	import { formatDate, hostname } from '#lib/utils/format';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import Modal from '#lib/components/Modal.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';

	let { data }: { data: PageData } = $props();

	const action = useAction();
	const locale = $derived(intlLocale());
	const collection = $derived(data.collection.data);
	const items = $derived.by(() => {
		const list = collection?.items ?? [];
		return [...list].sort((a, b) => a.position - b.position);
	});
	const addedIds = $derived(new Set(items.map((item) => item.source_id)));
	const sourceOf = (id: string): SourceRead | undefined => data.sources.get(id);

	/* ------------------------------------------------------- inline notes */
	let noteEditing = $state<string | null>(null);
	let noteDraft = $state('');

	function editNote(item: CollectionItemRead) {
		noteEditing = item.source_id;
		noteDraft = item.note ?? '';
	}

	function saveNote(item: CollectionItemRead) {
		if (noteEditing !== item.source_id) return;
		const note = noteDraft.trim();
		noteEditing = null;
		if (!collection || note === (item.note ?? '')) return;
		void action.run('note', async () => {
			await api.collections.updateItem(collection.id, item.source_id, { note });
			toast.success(t('collections.noteSaved'));
			await refreshAll();
		});
	}

	/* ------------------------------------------------------------- moving */
	function move(index: number, direction: -1 | 1) {
		if (!collection) return;
		const current = items[index];
		const target = items[index + direction];
		if (!current || !target) return;
		void action.run('move', async () => {
			// Swap the positions of the two neighbours (works with sparse positions).
			await Promise.all([
				api.collections.updateItem(collection.id, current.source_id, { position: target.position }),
				api.collections.updateItem(collection.id, target.source_id, { position: current.position })
			]);
			await refreshAll();
		});
	}

	/* ------------------------------------------------------------ removing */
	let confirmRemove = $state<CollectionItemRead | null>(null);

	function remove() {
		const item = confirmRemove;
		if (!item || !collection) return;
		void action.run('remove', async () => {
			await api.collections.removeItem(collection.id, item.source_id);
			confirmRemove = null;
			toast.success(t('collections.removed'));
			await refreshAll();
		});
	}

	/* --------------------------------------------------------- add picker */
	let addOpen = $state(false);
	let addQuery = $state('');
	let addResults = $state<SourceListItem[]>([]);
	let addLoading = $state(false);
	let addError = $state(false);
	let addWarning = $state(false);
	let addTimer: ReturnType<typeof setTimeout> | undefined;

	function openAdd() {
		addQuery = '';
		addResults = [];
		addError = false;
		addWarning = false;
		addOpen = true;
	}

	function onAddInput() {
		clearTimeout(addTimer);
		addTimer = setTimeout(() => void searchSources(), 300);
	}

	async function searchSources() {
		const q = addQuery.trim();
		if (!q) {
			addResults = [];
			addError = false;
			return;
		}
		addLoading = true;
		addError = false;
		try {
			const result = await api.sources.list({ q, per_page: 20 });
			addResults = result.items;
		} catch {
			addResults = [];
			addError = true;
		} finally {
			addLoading = false;
		}
	}

	function addItem(source: SourceListItem) {
		if (!collection || addedIds.has(source.id)) return;
		void action.run(`add:${source.id}`, async () => {
			try {
				await api.collections.addItem(collection.id, source.id);
			} catch (error) {
				// The API flags an already-collected source as a duplicate.
				if (error instanceof ApiError && error.status === 409) {
					addWarning = true;
					return;
				}
				throw error;
			}
			addWarning = false;
			toast.success(t('collections.added'));
			await refreshAll();
		});
	}

	const removeLabel = $derived.by(() => {
		const item = confirmRemove;
		if (!item) return '';
		const source = sourceOf(item.source_id);
		return source ? `Retirer « ${source.name} » de cette collection ?` : t('collections.removeItem');
	});
</script>

<svelte:head>
	<title>{collection?.name ?? t('collections.title')} - {t('app.name')}</title>
</svelte:head>

{#if !collection}
	{#if data.collection.error && data.collection.error.status === 404}
		<EmptyState title={t('collections.notFound')}>
			<a href="/collections" class="btn btn-primary">{t('collections.back')}</a>
		</EmptyState>
	{:else if data.collection.error}
		<ApiDown />
	{:else}
		<Skeleton class="h-40" />
	{/if}
{:else}
	<nav aria-label="breadcrumb" class="mb-4">
		<a href="/collections" class="link inline-flex items-center gap-1 text-xs text-text-muted">
			<ArrowLeft class="size-3" aria-hidden="true" />
			{t('collections.back')}
		</a>
	</nav>

	<PageHeader title={collection.name} subtitle={collection.description}>
		{#snippet children()}
			<div class="flex flex-wrap items-center gap-1.5">
				<span class="chip {collection.is_private ? 'chip-muted' : 'chip-accent'}">
					{t(collection.is_private ? 'collections.private' : 'collections.public')}
				</span>
				<span class="chip chip-muted">
					{items.length === 1 ? t('collections.itemsOne') : t('collections.items', { n: items.length })}
				</span>
				<span class="badge font-mono">{collection.slug}</span>
			</div>
		{/snippet}
		{#snippet actions()}
			<button type="button" class="btn btn-primary" onclick={openAdd}>
				<Plus class="size-4" aria-hidden="true" />
				{t('collections.addSource')}
			</button>
		{/snippet}
	</PageHeader>

	{#if items.length === 0}
		<EmptyState title={t('collections.emptyItems')} hint={t('collections.addHint')}>
			<button type="button" class="btn btn-primary" onclick={openAdd}>{t('collections.addSource')}</button>
		</EmptyState>
	{:else}
		<div class="card overflow-x-auto">
			<table class="w-full min-w-160">
				<thead>
					<tr>
						<th class="th w-10">{t('common.position')}</th>
						<th class="th">{t('collections.source')}</th>
						<th class="th">{t('collections.note')}</th>
						<th class="th">{t('collections.addedAt')}</th>
						<th class="th w-28">{t('common.actions')}</th>
					</tr>
				</thead>
				<tbody>
					{#each items as item, index (item.source_id)}
						{@const source = sourceOf(item.source_id)}
						<tr class="border-t border-border hover:bg-surface-2/60">
							<td class="td text-text-muted">{index + 1}</td>
							<td class="td">
								{#if source}
									<a href="/sources/{encodeURIComponent(source.id)}" class="font-medium text-text hover:underline">
										{source.name}
									</a>
									<p class="mt-0.5 flex items-center gap-1 text-xs text-text-muted">
										<span class="truncate">{hostname(source.homepage_url)}</span>
										<a
											href={source.homepage_url}
											target="_blank"
											rel="noopener noreferrer"
											class="link inline-flex shrink-0 items-center gap-0.5"
											aria-label={t('explorer.visit')}
										>
											<ExternalLink class="size-3" aria-hidden="true" />
										</a>
									</p>
								{:else}
									<span class="font-medium text-text">{t('collections.noSource')}</span>
									<p class="mt-0.5 truncate font-mono text-[11px] text-text-muted">{item.source_id}</p>
								{/if}
							</td>
							<td class="td max-w-72">
								{#if noteEditing === item.source_id}
									<input
										class="input py-1 text-sm"
										bind:value={noteDraft}
										onkeydown={(event) => {
											if (event.key === 'Enter') saveNote(item);
											if (event.key === 'Escape') noteEditing = null;
										}}
										onblur={() => saveNote(item)}
										aria-label={t('collections.note')}
									/>
								{:else}
									<button
										type="button"
										class="text-left text-sm {item.note ? 'text-text' : 'text-text-muted italic'} hover:text-accent"
										onclick={() => editNote(item)}
										title={t('common.edit')}
									>
										{item.note || t('collections.notePlaceholder')}
									</button>
								{/if}
							</td>
							<td class="td whitespace-nowrap text-xs text-text-muted">
								{formatDate(item.added_at, locale)}
							</td>
							<td class="td">
								<div class="flex items-center justify-end gap-0.5">
									<button
										type="button"
										class="btn btn-ghost btn-icon"
										onclick={() => move(index, -1)}
										disabled={action.isBusy || index === 0}
										aria-label={t('collections.moveUp')}
										title={t('collections.moveUp')}
									>
										<ChevronUp class="size-4" aria-hidden="true" />
									</button>
									<button
										type="button"
										class="btn btn-ghost btn-icon"
										onclick={() => move(index, 1)}
										disabled={action.isBusy || index === items.length - 1}
										aria-label={t('collections.moveDown')}
										title={t('collections.moveDown')}
									>
										<ChevronDown class="size-4" aria-hidden="true" />
									</button>
									<button
										type="button"
										class="btn btn-ghost btn-icon text-danger"
										onclick={() => (confirmRemove = item)}
										disabled={action.isBusy}
										aria-label={t('collections.removeItem')}
										title={t('collections.removeItem')}
									>
										<Trash class="size-4" aria-hidden="true" />
									</button>
								</div>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
{/if}

<ConfirmDialog
	open={confirmRemove !== null}
	title={t('collections.removeItem')}
	message={removeLabel}
	confirmLabel={t('common.remove')}
	danger
	onconfirm={remove}
	oncancel={() => (confirmRemove = null)}
/>

<Modal open={addOpen} title={t('collections.addSource')} onClose={() => (addOpen = false)} size="lg">
	<p class="mb-3 text-sm text-text-muted">{t('collections.addHint')}</p>
	<div class="relative mb-3">
		<input
			type="search"
			class="input"
			placeholder={t('collections.searchSource')}
			bind:value={addQuery}
			oninput={onAddInput}
			aria-label={t('common.search')}
		/>
	</div>

	{#if addWarning}
		<p class="alert alert-warning mb-3" role="alert">{t('collections.alreadyIn')}</p>
	{/if}

	{#if addLoading}
		<div class="space-y-2">
			{#each Array(3) as _}
				<Skeleton class="h-12" />
			{/each}
		</div>
	{:else if addError}
		<ApiDown compact />
	{:else if addQuery.trim() && addResults.length === 0}
		<p class="py-4 text-center text-sm text-text-muted">{t('collections.noMatch')}</p>
	{:else if addResults.length > 0}
		<ul class="max-h-80 space-y-1 overflow-y-auto">
			{#each addResults as source (source.id)}
				{@const alreadyAdded = addedIds.has(source.id)}
				<li>
					<button
						type="button"
						class="flex w-full items-center gap-3 rounded-lg border border-border p-2.5 text-left transition-colors
							{alreadyAdded ? 'cursor-default opacity-60' : 'hover:border-accent hover:bg-accent-soft/40'}"
						onclick={() => addItem(source)}
						disabled={alreadyAdded || action.isBusy}
					>
						<span class="min-w-0 flex-1">
							<span class="block truncate text-sm font-medium text-text">{source.name}</span>
							<span class="block truncate text-xs text-text-muted">{hostname(source.homepage_url)}</span>
						</span>
						{#if alreadyAdded}
							<span class="chip chip-muted shrink-0">{t('collections.alreadyIn')}</span>
						{/if}
					</button>
				</li>
			{/each}
		</ul>
	{/if}
</Modal>
