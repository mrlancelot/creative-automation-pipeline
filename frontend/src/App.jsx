import { useState } from "react";

import "./App.css";
import { uploadCampaign, ideate, generate } from "@/api";

// Single-page wizard: landing -> upload -> ideation -> results. No router (ponytail).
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

	return (
		<div className="app">
			<h1>Creative Automation Pipeline</h1>
			{error && <p className="error">⚠ {error}</p>}

			{step === "landing" && (
				<div className="card">
					<p>
						Turn one campaign brief into localized social ad creatives across 1:1,
						9:16 and 16:9 — Gemini ideates, you approve, the pipeline renders.
					</p>
					<button onClick={() => setStep("upload")}>Start a campaign</button>
				</div>
			)}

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
						const res = await run("Generating creatives…", () =>
							generate(campaignId, ideation)
						);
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

function Upload({ onSubmit, busy }) {
	const [brief, setBrief] = useState(null);
	const [assets, setAssets] = useState([]);
	const [logo, setLogo] = useState(null);
	return (
		<div className="card">
			<h2>1 · Upload brief</h2>
			<label>
				Campaign brief (JSON or YAML)*
				<input type="file" accept=".json,.yaml,.yml" onChange={(e) => setBrief(e.target.files[0])} />
			</label>
			<label>
				Product images (optional — reused if filename matches a product)
				<input type="file" multiple accept="image/*" onChange={(e) => setAssets([...e.target.files])} />
			</label>
			<label>
				Logo (optional)
				<input type="file" accept="image/*" onChange={(e) => setLogo(e.target.files[0])} />
			</label>
			<button disabled={!brief || busy} onClick={() => onSubmit(brief, assets, logo)}>
				{busy || "Upload & ideate"}
			</button>
		</div>
	);
}

function Ideation({ ideation, setIdeation, onConfirm, busy }) {
	const edit = (pi, field, value) => {
		const next = structuredClone(ideation);
		next.products[pi][field] = value;
		setIdeation(next);
	};
	const editCopy = (pi, ci, value) => {
		const next = structuredClone(ideation);
		next.products[pi].messages[ci].headline = value;
		setIdeation(next);
	};
	return (
		<div className="card">
			<h2>2 · Review ideation</h2>
			{ideation.products.map((p, pi) => (
				<div key={pi} className="idea">
					<strong>{p.product}</strong>
					<label>
						Image prompt
						<textarea value={p.image_prompt} rows={2} onChange={(e) => edit(pi, "image_prompt", e.target.value)} />
					</label>
					{p.messages.map((c, ci) => (
						<label key={ci}>
							Headline ({c.locale})
							<input value={c.headline} onChange={(e) => editCopy(pi, ci, e.target.value)} />
						</label>
					))}
					<em>{p.rationale}</em>
				</div>
			))}
			<button disabled={busy} onClick={onConfirm}>{busy || "Confirm & generate"}</button>
		</div>
	);
}

function Results({ result, onRestart }) {
	const r = result.report;
	const byProduct = {};
	for (const c of result.creatives) (byProduct[c.product] ??= []).push(c);
	return (
		<div className="card">
			<h2>3 · Results</h2>
			<p className="report">
				{r.creatives} creatives · {r.products_generated} product(s) generated ·
				{r.products_reused} reused · brand fails: {r.brand_fail} · legal fails: {r.legal_fail} ·
				est. cost ${r.est_cost_usd}
			</p>
			{Object.entries(byProduct).map(([product, creatives]) => (
				<div key={product}>
					<h3>{product}</h3>
					<div className="gallery">
						{creatives.map((c, i) => (
							<figure key={i}>
								<img src={c.image_path} alt={`${product} ${c.aspect_ratio} ${c.locale}`} />
								<figcaption>
									{c.aspect_ratio} · {c.locale} {c.brand_pass ? "✅" : "⚠️brand"} {c.legal_pass ? "" : "🚫legal"}
								</figcaption>
							</figure>
						))}
					</div>
				</div>
			))}
			<button onClick={onRestart}>New campaign</button>
		</div>
	);
}

export default App;
