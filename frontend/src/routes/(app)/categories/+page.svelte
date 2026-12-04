<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { ChevronsDown, ChevronsUp, Plus } from '@lucide/svelte';
	import type { PageData } from './$types';
	import { api } from '#lib/api/endpoints';
	import { ApiError } from '#lib/api/client';
	import type { CategoryNode } from '#lib/api/types';
	import { auth } from '#lib/stores/auth.svelte';
	import { t } from '#lib/i18n/index.svelte';
	import { toast } from '#lib/stores/toast.svelte';
	import { useAction } from '#lib/utils/action.svelte';
	import { isValidSlug, slugify } from '#lib/utils/slugify';
	import { isNotFound } from '#lib/utils/load';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import Modal from '#lib/components/Modal.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import Branch from './_CategoryBranch.svelte';

	let { data }: { data: PageData } = $props();

	const action = useAction();
	const roots = $derived(data.tree.data ?? []);
	const isAdmin = $derived(auth.isAdmin);

	/* -------------------------------------------------- expand / collapse */
	let expanded = $state(new Set<string>());

	const idsWithChildren = $derived.by(() => {
		const ids: string[] = [];
		const walk = (nodes: CategoryNode[]) => {
			for (const node of nodes) {
				if (node.children.length > 0) ids.push(node.id);
				walk(node.children);
			}
		};
		walk(roots);
		return ids;
	});

	function toggle(id: string) {
		const next = new Set(expanded);
		if (next.has(id)) next.delete(id);
		else next.add(id);
		expanded = next;
	}

	function expandAll() {
		expanded = new Set(idsWithChildren);
	}

	function collapseAll() {
		expanded = new Set();
	}

	/* ----------------------------------------------------- inline rename */
	let renameEditing = $state<string | null>(null);
	let renameDraft = $state('');

	function saveRename() {
		const id = renameEditing;
		const name = renameDraft.trim();
		renameEditing = null;
		if (!id || !name) return;
		void action.run(`rename:${id}`, async () => {
			await api.categories.update(id, { name });
			toast.success(t('categories.updated'));
			await refreshAll();
		});
	}

	/* -------------------------------------------------------------- create */
	let createOpen = $state(false);
	let createParent = $state<CategoryNode | null>(null);
	let slugEdited = $state(false);
	let createErrors = $state<Record<string, string>>({});
	let createForm = $state({ name: '', slug: '', description: '' });

	function openCreate(parent: CategoryNode | null) {
		createParent = parent;
		createForm = { name: '', slug: '', description: '' };
		slugEdited = false;
		createErrors = {};
		createOpen = true;
	}

	function onNameInput() {
		if (!slugEdited) createForm.slug = slugify(createForm.name);
	}

	function create(event: SubmitEvent) {
		event.preventDefault();
		createErrors = {};
		if (!createForm.name.trim()) {
			createErrors = { name: t('common.nameRequired') };
			return;
		}
		if (!isValidSlug(createForm.slug)) {
			createErrors = { slug: t('common.slugInvalid') };
			return;
		}
		void action.run('create', async () => {
			try {
				await api.categories.create({
					name: createForm.name.trim(),
					slug: createForm.slug,
					description: createForm.description.trim() || null,
					parent_id: createParent?.id ?? null
				});
			} catch (error) {
				if (error instanceof ApiError && error.status === 422) {
					createErrors = error.fieldErrors;
					return;
				}
				throw error;
			}
			// Reveal the new child under its parent.
			if (createParent) {
				const next = new Set(expanded);
				next.add(createParent.id);
				expanded = next;
			}
			createOpen = false;
			toast.success(t('categories.created'));
			await refreshAll();
		});
	}

	/* --------------------------------------------- archive / unarchive */
	let confirmTarget = $state<{ kind: 'archive' | 'unarchive'; node: CategoryNode } | null>(null);

	function applyArchive() {
		const target = confirmTarget;
		if (!target) return;
		void action.run(`archive:${target.node.id}`, async () => {
			if (target.kind === 'archive') await api.categories.archive(target.node.id);
			else await api.categories.unarchive(target.node.id);
			confirmTarget = null;
			toast.success(t(target.kind === 'archive' ? 'categories.archived' : 'categories.unarchived'));
			await refreshAll();
		});
	}

	const actions = {
		toggle,
		startRename(node: CategoryNode) {
			if (renameEditing !== node.id) {
				renameEditing = node.id;
				renameDraft = node.name;
			}
		},
		setDraft(value: string) {
			renameDraft = value;
		},
		saveRename,
		cancelRename() {
			renameEditing = null;
		},
		openCreate,
		confirmArchive(node: CategoryNode) {
			confirmTarget = { kind: 'archive', node };
		},
		confirmUnarchive(node: CategoryNode) {
			confirmTarget = { kind: 'unarchive', node };
		}
	};
