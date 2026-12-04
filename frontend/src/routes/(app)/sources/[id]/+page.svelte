<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import {
		Archive,
		ChevronRight,
		ExternalLink,
		Pencil,
		Plus,
		RotateCcwClock,
		Save,
		Scan,
		Star,
		Trash
	} from '@lucide/svelte';
	import type { PageData } from './$types';
	import { api } from '#lib/api/endpoints';
	import { ApiError } from '#lib/api/client';
	import type { SourceWrite } from '#lib/api/types';
	import { auth } from '#lib/stores/auth.svelte';
	import { toast } from '#lib/stores/toast.svelte';
	import { errorToast } from '#lib/utils/errors';
	import { t, intlLocale } from '#lib/i18n/index.svelte';
	import { formatDateTime, hostname, relativeTime } from '#lib/utils/format';
	import {
		AVAILABILITY_STATUSES,
		DIFFICULTY_LEVELS,
		MAINTENANCE_STATUSES,
		PRICING_MODELS,
		PRICING_STATUSES,
		SOURCE_TYPES,
		VERIFICATION_STATUSES,
		statusMeta
	} from '#lib/utils/status';
	import StatusChip from '#lib/components/StatusChip.svelte';
	import SourceBadges from '#lib/components/SourceBadges.svelte';
	import DetailField from '#lib/components/DetailField.svelte';
	import FilterSelect from '#lib/components/FilterSelect.svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';

	let { data }: { data: PageData } = $props();

	const source = $derived(data.source.data);
	const history = $derived(data.history.data ?? []);
	const notes = $derived(data.notes.data ?? []);
	const locale = $derived(intlLocale());

	let favorite = $state(false);
	$effect(() => {
		favorite = data.favorite;
	});

	let busy = $state<string | null>(null);
	let confirmAction = $state<{ kind: 'archive' } | { kind: 'revert'; revisionId: string } | null>(null);

	async function run(key: string, fn: () => Promise<void>): Promise<void> {
		if (busy) return;
		busy = key;
		try {
			await fn();
		} catch (error) {
			const message = errorToast(error);
			toast.error(message.message, { detail: message.detail });
		} finally {
			busy = null;
		}
	}

	function toggleFavorite() {
		return run('fav', async () => {
			if (!source) return;
			if (favorite) await api.favorites.remove(source.id);
			else await api.favorites.add(source.id);
			favorite = !favorite;
			toast.success(favorite ? t('source.favoriteAdded') : t('source.favoriteRemoved'));
		});
	}

	function verify() {
		return run('verify', async () => {
			if (!source) return;
			await api.sources.verify(source.id);
			toast.success(t('source.action.verifyQueued'));
		});
	}

	function archive() {
		return run('archive', async () => {
			if (!source) return;
			await api.sources.archive(source.id);
			confirmAction = null;
			toast.success(t('source.action.archived'));
			await refreshAll();
		});
	}

	function revert(revisionId: string) {
		return run('revert', async () => {
			if (!source) return;
			await api.sources.revert(source.id, revisionId);
			confirmAction = null;
			toast.success(t('source.action.reverted'));
			await refreshAll();
		});
	}

	/* ------------------------------------------------------------- edit */
	const TRI_STATE = [
		{ value: '', label: t('source.field.unspecified') },
		{ value: 'true', label: t('source.field.yes') },
		{ value: 'false', label: t('source.field.no') }
	];
	const tri = (value: boolean | null | undefined) => (value === true ? 'true' : value === false ? 'false' : '');

	function emptyForm() {
		return {
			name: '',
			description: '',
			detailed_description: '',
			homepage_url: '',
			documentation_url: '',
			repository_url: '',
			pricing_url: '',
			api_documentation_url: '',
			publisher: '',
			license: '',
			pricing_model: 'unknown',
			pricing_status: 'unknown',
			difficulty_level: 'unknown',
			source_type: 'other',
			availability_status: 'unknown',
			maintenance_status: 'unknown',
			verification_status: 'unverified',
			free_access_details: '',
			free_tier_limits: '',
			usage_instructions: '',
			limitations: '',
			privacy_notes: '',
			legal_notes: '',
			account_required: '',
			open_source: '',
			self_hostable: '',
			api_available: '',
			free_api_available: '',
			is_archived: false
		};
	}

	let editing = $state(false);
	let form = $state(emptyForm());
	let formErrors = $state<Record<string, string>>({});

	function startEdit() {
		if (!source) return;
		form = {
			name: source.name,
			description: source.description,
			detailed_description: source.detailed_description,
			homepage_url: source.homepage_url,
			documentation_url: source.documentation_url ?? '',
			repository_url: source.repository_url ?? '',
			pricing_url: source.pricing_url ?? '',
			api_documentation_url: source.api_documentation_url ?? '',
			publisher: source.publisher ?? '',
			license: source.license ?? '',
			pricing_model: source.pricing_model,
			pricing_status: source.pricing_status,
			difficulty_level: source.difficulty_level,
			source_type: source.source_type,
			availability_status: source.availability_status,
			maintenance_status: source.maintenance_status,
			verification_status: source.verification_status,
			free_access_details: source.free_access_details ?? '',
			free_tier_limits: source.free_tier_limits ?? '',
			usage_instructions: source.usage_instructions ?? '',
			limitations: source.limitations ?? '',
			privacy_notes: source.privacy_notes ?? '',
			legal_notes: source.legal_notes ?? '',
			account_required: tri(source.account_required),
			open_source: tri(source.open_source),
			self_hostable: tri(source.self_hostable),
			api_available: tri(source.api_available),
			free_api_available: tri(source.free_api_available),
			is_archived: source.is_archived
		};
		formErrors = {};
		editing = true;
	}

	const optional = (value: string) => (value.trim() ? value.trim() : null);
	const flag = (value: string) => (value === '' ? null : value === 'true');

	function toBody(): SourceWrite {
		return {
			name: form.name.trim(),
			description: form.description,
			detailed_description: form.detailed_description,
			homepage_url: form.homepage_url.trim(),
			documentation_url: optional(form.documentation_url),
			repository_url: optional(form.repository_url),
			pricing_url: optional(form.pricing_url),
			api_documentation_url: optional(form.api_documentation_url),
			publisher: optional(form.publisher),
			license: optional(form.license),
			pricing_model: form.pricing_model as SourceWrite['pricing_model'],
			pricing_status: form.pricing_status as SourceWrite['pricing_status'],
			difficulty_level: form.difficulty_level as SourceWrite['difficulty_level'],
			source_type: form.source_type as SourceWrite['source_type'],
			availability_status: form.availability_status as SourceWrite['availability_status'],
			maintenance_status: form.maintenance_status as SourceWrite['maintenance_status'],
			verification_status: form.verification_status as SourceWrite['verification_status'],
			free_access_details: optional(form.free_access_details),
			free_tier_limits: optional(form.free_tier_limits),
			usage_instructions: optional(form.usage_instructions),
			limitations: optional(form.limitations),
			privacy_notes: optional(form.privacy_notes),
			legal_notes: optional(form.legal_notes),
			account_required: flag(form.account_required),
			open_source: flag(form.open_source),
			self_hostable: flag(form.self_hostable),
			api_available: flag(form.api_available),
			free_api_available: flag(form.free_api_available),
			is_archived: form.is_archived
		};
	}

	function save() {
		return run('save', async () => {
			if (!source) return;
			try {
				await api.sources.update(source.id, toBody());
			} catch (error) {
				if (error instanceof ApiError && error.status === 422) formErrors = error.fieldErrors;
				throw error;
			}
			editing = false;
			toast.success(t('source.action.updated'));
			await refreshAll();
		});
	}

	const enumOptions = (values: readonly string[], prefix: string) =>
		values.map((value) => ({ value, label: t(`${prefix}.${value}`) }));

	/* ------------------------------------------------------------ notes */
	let noteTitle = $state('');
	let noteContent = $state('');

	function addNote(event: SubmitEvent) {
		event.preventDefault();
		return run('note', async () => {
			if (!source) return;
			await api.sources.addNote(source.id, { title: noteTitle.trim(), content: noteContent.trim() });
			noteTitle = '';
			noteContent = '';
			toast.success(t('source.notes.saved'));
			await refreshAll();
		});
	}

	function deleteNote(id: string) {
		return run('note', async () => {
			await api.sources.deleteNote(id);
			toast.success(t('source.notes.deleted'));
			await refreshAll();
		});
	}

	/* --------------------------------------------------------- evidence */
	const EVIDENCE_KEYS: [string, string][] = [
		['status_code', 'source.evidence.httpStatus'],
		['http_status', 'source.evidence.httpStatus'],
		['checked_at', 'source.evidence.checkedAt'],
		['final_url', 'source.evidence.finalUrl'],
		['latency_ms', 'source.evidence.latency'],
		['title', 'source.evidence.title'],
		['error', 'source.evidence.error'],
		['notes', 'source.evidence.notes']
	];
	const evidence = $derived.by(() => {
		const raw = source?.verification_evidence ?? {};
		const known: { label: string; value: string }[] = [];
		const rest: Record<string, unknown> = {};
		const seen = new Set<string>();
		for (const [key, labelKey] of EVIDENCE_KEYS) {
			const value = raw[key];
			if (value === null || value === undefined || value === '') continue;
			seen.add(key);
			known.push({ label: t(labelKey), value: typeof value === 'object' ? JSON.stringify(value) : String(value) });
		}
		for (const [key, value] of Object.entries(raw)) {
			if (!seen.has(key) && value !== null && value !== undefined && value !== '') rest[key] = value;
		}
		return { known, rest };
	});

	const fieldError = (key: string) => formErrors[key];
