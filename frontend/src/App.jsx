import { useState } from "react";

import { uploadCampaign, ideate, generate } from "@/api";

// Single-page wizard: landing -> upload -> ideation -> results. No router (ponytail).
const STEPS = ["Upload", "Ideation", "Results"];

function App() {
	const [step, setStep] = useState("landing");
	const [busy, setBusy] = useState("");
	const [error, setError] = useState("");
	const [campaignId, setCampaignId] = useState(null);
	const [ideation, setIdeation] = useState(null);
	const [result, setResult] = useState(null);

	const run = async (label, fn) => {
		setError("");
		setBusy(label);
		try {
			return await fn();
		} catch (e) {
			setError(e.message);
		} finally {
			setBusy("");
		}
	};

	const stepIndex = { upload: 0, ideation: 1, results: 2 }[step];

	return (
		<div className="mx-auto max-w-5xl px-4 py-8">
			<header className="mb-8 flex flex-col items-center gap-4">
				<h1 className="flex items-center gap-2 text-2xl font-extrabold tracking-tight">
					<span className="flex h-8 w-8 items-center justify-center rounded-md bg-adobe text-sm font-black text-white">
						A
					</span>
					Creative Automation Pipeline
				</h1>
				{stepIndex !== undefined && <Stepper current={stepIndex} />}
			</header>

			{error && (
				<p className="mx-auto mb-5 max-w-2xl rounded-lg bg-red-50 px-4 py-2 text-center text-sm font-semibold text-red-700">
					⚠ {error}
				</p>
			)}

			{step === "landing" && <Landing onStart={() => setStep("upload")} />}

			{step === "upload" && (
				<Upload
					busy={busy}
					onSubmit={async (brief, assets, logo) => {
						const up = await run("Uploading…", () => uploadCampaign(brief, assets, logo));
						if (!up) return;
						setCampaignId(up.id);
						const idea = await run("Ideating with Gemini…", () => ideate(up.id));
						if (!idea) return;
						setIdeation(idea);
						setStep("ideation");
					}}
				/>
			)}

			{step === "ideation" && (
				<Ideation
					ideation={ideation}
					setIdeation={setIdeation}
					busy={busy}
					onConfirm={async () => {
						const res = await run("Generating creatives…", () => generate(campaignId, ideation));
						if (!res) return;
						setResult(res);
						setStep("results");
					}}
				/>
			)}

			{step === "results" && <Results result={result} onRestart={() => setStep("landing")} />}
		</div>
	);
}