</script>

<svelte:head>
	<title>{t('categories.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('categories.title')} subtitle={t('categories.subtitle')}>
	{#snippet children()}
		<div class="flex flex-wrap items-center gap-2">
			<button type="button" class="btn btn-ghost btn-sm" onclick={expandAll}>
				<ChevronsDown class="size-3.5" aria-hidden="true" />
				{t('categories.expandAll')}
			</button>
			<button type="button" class="btn btn-ghost btn-sm" onclick={collapseAll}>
				<ChevronsUp class="size-3.5" aria-hidden="true" />
				{t('categories.collapseAll')}
			</button>
			{#if !isAdmin}
				<span class="chip chip-muted">{t('common.readOnly')}</span>
			{/if}
		</div>
	{/snippet}
	{#snippet actions()}
		{#if isAdmin}
			<button type="button" class="btn btn-primary" onclick={() => openCreate(null)}>
				<Plus class="size-4" aria-hidden="true" />
				{t('categories.new')}
			</button>
		{/if}
	{/snippet}
</PageHeader>

{#if data.tree.error}
	{#if isNotFound(data.tree.error)}
		<FeatureUnavailable />
	{:else}
		<ApiDown />
	{/if}
{:else if roots.length === 0}
	<EmptyState title={t('categories.empty')}>
		{#if isAdmin}
			<button type="button" class="btn btn-primary" onclick={() => openCreate(null)}>{t('categories.new')}</button>
		{/if}
	</EmptyState>
{:else}
	<div class="card p-4">
		<ul class="space-y-0.5">
			{#each roots as node (node.id)}
				<Branch
					node={node}
					{expanded}
					isAdmin={isAdmin}
					busy={action.isBusy}
					editingId={renameEditing}
					draft={renameDraft}
					{actions}
				/>
			{/each}
		</ul>
	</div>
{/if}

<Modal
	open={createOpen}
	title={createParent ? t('categories.newChild') : t('categories.new')}
	onClose={() => (createOpen = false)}
>
	{#if createParent}
		<p class="mb-3 text-sm text-text-muted">
			{t('common.parent')} : <span class="font-medium text-text">{createParent.name}</span>
		</p>
	{/if}
	<form id="category-form" class="space-y-4" onsubmit={create} novalidate>
		<div>
			<label class="label" for="cat-name">{t('categories.name')} *</label>
			<input id="cat-name" class="input" bind:value={createForm.name} oninput={onNameInput} required />
			{#if createErrors.name}<p class="text-xs text-danger">{createErrors.name}</p>{/if}
		</div>
		<div>
			<label class="label" for="cat-slug">{t('categories.slug')}</label>
			<input
				id="cat-slug"
				class="input font-mono text-sm"
				bind:value={createForm.slug}
				oninput={() => (slugEdited = true)}
				maxlength="120"
			/>
			{#if createErrors.slug}<p class="text-xs text-danger">{createErrors.slug}</p>{/if}
		</div>
		<div>
			<label class="label" for="cat-desc">{t('categories.description')}</label>
			<textarea id="cat-desc" class="textarea" bind:value={createForm.description}></textarea>
			{#if createErrors.description}<p class="text-xs text-danger">{createErrors.description}</p>{/if}
		</div>
	</form>
	{#snippet footer()}
		<button type="button" class="btn btn-ghost" onclick={() => (createOpen = false)}>
			{t('common.cancel')}
		</button>
		<button type="submit" form="category-form" class="btn btn-primary" disabled={action.isBusy}>
			{t('categories.create')}
		</button>
	{/snippet}
</Modal>

<ConfirmDialog
	open={confirmTarget?.kind === 'archive'}
	title={t('categories.archive')}
	message={t('categories.confirmArchive')}
	confirmLabel={t('categories.archive')}
	danger
	onconfirm={applyArchive}
	oncancel={() => (confirmTarget = null)}
/>
<ConfirmDialog
	open={confirmTarget?.kind === 'unarchive'}
	title={t('categories.unarchive')}
	message="Réafficher cette catégorie et ses sources dans le catalogue ?"
	confirmLabel={t('categories.unarchive')}
	onconfirm={applyArchive}
	oncancel={() => (confirmTarget = null)}
/>
