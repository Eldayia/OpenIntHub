<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { asset } from '$app/paths';
	import { LoaderCircle, LogIn, ShieldCheck } from '@lucide/svelte';
	import { auth } from '#lib/stores/auth.svelte';
	import { ApiError } from '#lib/api/client';
	import { errorText } from '#lib/utils/errors';
	import { t } from '#lib/i18n/index.svelte';
	import { toast } from '#lib/stores/toast.svelte';

	let email = $state('');
	let password = $state('');
	let totp = $state('');
	let submitting = $state(false);
	let needsTotp = $state(false);
	let error = $state<string | null>(null);

	/** Same-origin path only: never redirect off-site. */
	const redirectTo = $derived.by(() => {
		const raw = page.url.searchParams.get('redirectTo');
		return raw && raw.startsWith('/') && !raw.startsWith('//') ? raw : '/';
	});

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		if (submitting) return;
		submitting = true;
		error = null;
		const result = await auth.login(email, password, needsTotp ? totp.trim() : undefined);
		submitting = false;
		if (result.ok) {
			toast.success(t('login.success'));
			await goto(redirectTo);
			return;
		}
		if (result.reason === 'totp_required') {
			needsTotp = true;
			totp = '';
			error = t('login.totpRequired');
			return;
		}
		const api = result.error instanceof ApiError ? result.error : null;
		if (api?.status === 401) {
			error = needsTotp ? t('login.invalidCode') : t('login.error401');
		} else if (api?.status === 429) {
			error = t('login.error429');
		} else {
			error = errorText(result.error, { withDetail: false });
			toast.error(t('login.failed'), { detail: api?.detail });
		}
	}
</script>

<svelte:head>
	<title>{t('login.title')} - {t('app.name')}</title>
</svelte:head>

<main class="flex min-h-dvh items-center justify-center p-6">
	<form
		class="card w-full max-w-md p-8"
		onsubmit={submit}
		aria-labelledby="login-title"
		novalidate
	>
		<div class="flex flex-col items-center gap-3 text-center">
			<img src={asset('favicon.svg')} alt="" width="48" height="48" class="size-12" />
			<div>
				<h1 id="login-title" class="text-2xl font-bold text-text">{t('login.title')}</h1>
				<p class="mt-1 text-sm text-text-muted">{t('login.subtitle')}</p>
			</div>
		</div>

		{#if error}
			<div class="alert alert-danger mt-6" role="alert">{error}</div>
		{/if}

		{#if needsTotp}
			<div class="alert alert-info mt-6">
				<ShieldCheck class="size-4 shrink-0" aria-hidden="true" />
				<p class="text-xs">{t('login.totpHint')}</p>
			</div>
		{/if}

		<div class="mt-6 space-y-4">
			<div>
				<label class="label" for="email">{t('login.email')}</label>
				<input
					id="email"
					type="email"
					class="input"
					bind:value={email}
					autocomplete="username"
					required
					disabled={needsTotp}
				/>
			</div>
			<div>
				<label class="label" for="password">{t('login.password')}</label>
				<input
					id="password"
					type="password"
					class="input"
					bind:value={password}
					autocomplete="current-password"
					required
					disabled={needsTotp}
				/>
			</div>
			{#if needsTotp}
				<div>
					<label class="label" for="totp">{t('login.totp')}</label>
					<input
						id="totp"
						type="text"
						class="input font-mono tracking-[0.5em] text-center"
						bind:value={totp}
						inputmode="numeric"
						autocomplete="one-time-code"
						pattern="[0-9]{6}"
						maxlength="6"
						required
					/>
				</div>
			{/if}
		</div>

		<button type="submit" class="btn btn-primary mt-6 w-full" disabled={submitting}>
			{#if submitting}
				<LoaderCircle class="size-4 animate-spin" aria-hidden="true" />
				{t('login.submitting')}
			{:else}
				<LogIn class="size-4" aria-hidden="true" />
				{t('login.submit')}
			{/if}
		</button>

		<p class="mt-6 text-center text-xs text-text-muted">{t('login.privateApp')}</p>
	</form>
</main>
