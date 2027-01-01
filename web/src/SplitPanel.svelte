<script lang="ts">
	import { clock, STEMS, type Split } from './api';

	type Props = { split: Split; open: boolean; ondelete: (id: string) => Promise<void> };
	let { split, open, ondelete }: Props = $props();

	// Opened by the page when the split is new, and by the person after that.
	// svelte-ignore state_referenced_locally
	let shown = $state(open);
	let asking = $state(false);
	let deleting = $state(false);

	const made = $derived(
		new Date(split.created).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }),
	);

	async function remove() {
		deleting = true;
		await ondelete(split.id);
		deleting = false;
		asking = false;
	}
</script>

<li>
	<div class="row">
		<button class="name" aria-expanded={shown} onclick={() => (shown = !shown)}>{split.name}</button>
		<span class="facts">{clock(split.seconds)} · {made}</span>
		{#if !asking}
			<button onclick={() => (asking = true)} aria-label={`Delete ${split.name}`}>Delete</button>
		{/if}
	</div>

	{#if asking}
		<div class="ask" role="group" aria-label="Confirm deleting">
			<p>Delete these four stems? This cannot be undone. Your original song is not touched.</p>
			<button class="danger" disabled={deleting} onclick={remove}>Delete stems</button>
			<button disabled={deleting} onclick={() => (asking = false)}>Keep</button>
		</div>
	{/if}

	{#if shown}
		<dl>
			{#each STEMS as stem (stem)}
				<dt>{stem}</dt>
				<dd>
					<audio controls preload="metadata" src={split.stems[stem]} aria-label={`${stem}, ${split.name}`}></audio>
				</dd>
			{/each}
		</dl>
	{/if}
</li>

<style>
	li {
		padding: 0.6rem 0;
		border-top: 1px solid var(--ledger-raised);
	}

	.row,
	.ask {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.5rem 1rem;
	}

	.name {
		flex: 1 1 12rem;
		min-width: 0;
		padding: 0;
		border: 0;
		color: var(--ledger-text);
		font-size: 0.875rem;
		text-align: left;
		overflow-wrap: anywhere;
	}

	.facts,
	dt {
		font-family: var(--font-mono);
		font-size: 0.75rem;
		color: var(--ledger-secondary);
	}

	.ask p {
		flex: 1 1 16rem;
		margin: 0;
		font-size: 0.875rem;
		color: var(--ledger-secondary);
	}

	.danger {
		border-color: var(--ledger-red);
		color: var(--ledger-red);
	}

	dl {
		display: grid;
		grid-template-columns: 4rem minmax(0, 1fr);
		gap: 0.5rem 1rem;
		align-items: center;
		margin: 0.6rem 0 0.3rem;
	}

	dd {
		margin: 0;
	}

	audio {
		display: block;
		width: 100%;
		height: 2.75rem;
	}

	@media (max-width: 39.99rem) {
		.row {
			row-gap: 0;
		}

		.name {
			flex-basis: 100%;
		}

		.facts {
			flex: 1;
		}
	}
</style>
