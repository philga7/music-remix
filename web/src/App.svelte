<script lang="ts">
	const steps = [
		{ name: 'Library', text: 'Add songs you own from this computer.' },
		{ name: 'Remix', text: 'Split a song into stems and lay a disco or house groove under it.' },
		{ name: 'Mix', text: 'Blend tracks into a beat-matched set.' },
	];
</script>

<div class="page">
	<header>
		<h1>music-remix</h1>
		<p class="status">This computer only</p>
	</header>

	<main>
		<h2>Nothing to play yet</h2>
		<p class="intro">The foundation is in place. These parts come next.</p>

		<section class="panel" aria-labelledby="planned">
			<h3 id="planned">Planned</h3>
			<ul>
				{#each steps as step (step.name)}
					<li>
						<span class="name">{step.name}</span>
						<span class="text">{step.text}</span>
					</li>
				{/each}
			</ul>
		</section>
	</main>
</div>

<style>
	.page {
		padding: 1.25rem 1.5rem 3rem;
	}

	header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 1rem;
		min-height: 2rem;
		padding-bottom: 0.9rem;
		border-bottom: 1px solid var(--ledger-line);
	}

	h1,
	.status {
		margin: 0;
		font-family: var(--font-mono);
	}

	h1 {
		font-size: 0.8125rem;
		font-weight: 600;
	}

	.status {
		font-size: 0.75rem;
		color: var(--ledger-secondary);
	}

	main {
		max-width: 44rem;
	}

	h2 {
		margin: 1.5rem 0 0;
		font-size: 1.25rem;
		font-weight: 600;
		letter-spacing: -0.01em;
	}

	.intro {
		margin: 0.4rem 0 1.1rem;
		color: var(--ledger-secondary);
	}

	.panel {
		padding: 0.9rem 1rem 0.3rem;
		background: var(--ledger-panel);
		border: 1px solid var(--ledger-line);
		border-radius: var(--radius-xl);
	}

	h3 {
		margin: 0 0 0.6rem;
		font-family: var(--font-mono);
		font-size: 0.7rem;
		font-weight: 400;
		letter-spacing: 0.08em;
		color: var(--ledger-muted);
	}

	ul {
		margin: 0;
		padding: 0;
		list-style: none;
	}

	li {
		display: grid;
		grid-template-columns: 6rem minmax(0, 1fr);
		gap: 0.2rem 1rem;
		align-items: baseline;
		padding: 0.6rem 0;
		border-top: 1px solid var(--ledger-raised);
	}

	.name {
		font-family: var(--font-mono);
		font-size: 0.8125rem;
	}

	.text {
		font-size: 0.875rem;
		color: var(--ledger-secondary);
	}

	@media (max-width: 39.99rem) {
		.page {
			padding: 1rem 0.9rem 2.5rem;
		}

		li {
			grid-template-columns: minmax(0, 1fr);
		}
	}
</style>
