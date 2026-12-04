<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { Check, Pencil, Plus, Power, ShieldCheck, X } from '@lucide/svelte';
	import type { PageData } from './$types';
	import { api } from '#lib/api/endpoints';
	import { ApiError } from '#lib/api/client';
	import type { AdminToken, AdminUser, JobRow, TokenRead } from '#lib/api/types';
	import { auth } from '#lib/stores/auth.svelte';
	import { t, intlLocale } from '#lib/i18n/index.svelte';
	import { toast } from '#lib/stores/toast.svelte';
	import { useAction } from '#lib/utils/action.svelte';
	import { describeCron, formatDate, formatDateTime } from '#lib/utils/format';
	import { tokenScopeKey } from '#lib/utils/status';
	import { isNotFound } from '#lib/utils/load';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import Tabs from '#lib/components/Tabs.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import FeatureUnavailable from '#lib/components/FeatureUnavailable.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import Modal from '#lib/components/Modal.svelte';

	let { data }: { data: PageData } = $props();

	const action = useAction();
	const locale = $derived(intlLocale());

	const tabs = [
		{ value: 'users', labelKey: 'admin.section.users' },
		{ value: 'jobs', labelKey: 'admin.section.jobs' },
		{ value: 'tokens', labelKey: 'admin.section.tokens' },
		{ value: 'settings', labelKey: 'admin.section.settings' }
	];
	let tab = $state('users');

	/* ------------------------------------------------------------- users */
	const users = $derived(data.users.data ?? []);

	let userOpen = $state(false);
	let userErrors = $state<Record<string, string>>({});
	let userForm = $state({ email: '', password: '', display_name: '', is_admin: false });

	function openUser() {
		userForm = { email: '', password: '', display_name: '', is_admin: false };
		userErrors = {};
		userOpen = true;
	}

	function createUser(event: SubmitEvent) {
		event.preventDefault();
		userErrors = {};
		if (!userForm.email.trim()) {
			userErrors = { email: t('common.required') };
			return;
		}
		if (userForm.password.length < 8) {
			userErrors = { password: t('admin.users.passwordHint') };
			return;
		}
		void action.run('user', async () => {
			try {
				await api.admin.createUser({
					email: userForm.email.trim(),
					password: userForm.password,
					display_name: userForm.display_name.trim() || undefined,
					is_admin: userForm.is_admin
				});
			} catch (error) {
				if (error instanceof ApiError && error.status === 422) {
					userErrors = error.fieldErrors;
					return;
				}
				throw error;
			}
			userOpen = false;
			toast.success(t('admin.users.created'));
			await refreshAll();
		});
	}

	/** Deactivating and admin-toggle go through a confirmation. */
	let confirmUser = $state<{ kind: 'deactivate' | 'admin'; user: AdminUser } | null>(null);

	const confirmUserMessage = $derived.by(() => {
		const target = confirmUser;
		if (!target) return '';
		if (target.kind === 'deactivate') return t('admin.users.confirmDeactivate');
		return target.user.is_admin
			? `Retirer les droits d'administrateur à ${target.user.email} ?`
			: `Donner les droits d'administrateur à ${target.user.email} ?`;
	});

	function activate(user: AdminUser) {
		void action.run(`activate:${user.id}`, async () => {
			await api.admin.updateUser(user.id, { is_active: true });
			toast.success(t('admin.users.updated'));
			await refreshAll();
		});
	}

	function applyUserChange() {
		const target = confirmUser;
		if (!target) return;
		void action.run(`user:${target.user.id}`, async () => {
			if (target.kind === 'deactivate') await api.admin.updateUser(target.user.id, { is_active: false });
			else await api.admin.updateUser(target.user.id, { is_admin: !target.user.is_admin });
			confirmUser = null;
			toast.success(t('admin.users.updated'));
			await refreshAll();
		});
	}

	/* ------------------------------------------------------------- jobs */
	const jobs = $derived(data.jobs.data ?? []);

	let cronEditing = $state<string | null>(null);
	let cronDraft = $state('');

	function editCron(job: JobRow) {
		cronEditing = job.id;
		cronDraft = job.schedule_cron ?? '';
	}

	function saveCron(job: JobRow) {
		if (cronEditing !== job.id) return;
		const value = cronDraft.trim();
		cronEditing = null;
		if (!value || value === (job.schedule_cron ?? '')) return;
		void action.run(`cron:${job.id}`, async () => {
			await api.admin.updateJob(job.id, { schedule_cron: value });
			toast.success(t('admin.jobs.updated'));
			await refreshAll();
		});
	}

	function toggleJob(job: JobRow) {
		void action.run(`job:${job.id}`, async () => {
			await api.admin.updateJob(job.id, { enabled: !(job.enabled ?? false) });
			toast.success(t('admin.jobs.updated'));
			await refreshAll();
		});
	}

	function jobStatusClass(value: string | null | undefined): string {
		switch (value) {
			case 'success':
			case 'done':
				return 'chip-success';
			case 'failed':
			case 'error':
				return 'chip-danger';
			case 'running':
				return 'chip-info';
			default:
				return 'chip-muted';
		}
	}

	/* ------------------------------------------------------------ tokens */
	const tokens = $derived(data.tokens.data ?? []);

	let confirmRevoke = $state<AdminToken | null>(null);

	function revokeToken() {
		const token = confirmRevoke;
		if (!token) return;
		void action.run(`revoke:${token.id}`, async () => {
			await api.admin.revokeToken(token.id);
			confirmRevoke = null;
			toast.success(t('admin.tokens.revoked'));
			await refreshAll();
		});
	}

	function tokenStatus(token: TokenRead): { label: string; cls: string } {
		if (token.revoked_at) return { label: t('settings.tokens.revoked'), cls: 'chip-danger' };
		if (token.expires_at && new Date(token.expires_at).getTime() < Date.now()) {
			return { label: t('settings.tokens.expired'), cls: 'chip-muted' };
		}
		return { label: t('settings.tokens.valid'), cls: 'chip-success' };
	}

	/* ---------------------------------------------------------- settings */
	const hermesEnabled = $derived(data.settings.data?.hermes_write_enabled === true);
	let confirmHermesOff = $state(false);

	function onHermesChange(event: Event) {
		const target = event.currentTarget as HTMLInputElement;
		if (target.checked) {
			target.checked = false; // re-rendered from the loaded settings after refresh
			void setHermes(true);
		} else {
			target.checked = true; // stays on until the confirmation
			confirmHermesOff = true;
		}
	}

	function setHermes(value: boolean) {
		return action.run('settings', async () => {
			await api.admin.updateSettings({ hermes_write_enabled: value });
			confirmHermesOff = false;
			toast.success(t('admin.settings.saved'));
			await refreshAll();
		});
	}
