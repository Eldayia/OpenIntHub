<script lang="ts">
	/**
	 * Source form. Without a `source` it creates one (`POST /sources`); with
	 * one it edits that source through `PATCH`: every field is seeded from
	 * the source (same mapping as the old inline edit form of
	 * `routes/(app)/sources/[id]`, which this component replaces) and a
	 * "Statuts" section appears. The payload carries `category_ids` /
	 * `tag_ids` instead of links, so editing also re-classifies the source.
	 * In create mode it stays strictly within `SourceCreate` (extra="forbid"):
	 * no status axis, no `is_archived`.
	 */
	import { Plus, Save, TriangleExclamationPoint } from '@lucide/svelte';
	import { untrack } from 'svelte';
	import { api } from '#lib/api/endpoints';
	import { ApiError } from '#lib/api/client';
	import type {
		AvailabilityStatus,
		CategoryRead,
		MaintenanceStatus,
		PricingStatus,
		SourceListItem,
		SourceRead,
		SourceWrite,
		Tag,
		VerificationStatus
	} from '#lib/api/types';
	import { toast } from '#lib/stores/toast.svelte';
	import { errorToast } from '#lib/utils/errors';
	import { t } from '#lib/i18n/index.svelte';
	import { slugify } from '#lib/utils/slugify';
	import {
		AVAILABILITY_STATUSES,
		DIFFICULTY_LEVELS,
		MAINTENANCE_STATUSES,
		PRICING_MODELS,
		PRICING_STATUSES,
		SOURCE_TYPES,
		VERIFICATION_STATUSES
	} from '#lib/utils/status';

	let {
		source = undefined,
		categories,
		tags,
		onCreated,
		onCancel,
		onSubmit
	}: {
		/** Present: the form patches that source instead of creating one. */
		source?: SourceRead;
		/** Flat list, archived included: parents resolve through it; offered
		 *  are the non-archived categories plus archived ones already
		 *  assigned to the source. */
		categories: CategoryRead[];
		tags: Tag[];
		/** Create mode: called with the created source. */
		onCreated?: (source: SourceRead) => void;
		/** Edit mode: called once `PATCH /sources/{id}` succeeded. */
		onSubmit?: (source: SourceRead) => void | Promise<unknown>;
		/** Edit mode: the Cancel button. */
		onCancel?: () => void;
	} = $props();

	const uid = $props.id();

	/* ------------------------------------------------------------- state */

	const TRI_STATE = [
		{ value: '', label: t('source.field.unspecified') },
		{ value: 'true', label: t('source.field.yes') },
		{ value: 'false', label: t('source.field.no') }
	];

	const TRI_FIELDS = [
		{ key: 'account_required', labelKey: 'source.field.accountRequired' },
		{ key: 'open_source', labelKey: 'source.field.openSource' },
		{ key: 'self_hostable', labelKey: 'source.field.selfHostable' },
		{ key: 'api_available', labelKey: 'source.field.apiAvailable' },
		{ key: 'free_api_available', labelKey: 'source.field.freeApi' }
	] as const;

	function emptyForm() {
		return {
			name: '',
			homepage_url: '',
			description: '',
			detailed_description: '',
			publisher: '',
			license: '',
			source_type: 'other',
			difficulty_level: 'unknown',
			geographical_coverage: '',
			pricing_model: 'unknown',
			free_access_details: '',
			free_tier_limits: '',
			account_required: '',
			open_source: '',
			self_hostable: '',
			api_available: '',
			free_api_available: '',
			documentation_url: '',
			repository_url: '',
			pricing_url: '',
			api_documentation_url: '',
			canonical_url: '',
			usage_instructions: '',
			limitations: '',
			privacy_notes: '',
			legal_notes: '',
			// Axes only `SourceUpdate` may carry; never sent in create mode.
			availability_status: 'unknown' as AvailabilityStatus,
			maintenance_status: 'unknown' as MaintenanceStatus,
			verification_status: 'unverified' as VerificationStatus,
			pricing_status: 'unknown' as PricingStatus,
			is_archived: false
		};
	}

	/** Edit mode: same shape seeded from the source (null -> '', booleans ->
	 *  tri-state), the mapping the old inline edit form used. */
	function editForm(source: SourceRead): ReturnType<typeof emptyForm> {
		const tri = (value: boolean | null) => (value === true ? 'true' : value === false ? 'false' : '');
		return {
			name: source.name,
			homepage_url: source.homepage_url,
			description: source.description,
			detailed_description: source.detailed_description,
			publisher: source.publisher ?? '',
			license: source.license ?? '',
			source_type: source.source_type,
			difficulty_level: source.difficulty_level,
			geographical_coverage: source.geographical_coverage ?? '',
			pricing_model: source.pricing_model,
			free_access_details: source.free_access_details ?? '',
			free_tier_limits: source.free_tier_limits ?? '',
			account_required: tri(source.account_required),
			open_source: tri(source.open_source),
			self_hostable: tri(source.self_hostable),
			api_available: tri(source.api_available),
			free_api_available: tri(source.free_api_available),
			documentation_url: source.documentation_url ?? '',
			repository_url: source.repository_url ?? '',
			pricing_url: source.pricing_url ?? '',
			api_documentation_url: source.api_documentation_url ?? '',
			canonical_url: source.canonical_url ?? '',
			usage_instructions: source.usage_instructions ?? '',
			limitations: source.limitations ?? '',
			privacy_notes: source.privacy_notes ?? '',
			legal_notes: source.legal_notes ?? '',
			availability_status: source.availability_status,
			maintenance_status: source.maintenance_status,
			verification_status: source.verification_status,
			pricing_status: source.pricing_status,
			is_archived: source.is_archived
		};
	}

	// The props are read once, on purpose: the page remounts this form every
	// time edit mode toggles, so a snapshot per mount is exactly the seed we
	// want. `untrack` states that intent to the compiler.
	let form = $state(untrack(() => (source ? editForm(source) : emptyForm())));
	let formErrors = $state<Record<string, string>>({});
	let saving = $state(false);
	const fieldError = (key: string) => formErrors[key];

	let categoryIds = $state<string[]>(untrack(() => source?.categories.map((category) => category.id) ?? []));
	let tagIds = $state<string[]>(untrack(() => source?.tags.map((tag) => tag.id) ?? []));
	let categoryQuery = $state('');
	let tagQuery = $state('');

	/** Local copy: grows as tags are created here, without mutating the prop. */
	let allTags = $state<Tag[]>(untrack(() => [...tags]));

	/* -------------------------------------------------------- classement */

	const activeCategories = $derived(categories.filter((category) => !category.is_archived));
	/** Offered list: every non-archived category, plus archived ones already
	 *  selected (kept visible, muted, so they can be unchecked instead of
	 *  riding along invisibly). */
	const selectableCategories = $derived([
		...activeCategories,
		...categories.filter((category) => category.is_archived && categoryIds.includes(category.id))
	]);
	const categoryById = $derived(new Map(categories.map((category) => [category.id, category])));

	/** "Images et vidéos > sous-catégorie" when the parent is known. */
	function categoryLabel(category: CategoryRead): string {
		const parent = category.parent_id ? categoryById.get(category.parent_id) : undefined;
		return parent ? `${parent.name} > ${category.name}` : category.name;
	}

	function matches(text: string, query: string): boolean {
		return text.toLowerCase().includes(query.trim().toLowerCase());
	}

	const filteredCategories = $derived(
		categoryQuery.trim()
			? selectableCategories.filter((category) => matches(categoryLabel(category), categoryQuery))
			: selectableCategories
	);
	const filteredTags = $derived(
		tagQuery.trim() ? allTags.filter((tag) => matches(`${tag.name} ${tag.slug}`, tagQuery)) : allTags
	);

	function toggle(list: string[], id: string): void {
		const index = list.indexOf(id);
		if (index >= 0) list.splice(index, 1);
		else list.push(id);
	}

	/* --------------------------------------------------------- new tag */

	let newTag = $state('');
	let creatingTag = $state(false);

	/** Enter in the "new tag" box: create the tag (slug derived here) and
	 *  select it; a slug that already exists just selects that tag. */
	async function createTag(): Promise<void> {
		const name = newTag.trim();
		if (!name || creatingTag) return;
		const slug = slugify(name);
		const existing = allTags.find((tag) => tag.slug === slug);
		if (existing) {
			if (!tagIds.includes(existing.id)) tagIds.push(existing.id);
			newTag = '';
			return;
		}
		creatingTag = true;
		try {
			const tag = await api.tags.create(slug ? { name, slug } : { name });
			allTags.push(tag);
			if (!tagIds.includes(tag.id)) tagIds.push(tag.id);
			newTag = '';
		} catch (error) {
			if (error instanceof ApiError && error.status === 409) {
				// Taken after the page loaded: refetch, then select that tag.
				try {
					allTags = await api.tags.list();
					const found = allTags.find((tag) => tag.slug === slug);
					if (found) {
						if (!tagIds.includes(found.id)) tagIds.push(found.id);
						newTag = '';
					} else {
						toast.error(t('errors.conflict'));
					}
				} catch (refetchError) {
					const message = errorToast(refetchError);
					toast.error(message.message, { detail: message.detail });
				}
			} else {
				const message = errorToast(error);
				toast.error(message.message, { detail: message.detail });
			}
		} finally {
			creatingTag = false;
		}
	}

	/* --------------------------------------------------- duplicate hint */

	let duplicates = $state<SourceListItem[]>([]);
	let checkingDuplicates = $state(false);

	/** Advisory, never blocking: on URL blur, list sources whose URL or name
	 *  mentions the typed host. Create mode only: an edit already knows its
	 *  source, so it gets no duplicate hint. */
	async function checkDuplicates(): Promise<void> {
		if (source) return;
		duplicates = [];
		const url = form.homepage_url.trim();
		if (!url) return;
		let host = '';
		try {
			const parsed = new URL(url);
			if (parsed.protocol === 'http:' || parsed.protocol === 'https:') host = parsed.hostname;
		} catch {
			return;
		}
		if (!host) return;
		checkingDuplicates = true;
		try {
			const page = await api.sources.list({ q: host, per_page: 5 });
			duplicates = page.items;
		} catch {
			// advisory only: a failed lookup is ignored
		} finally {
			checkingDuplicates = false;
		}
	}

	/* ------------------------------------------------------------ submit */

	const optional = (value: string) => (value.trim() ? value.trim() : null);
	const flag = (value: string) => (value === '' ? null : value === 'true');

	const enumOptions = (values: readonly string[], prefix: string) =>
		values.map((value) => ({ value, label: t(`${prefix}.${value}`) }));

	/** Same mapping as the old edit form's `toBody()` for the fields both
	 *  schemas accept (empty string -> null, tri-state -> boolean | null).
	 *  A status axis joins the payload only when the admin touched it: the
	 *  seed equals the source, so an unchanged select must not be able to
	 *  fail (or bloat) the whole save. */
	function toBody(): SourceWrite {
		const body: SourceWrite = {
			name: form.name.trim(),
			homepage_url: form.homepage_url.trim(),
			description: form.description,
			detailed_description: form.detailed_description,
			documentation_url: optional(form.documentation_url),
			repository_url: optional(form.repository_url),
			pricing_url: optional(form.pricing_url),
			api_documentation_url: optional(form.api_documentation_url),
			canonical_url: optional(form.canonical_url),
			publisher: optional(form.publisher),
			license: optional(form.license),
			source_type: form.source_type as SourceWrite['source_type'],
			pricing_model: form.pricing_model as SourceWrite['pricing_model'],
			difficulty_level: form.difficulty_level as SourceWrite['difficulty_level'],
			geographical_coverage: optional(form.geographical_coverage),
			free_access_details: optional(form.free_access_details),
			free_tier_limits: optional(form.free_tier_limits),
			account_required: flag(form.account_required),
			open_source: flag(form.open_source),
			self_hostable: flag(form.self_hostable),
			api_available: flag(form.api_available),
			free_api_available: flag(form.free_api_available),
			usage_instructions: optional(form.usage_instructions),
			limitations: optional(form.limitations),
			privacy_notes: optional(form.privacy_notes),
			legal_notes: optional(form.legal_notes),
			category_ids: [...categoryIds],
			tag_ids: [...tagIds]
		};
		if (source) {
			// Update-only axes; `SourceCreate` (extra="forbid") rejects them.
			body.is_archived = form.is_archived;
			if (form.availability_status !== source.availability_status) {
				body.availability_status = form.availability_status;
			}
			if (form.maintenance_status !== source.maintenance_status) {
				body.maintenance_status = form.maintenance_status;
			}
			if (form.verification_status !== source.verification_status) {
				body.verification_status = form.verification_status;
			}
			if (form.pricing_status !== source.pricing_status) {
				body.pricing_status = form.pricing_status;
			}
		}
		return body;
	}

	async function submit(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		if (saving) return;
		formErrors = {};
		saving = true;
		try {
			if (source) {
				const updated = await api.sources.update(source.id, toBody());
				await onSubmit?.(updated);
			} else {
				const created = await api.sources.create(toBody());
				toast.success(t('sources.new.created'));
				onCreated?.(created);
			}
		} catch (error) {
			if (error instanceof ApiError && error.status === 422) {
				formErrors = error.fieldErrors;
			} else {
				const message = errorToast(error);
				toast.error(message.message, { detail: message.detail });
			}
		} finally {
			saving = false;
		}
	}
