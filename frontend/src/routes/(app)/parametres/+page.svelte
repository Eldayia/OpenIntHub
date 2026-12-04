<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { Check, Copy, KeyRound, Plus, ShieldCheck, X } from '@lucide/svelte';
	import type { PageProps } from './$types';
	import { api } from '#lib/api/endpoints';
	import { ApiError } from '#lib/api/client';
	import type { TokenCreated, TokenRead, TotpSetupResponse } from '#lib/api/types';
	import { i18n, intlLocale, LOCALES, t, type Locale } from '#lib/i18n/index.svelte';
	import { theme, type Theme } from '#lib/stores/theme.svelte';
	import { toast } from '#lib/stores/toast.svelte';
	import { useAction } from '#lib/utils/action.svelte';
	import { formatDate, relativeTime } from '#lib/utils/format';
	import { TOKEN_SCOPES, tokenScopeKey } from '#lib/utils/status';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import DetailField from '#lib/components/DetailField.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import FilterSelect from '#lib/components/FilterSelect.svelte';
	import Modal from '#lib/components/Modal.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';

	let { data }: PageProps = $props();

	const action = useAction();
	const locale = $derived(intlLocale());

	/* --------------------------------------------------------- appearance */
	const themeOptions = $derived([
		{ value: 'system', label: t('settings.theme.system') },
		{ value: 'light', label: t('settings.theme.light') },
		{ value: 'dark', label: t('settings.theme.dark') }
	]);

	/* ----------------------------------------------------------- security */
	let passwordForm = $state({ current: '', new_password: '', confirm: '' });
	let passwordErrors = $state<Record<string, string>>({});

	function changePassword(event: SubmitEvent) {
		event.preventDefault();
		passwordErrors = {};
		if (passwordForm.new_password.length < 8) {
			passwordErrors = { new_password: t('settings.password.tooShort') };
			return;
		}
		if (passwordForm.new_password !== passwordForm.confirm) {
			passwordErrors = { confirm: t('settings.password.mismatch') };
			return;
		}
		void action.run('password', async () => {
			try {
				await api.auth.changePassword(passwordForm.current, passwordForm.new_password);
			} catch (error) {
				if (error instanceof ApiError && error.status === 422) {
					passwordErrors = error.fieldErrors;
					return;
				}
				throw error;
			}
			passwordForm = { current: '', new_password: '', confirm: '' };
			toast.success(t('settings.password.changed'));
			await refreshAll();
		});
	}

	/* --------------------------------------------------------------- TOTP */
	let totpSetup = $state<TotpSetupResponse | null>(null);
	let totpSetupOpen = $state(false);
	let totpCode = $state('');
	let totpErrors = $state<Record<string, string>>({});

	let totpDisableOpen = $state(false);
	let totpDisableForm = $state({ password: '', code: '' });
	let totpDisableErrors = $state<Record<string, string>>({});

	let copiedKey = $state<string | null>(null);

	async function copyValue(key: string, value: string) {
		try {
			await navigator.clipboard.writeText(value);
			copiedKey = key;
			toast.success(t('common.copied'));
			setTimeout(() => {
				if (copiedKey === key) copiedKey = null;
			}, 2000);
		} catch {
			toast.error(t('common.copyFailed'));
		}
	}

	function startTotpSetup() {
		totpCode = '';
		totpErrors = {};
		void action.run('totp-setup', async () => {
			try {
				totpSetup = await api.auth.totpSetup();
			} catch (error) {
				if (error instanceof ApiError && error.status === 409) {
					// Enabled from elsewhere since the page was loaded.
					await refreshAll();
					return;
				}
				throw error;
			}
			totpSetupOpen = true;
		});
	}

	function confirmTotp(event: SubmitEvent) {
		event.preventDefault();
		totpErrors = {};
		const code = totpCode.replace(/\s+/g, '');
		if (!/^\d{6}$/.test(code)) {
			totpErrors = { code: t('common.required') };
			return;
		}
		void action.run('totp-confirm', async () => {
			try {
				await api.auth.totpConfirm(code);
			} catch (error) {
				if (error instanceof ApiError) {
					if (error.status === 409) {
						// Enabled from elsewhere since the page was loaded.
						totpSetupOpen = false;
						await refreshAll();
						return;
					}
					if (error.status === 400) {
						totpErrors = { code: t('error.default') };
						return;
					}
					if (error.status === 422) {
						totpErrors = error.fieldErrors;
						return;
					}
				}
				throw error;
			}
			totpSetupOpen = false;
			totpSetup = null;
			totpCode = '';
			toast.success(t('settings.totp.enabledToast'));
			await refreshAll();
		});
	}

	function disableTotp() {
		totpDisableErrors = {};
		const code = totpDisableForm.code.replace(/\s+/g, '');
		if (!totpDisableForm.password) {
			totpDisableErrors = { password: t('common.required') };
			return;
		}
		if (!/^\d{6}$/.test(code)) {
			totpDisableErrors = { code: t('common.required') };
			return;
		}
		void action.run('totp-disable', async () => {
			try {
				await api.auth.totpDisable(totpDisableForm.password, code);
			} catch (error) {
				if (error instanceof ApiError) {
					if (error.status === 400) {
						totpDisableErrors = { code: t('error.default') };
						return;
					}
					if (error.status === 422) {
						totpDisableErrors = error.fieldErrors;
						return;
					}
				}
				throw error;
			}
			totpDisableOpen = false;
			totpDisableForm = { password: '', code: '' };
			toast.success(t('settings.totp.disabledToast'));
			await refreshAll();
		});
	}

	/* ------------------------------------------------------------- tokens */
	const tokens = $derived(data.tokens.data ?? []);
	const tokensForbidden = $derived(
		data.tokens.error instanceof ApiError && data.tokens.error.status === 403
	);

	let tokenCreateOpen = $state(false);
	let tokenForm = $state({ name: '', scopes: new Set<string>(), expires_at: '' });
	let tokenErrors = $state<Record<string, string>>({});
	let createdToken = $state<TokenCreated | null>(null);
	let confirmRevoke = $state<TokenRead | null>(null);

	function openTokenCreate() {
		tokenForm = { name: '', scopes: new Set<string>(), expires_at: '' };
		tokenErrors = {};
		tokenCreateOpen = true;
	}

	function toggleScope(scope: string, event: Event) {
		const checked = (event.currentTarget as HTMLInputElement).checked;
		if (checked) tokenForm.scopes.add(scope);
		else tokenForm.scopes.delete(scope);
	}

	function createToken(event: SubmitEvent) {
		event.preventDefault();
		tokenErrors = {};
		const name = tokenForm.name.trim();
		const scopes = [...tokenForm.scopes];
		if (!name) {
			tokenErrors = { name: t('common.nameRequired') };
			return;
		}
		if (scopes.length === 0) {
			tokenErrors = { scopes: t('settings.tokens.scopesRequired') };
			return;
		}
		const payload: { name: string; scopes: string[]; expires_at?: string } = { name, scopes };
		if (tokenForm.expires_at) {
			payload.expires_at = new Date(`${tokenForm.expires_at}T00:00:00`).toISOString();
		}
		void action.run('token-create', async () => {
			let created: TokenCreated;
			try {
				created = await api.tokens.create(payload);
			} catch (error) {
				if (error instanceof ApiError && error.status === 422) {
					tokenErrors = error.fieldErrors;
					return;
				}
				throw error;
			}
			tokenCreateOpen = false;
			createdToken = created;
			toast.success(t('settings.tokens.created'));
			await refreshAll();
		});
	}

	function revokeToken() {
		const token = confirmRevoke;
		if (!token) return;
		void action.run(`revoke:${token.id}`, async () => {
			await api.tokens.revoke(token.id);
			confirmRevoke = null;
			toast.success(t('settings.tokens.revokedToast'));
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
</script>

<svelte:head>
	<title>{t('settings.title')} - {t('app.name')}</title>
</svelte:head>

<PageHeader title={t('settings.title')} subtitle={t('settings.subtitle')} />

{#if data.user.data}
	{@const user = data.user.data}
	<div class="grid gap-4 lg:grid-cols-2">
		<section class="card p-5" aria-labelledby="settings-profile-title">
			<h2 id="settings-profile-title" class="mb-4 text-base font-semibold text-text">
				{t('settings.section.profile')}
			</h2>
			<div class="space-y-3">
				<DetailField label={t('settings.profile.email')} value={user.email} />
				<DetailField label={t('settings.profile.username')} value={user.username || '-'} />
				<DetailField label={t('admin.users.displayName')} value={user.display_name || '-'} />
				<DetailField
					label={t('settings.profile.role')}
					value={t(user.is_admin ? 'common.admin' : 'common.member')}
				/>
				<DetailField label={t('settings.profile.memberSince')} value={formatDate(user.created_at, locale)} />
				<DetailField
					label={t('settings.profile.lastLogin')}
					value={user.last_login_at ? relativeTime(user.last_login_at, locale) : t('common.noneYet')}
				/>
			</div>
		</section>

		<section class="card p-5" aria-labelledby="settings-prefs-title">
			<h2 id="settings-prefs-title" class="mb-4 text-base font-semibold text-text">
				{t('settings.section.preferences')}
			</h2>
			<div class="grid gap-4 sm:grid-cols-2">
				<FilterSelect
					label={t('settings.theme')}
					value={theme.value}
					options={themeOptions}
					onchange={(value) => theme.set(value as Theme)}
				/>
				<FilterSelect
					label={t('settings.language')}
					value={i18n.locale}
					options={LOCALES}
					onchange={(value) => i18n.set(value as Locale)}
				/>
			</div>
		</section>
	</div>

	<section class="card p-5" aria-labelledby="settings-security-title">
		<h2 id="settings-security-title" class="mb-4 text-base font-semibold text-text">
			{t('settings.section.security')}
		</h2>
		<div class="grid gap-6 lg:grid-cols-2">
			<form id="password-form" class="space-y-4" onsubmit={changePassword} novalidate>
				<h3 class="text-sm font-semibold text-text">{t('settings.section.password')}</h3>
				<div>
					<label class="label" for="pw-current">{t('settings.password.current')}</label>
					<input
						id="pw-current"
						type="password"
						class="input"
						bind:value={passwordForm.current}
						autocomplete="current-password"
						required
					/>
					{#if passwordErrors.current_password}
						<p class="text-xs text-danger">{passwordErrors.current_password}</p>
					{/if}
				</div>
				<div>
					<label class="label" for="pw-new">{t('settings.password.new')}</label>
					<input
						id="pw-new"
						type="password"
						class="input"
						bind:value={passwordForm.new_password}
						minlength="8"
						autocomplete="new-password"
						required
					/>
					{#if passwordErrors.new_password}
						<p class="text-xs text-danger">{passwordErrors.new_password}</p>
					{/if}
				</div>
				<div>
					<label class="label" for="pw-confirm">{t('settings.password.confirm')}</label>
					<input
						id="pw-confirm"
						type="password"
						class="input"
						bind:value={passwordForm.confirm}
						autocomplete="new-password"
						required
					/>
					{#if passwordErrors.confirm}
						<p class="text-xs text-danger">{passwordErrors.confirm}</p>
					{/if}
				</div>
				<button type="submit" class="btn btn-primary" disabled={action.isBusy}>
					{t('settings.password.change')}
				</button>
			</form>

			<div>
				<h3 class="text-sm font-semibold text-text">{t('settings.totp')}</h3>
				<div class="mt-2 flex items-center gap-2">
					<span class="chip {user.totp_enabled ? 'chip-success' : 'chip-muted'}">
						{t(user.totp_enabled ? 'settings.totp.enabled' : 'settings.totp.disabled')}
					</span>
					<ShieldCheck
						class="size-4 {user.totp_enabled ? 'text-success' : 'text-muted'}"
						aria-hidden="true"
					/>
				</div>
				<div class="mt-4">
					{#if user.totp_enabled}
						<button
							type="button"
							class="btn btn-ghost text-danger"
							onclick={() => {
								totpDisableForm = { password: '', code: '' };
								totpDisableErrors = {};
								totpDisableOpen = true;
							}}
							disabled={action.isBusy}
						>
							<X class="size-4" aria-hidden="true" />
							{t('settings.totp.disable')}
						</button>
					{:else}
						<button type="button" class="btn btn-primary" onclick={startTotpSetup} disabled={action.isBusy}>
							<KeyRound class="size-4" aria-hidden="true" />
							{t('settings.totp.enable')}
						</button>
					{/if}
				</div>
			</div>
		</div>
	</section>

	<section aria-labelledby="settings-tokens-title">
		<h2 id="settings-tokens-title" class="mb-4 text-base font-semibold text-text">
			{t('settings.section.tokens')}
		</h2>
		{#if data.tokens.error}
			{#if tokensForbidden}
				<EmptyState title={t('settings.tokens.adminOnly')} />
			{:else}
				<EmptyState title={t('error.apiDown')} />
			{/if}
		{:else}
			<div class="mb-4 flex justify-end">
				<button type="button" class="btn btn-primary" onclick={openTokenCreate} disabled={action.isBusy}>
					<Plus class="size-4" aria-hidden="true" />
					{t('settings.tokens.create')}
				</button>
			</div>
			{#if tokens.length === 0}
				<EmptyState title={t('settings.tokens.empty')} />
			{:else}
				<div class="card overflow-x-auto">
					<table class="w-full min-w-170">
						<thead>
							<tr>
								<th class="th">{t('settings.tokens.nameCol')}</th>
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
		{/if}
	</section>
{:else}
	<EmptyState title={t('error.default')} />
{/if}

<Modal open={totpSetupOpen} title={t('settings.totp.enable')} onClose={() => (totpSetupOpen = false)}>
	{#if totpSetup}
		{@const setup = totpSetup}
		<form id="totp-form" class="space-y-4" onsubmit={confirmTotp} novalidate>
			<p class="text-sm text-text-muted">{t('settings.totp.setupHint')}</p>
			<div>
				<p class="label mb-1">{t('settings.totp.secret')}</p>
				<p class="mb-2 text-xs text-text-muted">{t('settings.totp.manual')}</p>
				<div class="flex items-center gap-2">
					<code class="flex-1 rounded-md border border-border bg-surface-2 px-3 py-2 font-mono text-sm break-all text-text">
						{setup.secret}
					</code>
					<button
						type="button"
						class="btn btn-ghost btn-icon"
						onclick={() => copyValue('totp-secret', setup.secret)}
						aria-label={t('common.copy')}
						title={t('common.copy')}
					>
						{#if copiedKey === 'totp-secret'}
							<Check class="size-4 text-success" aria-hidden="true" />
						{:else}
							<Copy class="size-4" aria-hidden="true" />
						{/if}
					</button>
				</div>
				<p class="mt-2 text-xs">
					<a class="text-accent underline break-all" href={setup.otpauth_url}>
						{t('settings.totp.qr')}
					</a>
				</p>
			</div>
			<div>
				<label class="label" for="totp-code">{t('settings.totp.code')}</label>
				<input
					id="totp-code"
					class="input max-w-40 font-mono tracking-widest"
					inputmode="numeric"
					autocomplete="one-time-code"
					maxlength="6"
					bind:value={totpCode}
				/>
				{#if totpErrors.code}
					<p class="text-xs text-danger">{totpErrors.code}</p>
				{/if}
			</div>
		</form>
	{/if}
	{#snippet footer()}
		<button type="button" class="btn btn-ghost" onclick={() => (totpSetupOpen = false)}>
			{t('settings.totp.cancel')}
		</button>
		<button type="submit" form="totp-form" class="btn btn-primary" disabled={action.isBusy}>
			{t('settings.totp.confirm')}
		</button>
	{/snippet}
</Modal>

<ConfirmDialog
	open={totpDisableOpen}
	title={t('settings.totp.disable')}
	message={t('settings.totp.disableHint')}
	confirmLabel={t('settings.totp.disable')}
	danger
	onconfirm={disableTotp}
	oncancel={() => (totpDisableOpen = false)}
>
	{#snippet children()}
		<div class="space-y-3">
			<div>
				<label class="label" for="totp-disable-password">{t('settings.password.current')}</label>
				<input
					id="totp-disable-password"
					type="password"
					class="input"
					bind:value={totpDisableForm.password}
					autocomplete="current-password"
				/>
				{#if totpDisableErrors.password}
					<p class="text-xs text-danger">{totpDisableErrors.password}</p>
				{/if}
			</div>
			<div>
				<label class="label" for="totp-disable-code">{t('settings.totp.code')}</label>
				<input
					id="totp-disable-code"
					class="input max-w-40 font-mono tracking-widest"
					inputmode="numeric"
					maxlength="6"
					bind:value={totpDisableForm.code}
				/>
				{#if totpDisableErrors.code}
					<p class="text-xs text-danger">{totpDisableErrors.code}</p>
				{/if}
			</div>
		</div>
	{/snippet}
</ConfirmDialog>

<Modal open={tokenCreateOpen} title={t('settings.section.tokens')} onClose={() => (tokenCreateOpen = false)}>
	<form id="token-form" class="space-y-4" onsubmit={createToken} novalidate>
		<div>
			<label class="label" for="token-name">{t('settings.tokens.name')}</label>
			<input id="token-name" class="input" bind:value={tokenForm.name} required />
			{#if tokenErrors.name}
				<p class="text-xs text-danger">{tokenErrors.name}</p>
			{/if}
		</div>
		<div>
			<p class="label mb-1">{t('settings.tokens.scopes')}</p>
			<div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
				{#each TOKEN_SCOPES as scope (scope)}
					<label class="flex items-center gap-2 text-sm text-text">
						<input
							type="checkbox"
							class="checkbox"
							checked={tokenForm.scopes.has(scope)}
							onchange={(event) => toggleScope(scope, event)}
						/>
						{t(tokenScopeKey(scope))}
					</label>
				{/each}
			</div>
			{#if tokenErrors.scopes}
				<p class="text-xs text-danger">{tokenErrors.scopes}</p>
			{/if}
		</div>
		<div>
			<label class="label" for="token-expiry">{t('settings.tokens.expiry')}</label>
			<input id="token-expiry" type="date" class="input" bind:value={tokenForm.expires_at} />
			<p class="text-xs text-text-muted">{t('settings.tokens.expiryHint')}</p>
			{#if tokenErrors.expires_at}
				<p class="text-xs text-danger">{tokenErrors.expires_at}</p>
			{/if}
		</div>
	</form>
	{#snippet footer()}
		<button type="button" class="btn btn-ghost" onclick={() => (tokenCreateOpen = false)}>
			{t('common.cancel')}
		</button>
		<button type="submit" form="token-form" class="btn btn-primary" disabled={action.isBusy}>
			{t('settings.tokens.create')}
		</button>
	{/snippet}
</Modal>

<Modal
	open={createdToken !== null}
	title={t('settings.tokens.created')}
	onClose={() => (createdToken = null)}
>
	{#if createdToken}
		{@const created = createdToken}
		<div class="rounded-md border border-warning/40 bg-warning/10 p-3 text-sm text-text">
			{t('settings.tokens.once')}
		</div>
		<div class="mt-3 flex items-center gap-2">
			<code class="flex-1 rounded-md border border-border bg-surface-2 px-3 py-2 font-mono text-sm break-all text-text">
				{created.token}
			</code>
			<button
				type="button"
				class="btn btn-ghost btn-icon"
				onclick={() => copyValue('token', created.token)}
				aria-label={t('settings.tokens.copy')}
				title={t('settings.tokens.copy')}
			>
				{#if copiedKey === 'token'}
					<Check class="size-4 text-success" aria-hidden="true" />
				{:else}
					<Copy class="size-4" aria-hidden="true" />
				{/if}
			</button>
		</div>
	{/if}
	{#snippet footer()}
		<button type="button" class="btn btn-primary" onclick={() => (createdToken = null)}>
			{t('common.close')}
		</button>
	{/snippet}
</Modal>

<ConfirmDialog
	open={confirmRevoke !== null}
	title={t('settings.tokens.revoke')}
	message={t('settings.tokens.confirmRevoke')}
	confirmLabel={t('settings.tokens.revoke')}
	danger
	onconfirm={revokeToken}
	oncancel={() => (confirmRevoke = null)}
/>
