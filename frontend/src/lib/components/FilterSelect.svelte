<script lang="ts">
	import { ChevronDown } from '@lucide/svelte';

	let {
		label,
		value,
		options,
		onchange,
		id = `select-${Math.random().toString(36).slice(2, 9)}`,
		class: className = '',
		disabled = false
	}: {
		label: string;
		value: string;
		options: { value: string; label: string }[];
		onchange: (value: string) => void;
		id?: string;
		class?: string;
		disabled?: boolean;
	} = $props();
</script>

<div class={className}>
	<label for={id} class="label">{label}</label>
	<div class="relative">
		<select
			{id}
			class="select"
			{value}
			{disabled}
			onchange={(event) => onchange(event.currentTarget.value)}
		>
			{#each options as option (option.value)}
				<option value={option.value}>{option.label}</option>
			{/each}
		</select>
		<ChevronDown
			class="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-text-muted"
			aria-hidden="true"
		/>
	</div>
</div>