</script>

<svelte:head>
	<title>{t('admin.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('admin.title')} subtitle={t('admin.subtitle')}>
	{#snippet children()}
		<Tabs {tabs} value={tab} onchange={(value) => (tab = value)} label={t('admin.title')} />
	{/snippet}
</PageHeader>

{#if !auth.isAdmin}
	<EmptyState title={t('admin.adminOnly')}>
		<a href="/" class="btn btn-primary">{t('common.home')}</a>
	</EmptyState>
{:else if tab === 'users'}
	{#if data.users.error}
		{#if isNotFound(data.users.error)}
			<FeatureUnavailable />
		{:else}
			<ApiDown />
		{/if}
	{:else}
		<div class="mb-4 flex justify-end">
			<button type="button" class="btn btn-primary" onclick={openUser}>
				<Plus class="size-4" aria-hidden="true" />
				{t('admin.users.new')}
			</button>
		</div>
		{#if users.length === 0}
			<EmptyState title={t('admin.users.empty')} />
		{:else}
			<div class="card overflow-x-auto">
				<table class="w-full min-w-170">
					<thead>
						<tr>
							<th class="th">{t('admin.users.table.email')}</th>
							<th class="th">{t('admin.users.displayName')}</th>
							<th class="th">{t('admin.users.table.role')}</th>
							<th class="th">{t('admin.users.table.status')}</th>
							<th class="th">{t('admin.users.table.created')}</th>
							<th class="th">{t('common.actions')}</th>
						</tr>
					</thead>
					<tbody>
						{#each users as user (user.id)}
							{@const self = user.id === auth.user?.id}
							{@const active = user.is_active ?? true}
							<tr class="border-t border-border hover:bg-surface-2/60">
								<td class="td">
									<span class="font-medium text-text">{user.email}</span>
									{#if self}<span class="chip chip-accent ml-1">{t('admin.users.you')}</span>{/if}
								</td>
								<td class="td text-text-muted">{user.display_name || '-'}</td>
								<td class="td">
									<span class="chip {user.is_admin ? 'chip-accent' : 'chip-muted'}">
										{t(user.is_admin ? 'common.admin' : 'common.member')}
									</span>
								</td>
								<td class="td">
									<span class="chip {active ? 'chip-success' : 'chip-muted'}">
										{t(active ? 'common.active' : 'common.inactive')}
									</span>
								</td>
								<td class="td whitespace-nowrap text-xs text-text-muted">
									{formatDate(user.created_at, locale)}
								</td>
								<td class="td">
									<div class="flex flex-wrap items-center justify-end gap-0.5">
										{#if active}
											{#if !self}
												<button
													type="button"
													class="btn btn-ghost btn-icon"
													onclick={() => (confirmUser = { kind: 'deactivate', user })}
													disabled={action.isBusy}
													aria-label={t('admin.users.deactivate')}
													title={t('admin.users.deactivate')}
												>
													<Power class="size-4" aria-hidden="true" />
												</button>
											{/if}
										{:else}
											<button
												type="button"
												class="btn btn-ghost btn-sm"
												onclick={() => activate(user)}
												disabled={action.isBusy}
											>
												<Check class="size-3.5" aria-hidden="true" />
												{t('admin.users.activate')}
											</button>
										{/if}
										<button
											type="button"
											class="btn btn-ghost btn-icon"
											onclick={() => (confirmUser = { kind: 'admin', user })}
											disabled={action.isBusy}
											aria-label={t('common.role')}
											title={t('common.role')}
										>
											<ShieldCheck class="size-4 {user.is_admin ? 'text-accent' : ''}" aria-hidden="true" />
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
{:else if tab === 'jobs'}
	{#if data.jobs.error}
		{#if isNotFound(data.jobs.error)}
			<FeatureUnavailable />
		{:else}
			<ApiDown />
		{/if}
	{:else if jobs.length === 0}
		<EmptyState title={t('admin.jobs.empty')} />
	{:else}
		<div class="card overflow-x-auto">
			<table class="w-full min-w-170">
				<thead>
					<tr>
						<th class="th">{t('admin.jobs.type')}</th>
						<th class="th">{t('admin.jobs.schedule')}</th>
						<th class="th">{t('admin.jobs.nextRun')}</th>
						<th class="th">{t('admin.jobs.lastStatus')}</th>
						<th class="th">{t('common.status')}</th>
					</tr>
				</thead>
				<tbody>
					{#each jobs as job (job.id)}
						<tr class="border-t border-border hover:bg-surface-2/60">
							<td class="td">
								<span class="font-mono text-sm text-text">{job.job_type ?? job.id}</span>
								<p class="mt-0.5 text-xs text-text-muted">{job.name ?? ''}</p>
							</td>
							<td class="td">
								{#if cronEditing === job.id}
									<input
										class="input max-w-44 py-1 font-mono text-sm"
										bind:value={cronDraft}
										onkeydown={(event) => {
											if (event.key === 'Enter') saveCron(job);
											if (event.key === 'Escape') cronEditing = null;
										}}
										onblur={() => saveCron(job)}
										aria-label={t('admin.jobs.editSchedule')}
									/>
								{:else}
									<div class="flex items-center gap-2">
										<span class="font-mono text-sm text-text">{job.schedule_cron ?? '-'}</span>
										<button
											type="button"
											class="btn btn-ghost btn-icon size-7"
											onclick={() => editCron(job)}
											disabled={action.isBusy}
											aria-label={t('admin.jobs.editSchedule')}
											title={t('admin.jobs.editSchedule')}
										>
											<Pencil class="size-3.5" aria-hidden="true" />
										</button>
									</div>
								{/if}
								<p class="mt-0.5 text-xs text-text-muted">
									{describeCron(job.schedule_cron, t)}
								</p>
							</td>
							<td class="td whitespace-nowrap text-xs text-text-muted">
								{job.next_run_at ? formatDateTime(job.next_run_at, locale) : t('common.noneYet')}
							</td>
							<td class="td">
								<span class="chip {jobStatusClass(job.last_status)}">
									{job.last_status ?? t('common.unknown')}
								</span>
							</td>
							<td class="td">
								<label class="flex items-center gap-2 text-sm text-text">
									<input
										type="checkbox"
										class="checkbox"
										checked={job.enabled ?? false}
										onchange={() => toggleJob(job)}
										disabled={action.isBusy}
									/>
									{t((job.enabled ?? false) ? 'admin.jobs.enabled' : 'admin.jobs.disabled')}
								</label>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
{:else if tab === 'tokens'}
	{#if data.tokens.error}
		{#if isNotFound(data.tokens.error)}
			<FeatureUnavailable />
		{:else}
			<ApiDown />
		{/if}
	{:else if tokens.length === 0}
		<EmptyState title={t('admin.tokens.empty')} />
	{:else}
		<div class="card overflow-x-auto">
			<table class="w-full min-w-200">
				<thead>
					<tr>
						<th class="th">{t('settings.tokens.nameCol')}</th>
						<th class="th">{t('admin.tokens.table.user')}</th>
						<th class="th">Préfixe</th>
						<th class="th">{t('settings.tokens.scopesCol')}</th>
						<th class="th">{t('settings.tokens.expiresCol')}</th>
						<th class="th">{t('settings.tokens.lastUsedCol')}</th>
						<th class="th">{t('common.status')}</th>
						<th class="th">{t('common.actions')}</th>
					</tr>
				</thead>
				<tbody>
					{#each tokens as token (token.id)}
						{@const status = tokenStatus(token)}
						<tr class="border-t border-border hover:bg-surface-2/60">
							<td class="td font-medium text-text">{token.name}</td>
							<td class="td text-text-muted">{token.user_email}</td>
							<td class="td font-mono text-xs text-text-muted">{token.prefix}…</td>
							<td class="td">
								<ul class="flex max-w-64 flex-wrap gap-1">
									{#each token.scopes as scope (scope)}
										<li class="badge">{t(tokenScopeKey(scope))}</li>
									{/each}
								</ul>
							</td>
							<td class="td whitespace-nowrap text-xs text-text-muted">
								{token.expires_at ? formatDate(token.expires_at, locale) : t('settings.tokens.never')}
							</td>
							<td class="td whitespace-nowrap text-xs text-text-muted">
								{token.last_used_at ? formatDate(token.last_used_at, locale) : t('settings.tokens.never')}
							</td>
							<td class="td"><span class="chip {status.cls}">{status.label}</span></td>
							<td class="td text-right">
								{#if !token.revoked_at}
									<button
										type="button"
										class="btn btn-ghost btn-sm text-danger"
										onclick={() => (confirmRevoke = token)}
										disabled={action.isBusy}
									>
										<X class="size-3.5" aria-hidden="true" />
										{t('settings.tokens.revoke')}
									</button>
								{/if}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
{:else if tab === 'settings'}
	{#if data.settings.error}
		{#if isNotFound(data.settings.error)}
			<FeatureUnavailable />
		{:else}
			<ApiDown />
		{/if}
	{:else}
		<section class="card max-w-xl p-5" aria-labelledby="admin-settings-title">
			<h2 id="admin-settings-title" class="mb-1 text-base font-semibold text-text">{t('admin.settings.hermes')}</h2>
			<p class="mb-4 text-sm text-text-muted">{t('admin.settings.hermesHint')}</p>
			<label class="flex items-center gap-3 text-sm text-text">
				<input type="checkbox" class="checkbox" checked={hermesEnabled} onchange={onHermesChange} disabled={action.isBusy} />
				<span>
					{t('admin.hermesKillSwitch')}
					<span class="ml-1 text-xs text-text-muted">
						{t(hermesEnabled ? 'common.enabled' : 'common.disabled')}
					</span>
				</span>
			</label>
		</section>
	{/if}
{/if}

<Modal open={userOpen} title={t('admin.users.new')} onClose={() => (userOpen = false)}>
	<form id="user-form" class="space-y-4" onsubmit={createUser} novalidate>
		<div>
			<label class="label" for="u-email">{t('common.email')} *</label>
			<input id="u-email" type="email" class="input" bind:value={userForm.email} required />
			{#if userErrors.email}<p class="text-xs text-danger">{userErrors.email}</p>{/if}
		</div>
		<div>
			<label class="label" for="u-password">{t('admin.users.password')} *</label>
			<input id="u-password" type="password" class="input" bind:value={userForm.password} minlength="8" required />
			<p class="text-xs text-text-muted">{t('admin.users.passwordHint')}</p>
			{#if userErrors.password}<p class="text-xs text-danger">{userErrors.password}</p>{/if}
		</div>
		<div>
			<label class="label" for="u-display">{t('admin.users.displayName')}</label>
			<input id="u-display" class="input" bind:value={userForm.display_name} />
			{#if userErrors.display_name}<p class="text-xs text-danger">{userErrors.display_name}</p>{/if}
		</div>
		<label class="flex items-center gap-2 text-sm text-text">
			<input type="checkbox" class="checkbox" bind:checked={userForm.is_admin} />
			{t('admin.users.isAdmin')}
		</label>
	</form>
	{#snippet footer()}
		<button type="button" class="btn btn-ghost" onclick={() => (userOpen = false)}>
			{t('common.cancel')}
		</button>
		<button type="submit" form="user-form" class="btn btn-primary" disabled={action.isBusy}>
			{t('admin.users.create')}
		</button>
	{/snippet}
</Modal>

<ConfirmDialog
	open={confirmUser !== null}
	title={confirmUser?.kind === 'deactivate' ? t('admin.users.deactivate') : t('common.role')}
	message={confirmUserMessage}
	confirmLabel={confirmUser?.kind === 'deactivate' ? t('admin.users.deactivate') : t('common.confirm')}
	danger
	onconfirm={applyUserChange}
	oncancel={() => (confirmUser = null)}
/>

<ConfirmDialog
	open={confirmRevoke !== null}
	title={t('settings.tokens.revoke')}
	message={t('settings.tokens.confirmRevoke')}
	confirmLabel={t('settings.tokens.revoke')}
	danger
	onconfirm={revokeToken}
	oncancel={() => (confirmRevoke = null)}
/>

<ConfirmDialog
	open={confirmHermesOff}
	title={t('admin.hermesKillSwitch')}
	message={t('admin.hermesKillSwitchConfirm')}
	confirmLabel={t('admin.jobs.disable')}
	danger
	onconfirm={() => void setHermes(false)}
	oncancel={() => (confirmHermesOff = false)}
/>