</script>

<svelte:head>
	<title>{source?.name ?? t('source.loading')} - {t('app.name')}</title>
</svelte:head>

{#if !source}
	{#if data.source.error?.status === 404}
		<EmptyState title={t('source.notFound')} hint={t('source.notFoundHint')}>
			<a href="/explorer" class="btn btn-primary">{t('nav.explorer')}</a>
		</EmptyState>
	{:else if data.source.error}
		<ApiDown />
	{:else}
		<div class="space-y-6" aria-busy="true">
			<p class="text-sm text-text-muted">{t('source.loading')}</p>
			<Skeleton class="h-40" />
			<div class="grid gap-6 lg:grid-cols-3">
				<div class="space-y-6 lg:col-span-2"><Skeleton class="h-64" /><Skeleton class="h-48" /></div>
				<Skeleton class="h-96" />
			</div>
		</div>
	{/if}
{:else}
	<nav aria-label="breadcrumb" class="mb-4">
		<ol class="flex flex-wrap items-center gap-1 text-xs text-text-muted">
			<li><a href="/explorer" class="link">{t('source.breadcrumb')}</a></li>
			{#if source.categories[0]}
				<li class="flex items-center gap-1" aria-hidden="true"><ChevronRight class="size-3" /></li>
				<li>
					<a href="/explorer?category_slug={encodeURIComponent(source.categories[0].slug)}" class="link">
						{source.categories[0].name}
					</a>
				</li>
			{/if}
			<li class="flex items-center gap-1" aria-hidden="true"><ChevronRight class="size-3" /></li>
			<li aria-current="page" class="max-w-xs truncate font-medium text-text">{source.name}</li>
		</ol>
	</nav>

	<article class="space-y-6">
		<header class="card p-5">
			<div class="flex flex-col gap-4 lg:flex-row lg:items-start">
				<div class="min-w-0 flex-1">
					<div class="flex flex-wrap items-center gap-2">
						<h1 class="text-2xl font-bold text-text">{source.name}</h1>
						<span class="badge">{t(statusMeta('sourceType', source.source_type).labelKey)}</span>
						{#if source.is_archived}<span class="chip chip-muted">{t('common.archived')}</span>{/if}
					</div>
					<p class="mt-1 text-sm text-text-muted">{source.description}</p>
					{#if source.publisher}
						<p class="mt-1 text-xs text-text-muted">{t('source.field.publisher')} : {source.publisher}</p>
					{/if}
				</div>
				<div class="flex flex-wrap items-center gap-2 lg:max-w-[45%] lg:justify-end">
					<a class="btn btn-primary" href={source.homepage_url} target="_blank" rel="noopener noreferrer">
						<ExternalLink class="size-4" aria-hidden="true" />
						{hostname(source.homepage_url)}
					</a>
					<button
						type="button"
						class="btn btn-ghost"
						onclick={toggleFavorite}
						disabled={busy === 'fav'}
						aria-pressed={favorite}
					>
						<Star class="size-4 {favorite ? 'fill-warning text-warning' : ''}" aria-hidden="true" />
						{favorite ? t('source.action.unfavorite') : t('source.action.favorite')}
					</button>
					{#if auth.isAdmin}
						<button type="button" class="btn btn-ghost" onclick={() => (editing ? (editing = false) : startEdit())} aria-pressed={editing}>
							<Pencil class="size-4" aria-hidden="true" />
							{editing ? t('source.action.cancelEdit') : t('source.action.edit')}
						</button>
						<button type="button" class="btn btn-ghost" onclick={verify} disabled={busy !== null}>
							<Scan class="size-4" aria-hidden="true" />
							{t('source.action.verify')}
						</button>
						<button type="button" class="btn btn-ghost" onclick={() => (confirmAction = { kind: 'archive' })} disabled={busy !== null}>
							<Archive class="size-4" aria-hidden="true" />
							{t('source.action.archive')}
						</button>
					{/if}
				</div>
			</div>
			<div class="mt-4 flex flex-wrap gap-1.5">
				<StatusChip kind="availability" value={source.availability_status} dot />
				<StatusChip kind="maintenance" value={source.maintenance_status} />
				<StatusChip kind="pricingModel" value={source.pricing_model} />
				<StatusChip kind="pricingStatus" value={source.pricing_status} />
				<StatusChip kind="verification" value={source.verification_status} />
				<StatusChip kind="difficulty" value={source.difficulty_level} />
				<SourceBadges source={source} withLabels />
			</div>
			{#if source.is_archived}
				<p class="alert alert-warning mt-4" role="status">{t('source.archivedBanner')}</p>
			{/if}
		</header>

		{#if editing}
			<section class="card p-5" aria-labelledby="edit-title">
				<h2 id="edit-title" class="mb-1 text-base font-semibold text-text">{t('source.edit.title')}</h2>
				<p class="mb-4 text-xs text-text-muted">{t('source.edit.hint')}</p>
				<form class="grid gap-4 sm:grid-cols-2" onsubmit={(event) => { event.preventDefault(); void save(); }} novalidate>
					<div class="sm:col-span-2">
						<label class="label" for="f-name">{t('source.field.name')} *</label>
						<input id="f-name" class="input" bind:value={form.name} required />
						{#if fieldError('name')}<p class="text-xs text-danger">{fieldError('name')}</p>{/if}
					</div>
					<div class="sm:col-span-2">
						<label class="label" for="f-url">{t('source.field.url')} *</label>
						<input id="f-url" type="url" class="input" bind:value={form.homepage_url} required />
						{#if fieldError('homepage_url')}<p class="text-xs text-danger">{fieldError('homepage_url')}</p>{/if}
					</div>
					<div class="sm:col-span-2">
						<label class="label" for="f-desc">{t('source.field.description')}</label>
						<textarea id="f-desc" class="textarea" bind:value={form.description}></textarea>
					</div>
					<div class="sm:col-span-2">
						<label class="label" for="f-detailed">{t('source.field.detailedDescription')}</label>
						<textarea id="f-detailed" class="textarea min-h-40" bind:value={form.detailed_description}></textarea>
					</div>
					<FilterSelect label={t('source.field.sourceType')} value={form.source_type} options={enumOptions(SOURCE_TYPES, 'status.sourceType')} onchange={(v) => (form.source_type = v)} />
					<FilterSelect label={t('source.field.difficulty')} value={form.difficulty_level} options={enumOptions(DIFFICULTY_LEVELS, 'status.difficulty')} onchange={(v) => (form.difficulty_level = v)} />
					<FilterSelect label={t('source.field.pricingModel')} value={form.pricing_model} options={enumOptions(PRICING_MODELS, 'status.pricingModel')} onchange={(v) => (form.pricing_model = v)} />
					<FilterSelect label={t('source.field.pricingStatus')} value={form.pricing_status} options={enumOptions(PRICING_STATUSES, 'status.pricingStatus')} onchange={(v) => (form.pricing_status = v)} />
					<FilterSelect label={t('source.field.availability')} value={form.availability_status} options={enumOptions(AVAILABILITY_STATUSES, 'status.availability')} onchange={(v) => (form.availability_status = v)} />
					<FilterSelect label={t('source.field.maintenance')} value={form.maintenance_status} options={enumOptions(MAINTENANCE_STATUSES, 'status.maintenance')} onchange={(v) => (form.maintenance_status = v)} />
					<FilterSelect label={t('source.field.verification')} value={form.verification_status} options={enumOptions(VERIFICATION_STATUSES, 'status.verification')} onchange={(v) => (form.verification_status = v)} />
					<FilterSelect label={t('source.field.accountRequired')} value={form.account_required} options={TRI_STATE} onchange={(v) => (form.account_required = v)} />
					<FilterSelect label={t('source.field.openSource')} value={form.open_source} options={TRI_STATE} onchange={(v) => (form.open_source = v)} />
					<FilterSelect label={t('source.field.selfHostable')} value={form.self_hostable} options={TRI_STATE} onchange={(v) => (form.self_hostable = v)} />
					<FilterSelect label={t('source.field.apiAvailable')} value={form.api_available} options={TRI_STATE} onchange={(v) => (form.api_available = v)} />
					<FilterSelect label={t('source.field.freeApi')} value={form.free_api_available} options={TRI_STATE} onchange={(v) => (form.free_api_available = v)} />
					<div>
						<label class="label" for="f-publisher">{t('source.field.publisher')}</label>
						<input id="f-publisher" class="input" bind:value={form.publisher} />
					</div>
					<div>
						<label class="label" for="f-license">{t('source.field.license')}</label>
						<input id="f-license" class="input" bind:value={form.license} />
					</div>
					<div>
						<label class="label" for="f-doc">{t('source.field.documentation')}</label>
						<input id="f-doc" type="url" class="input" bind:value={form.documentation_url} />
					</div>
					<div>
						<label class="label" for="f-repo">{t('source.field.repository')}</label>
						<input id="f-repo" type="url" class="input" bind:value={form.repository_url} />
					</div>
					<div>
						<label class="label" for="f-pricing">{t('source.field.pricing')}</label>
						<input id="f-pricing" type="url" class="input" bind:value={form.pricing_url} />
					</div>
					<div>
						<label class="label" for="f-apidocs">{t('source.field.apiDocs')}</label>
						<input id="f-apidocs" type="url" class="input" bind:value={form.api_documentation_url} />
					</div>
					<div class="sm:col-span-2">
						<label class="label" for="f-free">{t('source.field.freeAccess')}</label>
						<textarea id="f-free" class="textarea" bind:value={form.free_access_details}></textarea>
					</div>
					<div class="sm:col-span-2">
						<label class="label" for="f-limits">{t('source.field.freeTierLimits')}</label>
						<textarea id="f-limits" class="textarea" bind:value={form.free_tier_limits}></textarea>
					</div>
					<div class="sm:col-span-2">
						<label class="label" for="f-usage">{t('source.field.usage')}</label>
						<textarea id="f-usage" class="textarea" bind:value={form.usage_instructions}></textarea>
					</div>
					<div class="sm:col-span-2">
						<label class="label" for="f-limitations">{t('source.field.limitations')}</label>
						<textarea id="f-limitations" class="textarea" bind:value={form.limitations}></textarea>
					</div>
					<div class="sm:col-span-2">
						<label class="label" for="f-privacy">{t('source.field.privacy')}</label>
						<textarea id="f-privacy" class="textarea" bind:value={form.privacy_notes}></textarea>
					</div>
					<div class="sm:col-span-2">
						<label class="label" for="f-legal">{t('source.field.legal')}</label>
						<textarea id="f-legal" class="textarea" bind:value={form.legal_notes}></textarea>
					</div>
					<label class="flex items-center gap-2 text-sm text-text sm:col-span-2">
						<input type="checkbox" class="checkbox" bind:checked={form.is_archived} />
						{t('common.archived')}
					</label>
					<div class="flex flex-wrap justify-end gap-2 border-t border-border pt-4 sm:col-span-2">
						<button type="button" class="btn btn-ghost" onclick={() => (editing = false)}>{t('common.cancel')}</button>
						<button type="submit" class="btn btn-primary" disabled={busy === 'save'}>
							<Save class="size-4" aria-hidden="true" />
							{t('source.action.save')}
						</button>
					</div>
				</form>
			</section>
		{:else}
			<div class="grid gap-6 lg:grid-cols-3">
				<div class="space-y-6 lg:col-span-2">
					<section class="card p-5" aria-labelledby="sec-overview">
						<h2 id="sec-overview" class="mb-3 text-base font-semibold text-text">{t('source.section.overview')}</h2>
						<p class="text-sm whitespace-pre-wrap text-text">{source.detailed_description || source.description || t('source.detailledDescription.empty')}</p>
						{#if source.use_cases.length > 0}
							<h3 class="mt-4 mb-1 text-xs font-medium tracking-wide text-text-muted uppercase">{t('source.field.useCases')}</h3>
							<ul class="flex flex-wrap gap-1">{#each source.use_cases as useCase (useCase)}<li class="badge">{useCase}</li>{/each}</ul>
						{/if}
					</section>

					<section class="card p-5" aria-labelledby="sec-access">
						<h2 id="sec-access" class="mb-2 text-base font-semibold text-text">{t('source.section.access')}</h2>
						<dl>
							<DetailField label={t('source.field.pricingModel')}><StatusChip kind="pricingModel" value={source.pricing_model} /></DetailField>
							<DetailField label={t('source.field.pricingStatus')}><StatusChip kind="pricingStatus" value={source.pricing_status} /></DetailField>
							<DetailField label={t('source.field.freeAccess')} value={source.free_access_details} />
							<DetailField label={t('source.field.freeTierLimits')} value={source.free_tier_limits} />
							<DetailField label={t('source.field.accountRequired')} value={source.account_required === null ? '' : source.account_required ? t('source.field.yes') : t('source.field.no')} />
							<DetailField label={t('source.field.openSource')} value={source.open_source === null ? '' : source.open_source ? t('source.field.yes') : t('source.field.no')} />
							<DetailField label={t('source.field.selfHostable')} value={source.self_hostable === null ? '' : source.self_hostable ? t('source.field.yes') : t('source.field.no')} />
							<DetailField label={t('source.field.apiAvailable')} value={source.api_available === null ? '' : source.api_available ? t('source.field.yes') : t('source.field.no')} />
							<DetailField label={t('source.field.freeApi')} value={source.free_api_available === null ? '' : source.free_api_available ? t('source.field.yes') : t('source.field.no')} />
							<DetailField label={t('source.field.license')} value={source.license} />
							<DetailField label={t('source.field.publisher')} value={source.publisher} />
						</dl>
					</section>

					<section class="card p-5" aria-labelledby="sec-avail">
						<h2 id="sec-avail" class="mb-2 text-base font-semibold text-text">{t('source.section.availability')}</h2>
						<dl>
							<DetailField label={t('source.field.availability')}><StatusChip kind="availability" value={source.availability_status} dot /></DetailField>
							<DetailField label={t('source.field.maintenance')}><StatusChip kind="maintenance" value={source.maintenance_status} /></DetailField>
							<DetailField label={t('source.field.verification')}><StatusChip kind="verification" value={source.verification_status} /></DetailField>
							<DetailField label={t('source.field.lastVerified')} value={formatDateTime(source.last_verified_at, locale)} />
							<DetailField label={t('source.field.lastHttp')} value={formatDateTime(source.last_http_check_at, locale)} />
							<DetailField label={t('source.field.lastFunctional')} value={formatDateTime(source.last_functional_check_at, locale)} />
							<DetailField label={t('source.field.lastPricing')} value={formatDateTime(source.last_pricing_check_at, locale)} />
							<DetailField label={t('source.field.lastRepo')} value={formatDateTime(source.last_repository_activity_at, locale)} />
						</dl>
					</section>

					<section class="card p-5" aria-labelledby="sec-docs">
						<h2 id="sec-docs" class="mb-2 text-base font-semibold text-text">{t('source.section.documentation')}</h2>
						<dl>
							{#each [
								[t('source.field.homepage'), source.homepage_url],
								[t('source.field.canonical'), source.canonical_url],
								[t('source.field.documentation'), source.documentation_url],
								[t('source.field.repository'), source.repository_url],
								[t('source.field.pricing'), source.pricing_url],
								[t('source.field.apiDocs'), source.api_documentation_url]
							] as [string, string | null][] as [label, url] (label)}
								<DetailField {label} value={url ?? ''}>
									{#if url}
										<a href={url} target="_blank" rel="noopener noreferrer" class="link inline-flex max-w-full items-center gap-1">
											<span class="truncate">{url}</span>
											<ExternalLink class="size-3 shrink-0" aria-hidden="true" />
										</a>
									{:else}
										<span class="text-text-muted italic">{t('source.field.unspecified')}</span>
									{/if}
								</DetailField>
							{/each}
						</dl>
					</section>

					<section class="card p-5" aria-labelledby="sec-legal">
						<h2 id="sec-legal" class="mb-2 text-base font-semibold text-text">{t('source.section.legal')}</h2>
						<dl>
							<DetailField label={t('source.field.legal')} value={source.legal_notes} />
							<DetailField label={t('source.field.privacy')} value={source.privacy_notes} />
							<DetailField label={t('source.field.limitations')} value={source.limitations} />
							<DetailField label={t('source.field.coverage')} value={source.geographical_coverage} />
						</dl>
					</section>
				</div>

				<div class="space-y-6">
					<section class="card p-5" aria-labelledby="sec-identity">
						<h2 id="sec-identity" class="mb-2 text-base font-semibold text-text">{t('source.section.identity')}</h2>
						<dl>
							<DetailField label={t('source.field.sourceType')}><StatusChip kind="sourceType" value={source.source_type} /></DetailField>
							<DetailField label={t('source.field.interactionType')} value={t(`status.interaction.${source.interaction_type}`)} />
							<DetailField label={t('source.field.discoveryOrigin')}><StatusChip kind="discoveryOrigin" value={source.discovery_origin} /></DetailField>
							<DetailField label={t('source.field.confidence')} value={t(`status.confidence.${source.confidence_level}`)} />
							<DetailField label={t('source.field.popularity')} value={String(source.popularity_score)} />
							<DetailField label={t('source.field.createdAt')} value={formatDateTime(source.created_at, locale)} />
							<DetailField label={t('source.field.updatedAt')} value={formatDateTime(source.updated_at, locale)} />
							<DetailField label={t('source.field.platforms')} value={source.supported_platforms} />
							<DetailField label={t('source.field.languages')} value={source.supported_languages} />
						</dl>
					</section>

					<section class="card p-5" aria-labelledby="sec-tags">
						<h2 id="sec-tags" class="mb-2 text-base font-semibold text-text">{t('source.field.categories')}</h2>
						<ul class="flex flex-wrap gap-1">
							{#each source.categories as category (category.id)}
								<li><a href="/explorer?category_slug={encodeURIComponent(category.slug)}" class="badge hover:bg-accent-soft hover:text-accent">{category.name}</a></li>
							{/each}
						</ul>
						<h2 class="mt-4 mb-2 text-base font-semibold text-text">{t('source.field.tags')}</h2>
						<ul class="flex flex-wrap gap-1">
							{#each source.tags as tag (tag.id)}
								<li><a href="/explorer?tag={encodeURIComponent(tag.slug)}" class="badge hover:bg-accent-soft hover:text-accent">#{tag.name}</a></li>
							{:else}
								<li class="text-sm text-text-muted">{t('source.field.unspecified')}</li>
							{/each}
						</ul>
					</section>

					<section class="card p-5" aria-labelledby="sec-evidence">
						<h2 id="sec-evidence" class="mb-2 text-base font-semibold text-text">{t('source.section.evidence')}</h2>
						{#if evidence.known.length === 0 && Object.keys(evidence.rest).length === 0}
							<p class="text-sm text-text-muted">{t('source.evidence.empty')}</p>
						{:else}
							<dl>
								{#each evidence.known as item (item.label)}
									<DetailField label={item.label} value={item.value} />
								{/each}
							</dl>
							{#if Object.keys(evidence.rest).length > 0}
								<details class="mt-2">
									<summary class="cursor-pointer text-xs text-text-muted">{t('source.evidence.raw')}</summary>
									<pre class="mt-2 overflow-x-auto rounded-lg bg-surface-2 p-3 text-[11px] text-text">{JSON.stringify(evidence.rest, null, 2)}</pre>
								</details>
							{/if}
						{/if}
					</section>

					<section class="card p-5" aria-labelledby="sec-notes">
						<h2 id="sec-notes" class="mb-2 text-base font-semibold text-text">{t('source.section.notes')}</h2>
						<form class="space-y-2" onsubmit={addNote}>
							<div>
								<label class="label" for="note-title">{t('source.notes.title')}</label>
								<input id="note-title" class="input" bind:value={noteTitle} required />
							</div>
							<div>
								<label class="label" for="note-content">{t('source.notes.content')}</label>
								<textarea id="note-content" class="textarea" bind:value={noteContent}></textarea>
							</div>
							<button type="submit" class="btn btn-primary btn-sm" disabled={busy !== null}>
								<Plus class="size-3.5" aria-hidden="true" />
								{t('source.notes.add')}
							</button>
						</form>
						{#if notes.length > 0}
							<ul class="mt-4 space-y-3">
								{#each notes as note (note.id)}
									<li class="rounded-lg border border-border p-3">
										<div class="flex items-start justify-between gap-2">
											<p class="text-sm font-medium text-text">{note.title || t('common.untitled')}</p>
											<button type="button" class="btn btn-ghost btn-icon -mr-1 -mt-1 size-7 text-danger" onclick={() => deleteNote(note.id)} disabled={busy !== null} aria-label={t('common.delete')} title={t('common.delete')}>
												<Trash class="size-3.5" aria-hidden="true" />
											</button>
										</div>
										{#if note.content}<p class="mt-1 text-sm whitespace-pre-wrap text-text-muted">{note.content}</p>{/if}
										<p class="mt-1 text-[11px] text-text-muted">{t('common.updated')} {relativeTime(note.updated_at, locale)}</p>
									</li>
								{/each}
							</ul>
						{:else}
							<p class="mt-3 text-sm text-text-muted">{t('source.notes.empty')}</p>
						{/if}
					</section>

					<section class="card p-5" aria-labelledby="sec-history">
						<h2 id="sec-history" class="mb-2 text-base font-semibold text-text">{t('source.section.history')}</h2>
						{#if history.length === 0}
							<p class="text-sm text-text-muted">{t('source.history.empty')}</p>
						{:else}
							<ol class="relative space-y-4 border-l border-border pl-4">
								{#each history as revision, index (revision.id)}
									<li class="relative">
										<span class="absolute top-1.5 -left-[21px] size-2.5 rounded-full {index === 0 ? 'bg-accent' : 'bg-border'}" aria-hidden="true"></span>
										<div class="flex flex-wrap items-center gap-2">
											<p class="text-sm font-medium text-text">{t('source.history.revision', { n: revision.revision })}</p>
											{#if index === 0}<span class="chip chip-accent">{t('source.history.current')}</span>{/if}
											{#if auth.isAdmin && index > 0}
												<button type="button" class="btn btn-ghost btn-sm" onclick={() => (confirmAction = { kind: 'revert', revisionId: revision.id })} disabled={busy !== null}>
													<RotateCcwClock class="size-3.5" aria-hidden="true" />
													{t('source.action.revert')}
												</button>
											{/if}
										</div>
										<p class="mt-0.5 text-xs text-text-muted">
											<time datetime={revision.created_at} title={formatDateTime(revision.created_at, locale)}>{relativeTime(revision.created_at, locale)}</time>
											{#if revision.changed_by}<span> · {t('source.history.by', { who: revision.changed_by })}</span>{/if}
											<span> · {t('source.history.changes', { n: Object.keys(revision.data ?? {}).length })}</span>
										</p>
										{#if revision.change_reason}<p class="mt-1 text-xs italic text-text-muted">{revision.change_reason}</p>{/if}
									</li>
								{/each}
							</ol>
						{/if}
					</section>
				</div>
			</div>
		{/if}
	</article>
{/if}

<ConfirmDialog
	open={confirmAction?.kind === 'archive'}
	title={t('source.action.archive')}
	message={t('source.action.confirmArchive')}
	confirmLabel={t('source.action.archive')}
	danger
	onconfirm={archive}
	oncancel={() => (confirmAction = null)}
/>
<ConfirmDialog
	open={confirmAction?.kind === 'revert'}
	title={t('source.action.revert')}
	message={t('source.action.confirmRevert')}
	confirmLabel={t('source.action.revert')}
	danger
	onconfirm={() => revert((confirmAction as { revisionId: string })?.revisionId ?? '')}
	oncancel={() => (confirmAction = null)}
/>
