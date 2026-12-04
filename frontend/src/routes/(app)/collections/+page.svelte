<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { Plus } from '@lucide/svelte';
	import type { PageData } from './$types';
	import { api } from '#lib/api/endpoints';
	import { ApiError } from '#lib/api/client';
	import { t, intlLocale } from '#lib/i18n/index.svelte';
	import { toast } from '#lib/stores/toast.svelte';
	import { useAction } from '#lib/utils/action.svelte';
	import { formatDate } from '#lib/utils/format';
	import { isValidSlug, slugify } from '#lib/utils/slugify';
	import { isNotFound } from '#lib/utils/load';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import Modal from '#lib/components/Modal.svelte';

	let { data }: { data: PageData } = $props();

	const action = useAction();
	const locale = $derived(intlLocale());
	const collections = $derived(data.result.data ?? null);

	/* -------------------------------------------------------- create modal */
	let createOpen = $state(false);
	let slugEdited = $state(false);
	let duplicate = $state(false);
	let createErrors = $state<Record<string, string>>({});
	let form = $state({ name: '', slug: '', description: '', is_private: false });

	function openCreate() {
		form = { name: '', slug: '', description: '', is_private: false };
		slugEdited = false;
		duplicate = false;
		createErrors = {};
		createOpen = true;
	}

	function onNameInput() {
		if (!slugEdited) form.slug = slugify(form.name);
	}

	function create(event: SubmitEvent) {
		event.preventDefault();
		createErrors = {};
		duplicate = false;
		if (!form.name.trim()) {
			createErrors = { name: t('common.nameRequired') };
			return;
		}
		if (!isValidSlug(form.slug)) {
			createErrors = { slug: t('common.slugInvalid') };
			return;
		}
		void action.run('create', async () => {
			try {
				await api.collections.create({
					name: form.name.trim(),
					slug: form.slug,
					description: form.description,
					is_private: form.is_private,
					position: 0
				});
			} catch (error) {
				if (error instanceof ApiError) {
					// The API flags an existing slug as a duplicate (409).
					if (error.status === 409) {
						duplicate = true;
						return;
					}
					if (error.status === 422) {
						createErrors = error.fieldErrors;
						return;
					}
				}
				throw error;
			}
			createOpen = false;
			toast.success(t('collections.created'));
			await refreshAll();
		});
	}
</script>

<svelte:head>
	<title>{t('collections.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('collections.title')} subtitle={t('collections.subtitle')}>
	{#snippet actions()}
		<button type="button" class="btn btn-primary" onclick={openCreate}>
			<Plus class="size-4" aria-hidden="true" />
			{t('collections.new')}
		</button>
	{/snippet}
</PageHeader>

{#if data.result.error}
	{#if isNotFound(data.result.error)}
		<FeatureUnavailable message={t('collections.unavailable')} />
	{:else}
		<ApiDown />
	{/if}
{:else if !collections}
	<p class="mb-4 text-sm text-text-muted">{t('collections.loading')}</p>
	<div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
		{#each Array(6) as _}
			<Skeleton class="h-36" />
		{/each}
	</div>
{:else if collections.length === 0}
	<EmptyState title={t('collections.empty')} hint={t('collections.emptyHint')}>
		<button type="button" class="btn btn-primary" onclick={openCreate}>{t('collections.new')}</button>
	</EmptyState>
{:else}
	<div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
		{#each collections as collection (collection.id)}
			<a
				href="/collections/{encodeURIComponent(collection.id)}"
				class="card card-hover flex h-full flex-col gap-2 p-4"
			>
				<div class="flex flex-wrap items-center gap-2">
					<h3 class="min-w-0 flex-1 truncate font-semibold text-text">{collection.name}</h3>
					<span class="chip {collection.is_private ? 'chip-muted' : 'chip-accent'}">
						{t(collection.is_private ? 'common.private' : 'common.public')}
					</span>
				</div>
				{#if collection.description}
					<p class="line-clamp-2 min-h-10 text-sm text-text-muted">{collection.description}</p>
				{:else}
					<p class="min-h-10 text-sm text-text-muted italic">{t('common.noneYet')}</p>
				{/if}
				<p class="mt-auto flex items-center justify-between gap-2 text-xs text-text-muted">
					<span>
						{collection.items.length === 1
							? t('collections.itemsOne')
							: t('collections.items', { n: collection.items.length })}
					</span>
					<span>{t('common.created')} {formatDate(collection.created_at, locale)}</span>
				</p>
			</a>
		{/each}
	</div>
{/if}

<Modal open={createOpen} title={t('collections.new')} onClose={() => (createOpen = false)}>
	<form id="collection-form" class="space-y-4" onsubmit={create} novalidate>
		{#if duplicate}
			<p class="alert alert-warning" role="alert">{t('collections.duplicateWarning')}</p>
		{/if}
		<div>
			<label class="label" for="c-name">{t('common.name')} *</label>
			<input id="c-name" class="input" bind:value={form.name} oninput={onNameInput} required />
			{#if createErrors.name}<p class="text-xs text-danger">{createErrors.name}</p>{/if}
		</div>
		<div>
			<label class="label" for="c-slug">{t('common.slug')}</label>
			<input
				id="c-slug"
				class="input font-mono text-sm"
				bind:value={form.slug}
				oninput={() => (slugEdited = true)}
				maxlength="120"
			/>
			<p class="text-xs text-text-muted">{t('collections.slugHint')}</p>
			{#if createErrors.slug}<p class="text-xs text-danger">{createErrors.slug}</p>{/if}
		</div>
		<div>
			<label class="label" for="c-desc">{t('common.description')}</label>
			<textarea id="c-desc" class="textarea" bind:value={form.description}></textarea>
			{#if createErrors.description}<p class="text-xs text-danger">{createErrors.description}</p>{/if}
		</div>
		<label class="flex items-center gap-2 text-sm text-text">
			<input type="checkbox" class="checkbox" bind:checked={form.is_private} />
			{t('collections.private')}
			<span class="text-xs text-text-muted">({t('collections.publicHint')})</span>
		</label>
	</form>
	{#snippet footer()}
		<button type="button" class="btn btn-ghost" onclick={() => (createOpen = false)}>
			{t('common.cancel')}
		</button>
		<button type="submit" form="collection-form" class="btn btn-primary" disabled={action.isBusy}>
			{t('collections.create')}
		</button>
	{/snippet}
</Modal>