function Stepper({ current }) {
	return (
		<ol className="flex items-center gap-2 text-sm">
			{STEPS.map((label, i) => (
				<li key={label} className="flex items-center gap-2">
					<span
						className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold ${
							i <= current ? "bg-adobe text-white" : "bg-neutral-200 text-neutral-500"
						}`}
					>
						{i + 1}
					</span>
					<span className={i <= current ? "font-semibold" : "text-neutral-400"}>{label}</span>
					{i < STEPS.length - 1 && <span className="mx-1 h-px w-8 bg-neutral-300" />}
				</li>
			))}
		</ol>
	);
}

function Landing({ onStart }) {
	return (
		<div className="card mx-auto max-w-2xl text-center">
			<h2 className="text-xl font-bold">Turn one brief into a full set of localized social ads</h2>
			<p className="mx-auto mt-3 max-w-xl text-neutral-600">
				Upload a campaign brief and Gemini drafts per-product image concepts, copy, and three grid
				layouts. Pick a layout, approve, and the pipeline renders creatives across 1:1, 9:16 and 16:9
				— in every locale.
			</p>
			<button className="btn-primary mt-6" onClick={onStart}>
				Start a campaign →
			</button>
		</div>
	);
}

function Upload({ onSubmit, busy }) {
	const [brief, setBrief] = useState(null);
	const [assets, setAssets] = useState([]);
	const [logo, setLogo] = useState(null);
	return (
		<div className="card mx-auto flex max-w-2xl flex-col gap-5">
			<h2 className="text-lg font-bold">Upload brief</h2>

			<label className="field">
				<span className="flex items-center gap-2">
					Campaign brief <span className="badge bg-red-100 text-adobe">required · JSON / YAML</span>
				</span>
				<input type="file" accept=".json,.yaml,.yml" onChange={(e) => setBrief(e.target.files[0])} />
				{brief && <span className="text-xs font-medium text-green-700">✓ {brief.name}</span>}
			</label>

			<label className="field">
				<span className="flex items-center gap-2">
					Product images <span className="badge bg-neutral-100 text-neutral-500">optional · reused if filename matches</span>
				</span>
				<input type="file" multiple accept="image/*" onChange={(e) => setAssets([...e.target.files])} />
				{assets.length > 0 && <span className="text-xs font-medium text-green-700">✓ {assets.length} image(s)</span>}
			</label>

			<label className="field">
				<span className="flex items-center gap-2">
					Logo <span className="badge bg-neutral-100 text-neutral-500">optional</span>
				</span>
				<input type="file" accept="image/*" onChange={(e) => setLogo(e.target.files[0])} />
				{logo && <span className="text-xs font-medium text-green-700">✓ {logo.name}</span>}
			</label>

			<button className="btn-primary self-start" disabled={!brief || busy} onClick={() => onSubmit(brief, assets, logo)}>
				{busy && <span className="spinner" />}
				{busy || "Upload & ideate"}
			</button>
		</div>
	);
}

const CELL_STYLE = {
	logo: "bg-yellow-300 text-yellow-900",
	headline: "bg-adobe text-white",
	product: "bg-neutral-300 text-neutral-700",
	cta: "bg-blue-500 text-white",
};

function LayoutPreview({ cells }) {
	return (
		<div className="grid aspect-square grid-cols-3 grid-rows-3 gap-0.5 rounded-md bg-neutral-100 p-1">
			{cells.map((c, i) => (
				<div
					key={i}
					className={`flex items-center justify-center rounded-sm text-[0.55rem] font-bold uppercase ${
						CELL_STYLE[c.kind] || "bg-neutral-200"
					}`}
					style={{
						gridColumn: `${c.col + 1} / span ${c.colspan || 1}`,
						gridRow: `${c.row + 1} / span ${c.rowspan || 1}`,
					}}
				>
					{c.kind}
				</div>
			))}
		</div>
	);
}

function Ideation({ ideation, setIdeation, onConfirm, busy }) {
	const edit = (pi, field, value) => {
		const next = structuredClone(ideation);
		next.products[pi][field] = value;
		setIdeation(next);
	};
	const editCopy = (pi, ci, field, value) => {
		const next = structuredClone(ideation);
		next.products[pi].messages[ci][field] = value;
		setIdeation(next);
	};
	return (
		<div className="mx-auto flex max-w-3xl flex-col gap-5">
			<div className="card">
				<h2 className="text-lg font-bold">Review ideation</h2>
				<p className="mt-1 text-sm text-neutral-600">
					Gemini drafted 3 grid layouts per product. Pick one — it guides the hero image and sets where
					the logo, headline and CTA land. Copy is editable.
				</p>
			</div>

			{ideation.products.map((p, pi) => (
				<div key={pi} className="card flex flex-col gap-4">
					<strong className="text-base">{p.product}</strong>

					<div className="grid grid-cols-3 gap-3">
						{(p.layouts || []).map((l, li) => {
							const active = p.selected_layout === li;
							return (
								<button
									key={li}
									type="button"
									onClick={() => edit(pi, "selected_layout", li)}
									className={`flex flex-col gap-2 rounded-xl border-2 p-2 text-left transition ${
										active ? "border-adobe bg-red-50" : "border-neutral-200 hover:border-neutral-300"
									}`}
								>
									<LayoutPreview cells={l.cells || []} />
									<span className="text-xs font-semibold text-neutral-700">{l.label}</span>
								</button>
							);
						})}
					</div>

					<label className="field">
						Image prompt
						<textarea rows={2} value={p.image_prompt} onChange={(e) => edit(pi, "image_prompt", e.target.value)} />
					</label>

					<div className="grid gap-3 sm:grid-cols-2">
						{p.messages.map((c, ci) => (
							<div key={ci} className="flex flex-col gap-2 rounded-lg bg-neutral-50 p-3">
								<span className="text-xs font-bold uppercase text-neutral-500">{c.locale}</span>
								<label className="field">
									Headline
									<input value={c.headline} onChange={(e) => editCopy(pi, ci, "headline", e.target.value)} />
								</label>
								<label className="field">
									CTA
									<input value={c.cta || ""} onChange={(e) => editCopy(pi, ci, "cta", e.target.value)} />
								</label>
							</div>
						))}
					</div>

					<em className="text-sm text-neutral-500">{p.rationale}</em>
				</div>
			))}

			<button className="btn-primary self-center" disabled={busy} onClick={onConfirm}>
				{busy && <span className="spinner" />}
				{busy || "Confirm & generate"}
			</button>
		</div>
	);
}

function Results({ result, onRestart }) {
	const r = result.report;
	const byProduct = {};
	for (const c of result.creatives) (byProduct[c.product] ??= []).push(c);
	return (
		<div className="flex flex-col gap-6">
			<div className="card flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
				<span className="text-lg font-bold text-adobe">{r.creatives} creatives</span>
				<Stat label="generated" value={r.products_generated} />
				<Stat label="reused" value={r.products_reused} />
				<Stat label="brand fails" value={r.brand_fail} />
				<Stat label="legal fails" value={r.legal_fail} />
				<Stat label="est. cost" value={`$${r.est_cost_usd}`} />
				<button className="btn-ghost ml-auto" onClick={onRestart}>
					New campaign
				</button>
			</div>

			{Object.entries(byProduct).map(([product, creatives]) => (
				<div key={product} className="card">
					<h3 className="mb-4 text-base font-bold">{product}</h3>
					<div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4">
						{creatives.map((c, i) => (
							<a
								key={i}
								href={c.image_path}
								target="_blank"
								rel="noreferrer"
								className="group overflow-hidden rounded-xl border border-neutral-200 bg-neutral-50"
							>
								<img
									src={c.image_path}
									alt={`${product} ${c.aspect_ratio} ${c.locale}`}
									className="aspect-square w-full bg-neutral-100 object-contain transition group-hover:scale-[1.02]"
								/>
								<div className="flex items-center justify-between px-2 py-1.5 text-xs">
									<span className="font-semibold">
										{c.aspect_ratio} · {c.locale}
									</span>
									<span>
										{c.brand_pass ? "✅" : "⚠️"} {c.legal_pass ? "" : "🚫"}
									</span>
								</div>
							</a>
						))}
					</div>
				</div>
			))}
		</div>
	);
}

function Stat({ label, value }) {
	return (
		<span className="flex items-baseline gap-1">
			<span className="font-bold">{value}</span>
			<span className="text-neutral-500">{label}</span>
		</span>
	);
}

export default App;