</script>

<form class="space-y-6" onsubmit={submit} aria-busy={saving}>
	<div class="grid grid-cols-1 gap-6 lg:grid-cols-2">
		<div class="space-y-6">
			<section class="card p-5" aria-labelledby="{uid}-required">
				<h2 id="{uid}-required" class="mb-4 text-base font-semibold text-text">{t('sources.new.section.required')}</h2>
				<div class="space-y-4">
					<div>
						<label class="label" for="{uid}-name">{t('source.field.name')} *</label>
						<input id="{uid}-name" class="input min-h-11" bind:value={form.name} required />
						{#if fieldError('name')}<p class="text-xs text-danger">{fieldError('name')}</p>{/if}
					</div>
					<div aria-busy={checkingDuplicates}>
						<label class="label" for="{uid}-url">{t('source.field.url')} *</label>
						<input
							id="{uid}-url"
							type="url"
							class="input min-h-11"
							bind:value={form.homepage_url}
							onblur={() => void checkDuplicates()}
							required
						/>
						{#if fieldError('homepage_url')}<p class="text-xs text-danger">{fieldError('homepage_url')}</p>{/if}
					</div>
					{#if duplicates.length > 0}
						<div class="alert alert-warning" role="status">
							<TriangleExclamationPoint class="size-4 shrink-0" aria-hidden="true" />
							<div class="min-w-0">
								<p class="font-medium">{t('sources.new.duplicateTitle')}</p>
								<p class="mt-0.5">{t('sources.new.duplicateHint')}</p>
								<ul class="mt-1 flex flex-wrap gap-x-3 gap-y-1">
									{#each duplicates as duplicate (duplicate.id)}
										<li><a class="link font-medium" href="/sources/{duplicate.id}">{duplicate.name}</a></li>
									{/each}
								</ul>
							</div>
						</div>
					{/if}
				</div>
			</section>

			<section class="card p-5" aria-labelledby="{uid}-classification">
				<h2 id="{uid}-classification" class="mb-4 text-base font-semibold text-text">{t('sources.new.section.classification')}</h2>
				<div class="space-y-5">
					<div>
						<label class="label" for="{uid}-category-filter">{t('source.field.categories')}</label>
						<input
							id="{uid}-category-filter"
							class="input min-h-11"
							placeholder={t('sources.new.filterCategories')}
							bind:value={categoryQuery}
						/>
						<ul class="scroll-thin mt-2 max-h-72 space-y-0.5 overflow-y-auto pr-1" aria-label={t('source.field.categories')}>
							{#each filteredCategories as category (category.id)}
								<li>
									<label class="flex min-h-11 cursor-pointer items-center gap-2 rounded-lg px-2 text-sm text-text hover:bg-surface-2">
										<input
											type="checkbox"
											class="checkbox"
											checked={categoryIds.includes(category.id)}
											onchange={() => toggle(categoryIds, category.id)}
										/>
										<span class="min-w-0 break-words">{categoryLabel(category)}{#if category.is_archived}<span class="text-text-muted"> {t('sources.new.archivedCategory')}</span>{/if}</span>
									</label>
								</li>
							{:else}
								<li class="px-2 py-3 text-sm text-text-muted">{t('common.noResults')}</li>
							{/each}
						</ul>
					</div>

					<div>
						<label class="label" for="{uid}-tag-filter">{t('source.field.tags')}</label>
						<input
							id="{uid}-tag-filter"
							class="input min-h-11"
							placeholder={t('sources.new.filterTags')}
							bind:value={tagQuery}
						/>
						<ul class="scroll-thin mt-2 max-h-60 space-y-0.5 overflow-y-auto pr-1" aria-label={t('source.field.tags')}>
							{#each filteredTags as tag (tag.id)}
								<li>
									<label class="flex min-h-11 cursor-pointer items-center gap-2 rounded-lg px-2 text-sm text-text hover:bg-surface-2">
										<input
											type="checkbox"
											class="checkbox"
											checked={tagIds.includes(tag.id)}
											onchange={() => toggle(tagIds, tag.id)}
										/>
										<span class="min-w-0 break-words">#{tag.name}</span>
									</label>
								</li>
							{:else}
								<li class="px-2 py-3 text-sm text-text-muted">{t('common.noResults')}</li>
							{/each}
						</ul>
						<div class="mt-3">
							<label class="label" for="{uid}-new-tag">{t('sources.new.newTag')}</label>
							<input
								id="{uid}-new-tag"
								class="input min-h-11"
								placeholder={t('sources.new.newTagPlaceholder')}
								bind:value={newTag}
								disabled={creatingTag}
								onkeydown={(event) => {
									if (event.key === 'Enter') {
										event.preventDefault();
										void createTag();
									}
								}}
							/>
							<p class="mt-1 text-xs text-text-muted">{t('sources.new.newTagHint')}</p>
						</div>
					</div>
				</div>
			</section>
		</div>

		<div class="space-y-6">
			<section class="card p-5" aria-labelledby="{uid}-description">
				<h2 id="{uid}-description" class="mb-4 text-base font-semibold text-text">{t('sources.new.section.description')}</h2>
				<div class="space-y-4">
					<div>
						<label class="label" for="{uid}-description-input">{t('source.field.description')}</label>
						<textarea id="{uid}-description-input" class="textarea" bind:value={form.description}></textarea>
					</div>
					<div>
						<label class="label" for="{uid}-detailed">{t('source.field.detailedDescription')}</label>
						<textarea id="{uid}-detailed" class="textarea min-h-40" bind:value={form.detailed_description}></textarea>
					</div>
					<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
						<div>
							<label class="label" for="{uid}-source-type">{t('source.field.sourceType')}</label>
							<select id="{uid}-source-type" class="select min-h-11" bind:value={form.source_type}>
								{#each enumOptions(SOURCE_TYPES, 'status.sourceType') as option (option.value)}
									<option value={option.value}>{option.label}</option>
								{/each}
							</select>
						</div>
						<div>
							<label class="label" for="{uid}-difficulty">{t('source.field.difficulty')}</label>
							<select id="{uid}-difficulty" class="select min-h-11" bind:value={form.difficulty_level}>
								{#each enumOptions(DIFFICULTY_LEVELS, 'status.difficulty') as option (option.value)}
									<option value={option.value}>{option.label}</option>
								{/each}
							</select>
						</div>
						<div>
							<label class="label" for="{uid}-publisher">{t('source.field.publisher')}</label>
							<input id="{uid}-publisher" class="input min-h-11" bind:value={form.publisher} />
						</div>
						<div>
							<label class="label" for="{uid}-license">{t('source.field.license')}</label>
							<input id="{uid}-license" class="input min-h-11" bind:value={form.license} />
						</div>
						<div class="sm:col-span-2">
							<label class="label" for="{uid}-coverage">{t('source.field.coverage')}</label>
							<input id="{uid}-coverage" class="input min-h-11" bind:value={form.geographical_coverage} />
						</div>
					</div>
				</div>
			</section>

			<section class="card p-5" aria-labelledby="{uid}-access">
				<h2 id="{uid}-access" class="mb-4 text-base font-semibold text-text">{t('source.section.access')}</h2>
				<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
					<div>
						<label class="label" for="{uid}-pricing-model">{t('source.field.pricingModel')}</label>
						<select id="{uid}-pricing-model" class="select min-h-11" bind:value={form.pricing_model}>
							{#each enumOptions(PRICING_MODELS, 'status.pricingModel') as option (option.value)}
								<option value={option.value}>{option.label}</option>
							{/each}
						</select>
					</div>
					{#each TRI_FIELDS as field (field.key)}
						<div>
							<label class="label" for="{uid}-{field.key}">{t(field.labelKey)}</label>
							<select id="{uid}-{field.key}" class="select min-h-11" bind:value={form[field.key]}>
								{#each TRI_STATE as option (option.value)}
									<option value={option.value}>{option.label}</option>
								{/each}
							</select>
						</div>
					{/each}
				</div>
				<div class="mt-4 space-y-4">
					<div>
						<label class="label" for="{uid}-free">{t('source.field.freeAccess')}</label>
						<textarea id="{uid}-free" class="textarea" bind:value={form.free_access_details}></textarea>
					</div>
					<div>
						<label class="label" for="{uid}-limits">{t('source.field.freeTierLimits')}</label>
						<textarea id="{uid}-limits" class="textarea" bind:value={form.free_tier_limits}></textarea>
					</div>
				</div>
			</section>

			{#if source}
				<section class="card p-5" aria-labelledby="{uid}-status">
					<h2 id="{uid}-status" class="mb-4 text-base font-semibold text-text">{t('source.section.status')}</h2>
					<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
						<div>
							<label class="label" for="{uid}-availability">{t('source.field.availability')}</label>
							<select id="{uid}-availability" class="select min-h-11" bind:value={form.availability_status}>
								{#each enumOptions(AVAILABILITY_STATUSES, 'status.availability') as option (option.value)}
									<option value={option.value}>{option.label}</option>
								{/each}
							</select>
							{#if fieldError('availability_status')}<p class="text-xs text-danger">{fieldError('availability_status')}</p>{/if}
						</div>
						<div>
							<label class="label" for="{uid}-maintenance">{t('source.field.maintenance')}</label>
							<select id="{uid}-maintenance" class="select min-h-11" bind:value={form.maintenance_status}>
								{#each enumOptions(MAINTENANCE_STATUSES, 'status.maintenance') as option (option.value)}
									<option value={option.value}>{option.label}</option>
								{/each}
							</select>
							{#if fieldError('maintenance_status')}<p class="text-xs text-danger">{fieldError('maintenance_status')}</p>{/if}
						</div>
						<div>
							<label class="label" for="{uid}-verification">{t('source.field.verification')}</label>
							<select id="{uid}-verification" class="select min-h-11" bind:value={form.verification_status}>
								{#each enumOptions(VERIFICATION_STATUSES, 'status.verification') as option (option.value)}
									<option value={option.value}>{option.label}</option>
								{/each}
							</select>
							{#if fieldError('verification_status')}<p class="text-xs text-danger">{fieldError('verification_status')}</p>{/if}
						</div>
						<div>
							<label class="label" for="{uid}-pricing-status">{t('source.field.pricingStatus')}</label>
							<select id="{uid}-pricing-status" class="select min-h-11" bind:value={form.pricing_status}>
								{#each enumOptions(PRICING_STATUSES, 'status.pricingStatus') as option (option.value)}
									<option value={option.value}>{option.label}</option>
								{/each}
							</select>
							{#if fieldError('pricing_status')}<p class="text-xs text-danger">{fieldError('pricing_status')}</p>{/if}
						</div>
						<label class="flex items-center gap-2 text-sm text-text sm:col-span-2">
							<input type="checkbox" class="checkbox" bind:checked={form.is_archived} />
							{t('common.archived')}
						</label>
					</div>
				</section>
			{/if}
		</div>
	</div>

	<details class="card p-5">
		<summary class="cursor-pointer text-base font-semibold text-text">{t('sources.new.more')}</summary>
		<div class="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
			<div>
				<label class="label" for="{uid}-doc">{t('source.field.documentation')}</label>
				<input id="{uid}-doc" type="url" class="input min-h-11" bind:value={form.documentation_url} />
			</div>
			<div>
				<label class="label" for="{uid}-repo">{t('source.field.repository')}</label>
				<input id="{uid}-repo" type="url" class="input min-h-11" bind:value={form.repository_url} />
			</div>
			<div>
				<label class="label" for="{uid}-pricing">{t('source.field.pricing')}</label>
				<input id="{uid}-pricing" type="url" class="input min-h-11" bind:value={form.pricing_url} />
			</div>
			<div>
				<label class="label" for="{uid}-apidocs">{t('source.field.apiDocs')}</label>
				<input id="{uid}-apidocs" type="url" class="input min-h-11" bind:value={form.api_documentation_url} />
			</div>
			<div class="sm:col-span-2">
				<label class="label" for="{uid}-canonical">{t('source.field.canonical')}</label>
				<input id="{uid}-canonical" type="url" class="input min-h-11" bind:value={form.canonical_url} />
			</div>
			<div class="sm:col-span-2">
				<label class="label" for="{uid}-usage">{t('source.field.usage')}</label>
				<textarea id="{uid}-usage" class="textarea" bind:value={form.usage_instructions}></textarea>
			</div>
			<div class="sm:col-span-2">
				<label class="label" for="{uid}-limitations">{t('source.field.limitations')}</label>
				<textarea id="{uid}-limitations" class="textarea" bind:value={form.limitations}></textarea>
			</div>
			<div class="sm:col-span-2">
				<label class="label" for="{uid}-privacy">{t('source.field.privacy')}</label>
				<textarea id="{uid}-privacy" class="textarea" bind:value={form.privacy_notes}></textarea>
			</div>
			<div class="sm:col-span-2">
				<label class="label" for="{uid}-legal">{t('source.field.legal')}</label>
				<textarea id="{uid}-legal" class="textarea" bind:value={form.legal_notes}></textarea>
			</div>
		</div>
	</details>

	<div class="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
		{#if source}
			<button type="button" class="btn btn-ghost" onclick={() => onCancel?.()}>{t('common.cancel')}</button>
		{:else}
			<a class="btn btn-ghost" href="/explorer">{t('common.cancel')}</a>
		{/if}
		<button type="submit" class="btn btn-primary" disabled={saving}>
			{#if source}
				<Save class="size-4" aria-hidden="true" />
				{t('source.action.save')}
			{:else}
				<Plus class="size-4" aria-hidden="true" />
				{t('sources.new.submit')}
			{/if}
		</button>
	</div>
</form>
