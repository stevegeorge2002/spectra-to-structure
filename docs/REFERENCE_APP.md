# Spectra to Structure reference search

The local app accepts tandem mass spectra for small-molecule identification and ranks records from a reference library. Each result includes the reference name, SMILES, signed precursor error, fragment cosine similarity, and match count.

## Run locally

Use Python 3.10 or later. The app and the synthetic demo use the standard library.

```bash
python src/reference_app.py
```

Open [the local app](http://127.0.0.1:8000) and choose **Load example**. The bundled synthetic peaks illustrate reference search. For experimental spectra, choose a library with compatible ion mode and adduct, and enter the measured precursor m/z and fragments. Use `--port 8001` if port 8000 is in use.

## Use your own spectra

- A **query** JSON object has `precursor_mz` and `peaks`. Each peak pair contains fragment m/z and intensity.
- A **library** JSON file is an array of records with unique `id` values plus `name`, `smiles`, `precursor_mz`, and `peaks`. Load it in the browser or configure a default library at startup.
- To **convert MSP**, use the command below. The importer accepts records with Name, explicit SMILES, PrecursorMZ and Num Peaks, and one m/z and intensity pair per line. Supply missing molecular metadata before conversion.
- The app accepts up to 250 peaks per spectrum and 2,000 reference records per search. Keep each JSON request under 16 MiB.

```bash
python src/import_msp.py library.msp library.json
python src/reference_app.py --library library.json
```

The browser sends `POST /api/search` with a `query` object and an optional `library` array. Omit `library` to use the server's default. Optional parameters are `mass_tolerance_ppm` (20), `fragment_tolerance_da` (0.02), and `limit` (10). `GET /api/health` reports the default library size and demo status. `GET /api/demo` returns both synthetic fixtures.

## Prepare a GenAI reranking prompt

After a search returns candidates, choose **Prepare AI reranking prompt** to format the observed peaks, arithmetic precursor-to-fragment mass differences, and retrieved candidate evidence into a prompt. Review it in the app and copy it only if you choose to use an external model. `POST /api/rerank-prompt` accepts the same payload as `/api/search`, reruns the same deterministic search, and returns the prompt and number of included candidates.

Prompt preparation remains available without credentials and never contacts a model. An optional OpenAI-compatible Chat Completions adapter can be enabled by setting all three server environment variables before starting the app:

- `SPECTRA_LLM_BASE_URL`: the trusted provider's HTTPS base URL (for example, an endpoint ending in `/v1`). Plain HTTP is accepted only for `localhost`, `127.0.0.1`, or `::1`.
- `SPECTRA_LLM_MODEL`: the model name.
- `SPECTRA_LLM_API_KEY`: your provider key. Keep it in the server environment; never put it in a browser request or commit it to source control.

With the adapter configured, `GET /api/model/status` reports only whether model reranking is enabled and the configured model name. To call the model, send the same search payload to `POST /api/model/rerank` with `"consent_to_model": true`. The route reruns deterministic search and sends the spectrum and retrieved-candidate evidence prompt to the configured endpoint only after that explicit action. Do not send sensitive spectra or candidate data unless you trust the configured endpoint. Requests without consent are rejected. The adapter does not follow redirects, uses a finite timeout and bounded response, and validates that the model returns exactly one bounded-score ranking per retrieved candidate. `/api/search` remains deterministic and unchanged; a model ranking is optional and cannot change its results.

Any model output remains an unverified hypothesis; similarity scores are not probabilities, and expert review plus validated experimental evidence are still required. This adapter does not establish a validated identification or replace the reference-library baseline.

## Scoring and evaluation

The baseline filters records by precursor mass. It pairs fragment peaks within the mass tolerance in descending normalized intensity product, using each peak at most once. The sum of these products is the cosine similarity. Mass errors are signed as reference minus query. In-window records with zero similarity appear last. Multiple reference spectra for one structure can appear as separate rows. Library coverage and compatibility constrain what the app can identify. Similarity values are uncalibrated.

The app implements a reference-library search baseline. The [capstone write-up](FINAL_WRITEUP.md) covers the historical public CASMI pipeline with neural ranking, fragment checks, and later stages. [App evaluation](APP_EVALUATION.md) documents the separate tests of the app baseline.
