"use strict";

const form = document.querySelector("#search-form");
const demo = document.querySelector("#demo");
const queryFile = document.querySelector("#query-file");
const libraryFile = document.querySelector("#library-file");
const precursor = document.querySelector("#precursor");
const peakField = document.querySelector("#peaks");
const count = document.querySelector("#peak-count");
const submit = document.querySelector("#submit");
const errorBox = document.querySelector("#error");
const resultSource = document.querySelector("#result-source");
const resultMessage = document.querySelector("#result-message");
const resultTable = document.querySelector("#result-table");
const candidates = document.querySelector("#candidates");
const canvas = document.querySelector("#spectrum");
const ctx = canvas.getContext("2d");
const peakHelp = document.querySelector("#empty-spectrum");
const numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 });

function setLibraryMode() {
  const mode = form.elements.library.value;
  document.querySelector("#custom-library").hidden = mode !== "custom";
  document.querySelector("#library-details").hidden = mode !== "demo";
  libraryFile.required = mode === "custom";
}

function showError(message = "") {
  errorBox.textContent = message;
  errorBox.hidden = message.length === 0;
}

function parsePeaks() {
  return peakField.value.trim().split(/\r?\n/).filter((line) => line.trim()).map((line, index) => {
    const fields = line.trim().split(/(?:\s*,\s*|\s+)/);
    const [mz, intensity] = fields.map(Number);
    if (fields.length !== 2 || !fields.every(Boolean) || !Number.isFinite(mz) || mz <= 0 ||
        !Number.isFinite(intensity) || intensity <= 0) {
      throw new Error(`Line ${index + 1} needs a positive m/z and intensity.`);
    }
    return [mz, intensity];
  });
}

function renderSpectrum() {
  let peaks = [];
  try {
    peaks = parsePeaks();
  } catch {
    peakHelp.textContent = "Fix any incomplete peak rows to refresh the preview.";
  }
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  ctx.setTransform(scale, 0, 0, scale, 0, 0);

  const left = 53;
  const right = width - 19;
  const top = 22;
  const bottom = height - 42;
  if (right <= left) return;
  ctx.font = "11px system-ui";
  ctx.textBaseline = "middle";
  ctx.strokeStyle = "#d6e1da";
  ctx.fillStyle = "#4d6462";
  ctx.lineWidth = 1;

  for (const percentage of [0, 25, 50, 75, 100]) {
    const y = bottom - (bottom - top) * percentage / 100;
    ctx.beginPath();
    ctx.moveTo(left, y);
    ctx.lineTo(right, y);
    ctx.stroke();
    ctx.textAlign = "right";
    ctx.fillText(`${percentage}%`, left - 7, y);
  }

  count.textContent = peaks.length ? `${peaks.length} peaks` : "No peaks";
  canvas.setAttribute("aria-label", peaks.length ? `Query spectrum with ${peaks.length} fragment peaks` : "No valid query peaks");
  peakHelp.hidden = peaks.length > 0;
  if (!peaks.length) {
    if (!peakField.value.trim()) peakHelp.textContent = "Enter fragment peaks to preview the spectrum.";
    return;
  }

  let minMz = Infinity;
  let maxMz = 0;
  let maxIntensity = 0;
  for (const [mz, intensity] of peaks) {
    minMz = Math.min(minMz, mz);
    maxMz = Math.max(maxMz, mz);
    maxIntensity = Math.max(maxIntensity, intensity);
  }
  const padding = Math.max(Math.min((maxMz - minMz) * 0.03, minMz), Math.min(minMz * 0.01, 0.01));
  const start = minMz - padding;
  const end = maxMz + padding;
  ctx.strokeStyle = "#107267";
  ctx.lineWidth = 2;
  ctx.beginPath();
  for (const [mz, intensity] of peaks) {
    const x = left + (mz - start) / (end - start) * (right - left);
    const y = bottom - (intensity / maxIntensity) * (bottom - top);
    ctx.moveTo(x, bottom);
    ctx.lineTo(x, y);
  }
  ctx.stroke();
  ctx.textAlign = "left";
  ctx.fillText(numberFormat.format(start), left, bottom + 14);
  ctx.textAlign = "right";
  ctx.fillText(numberFormat.format(end), right, bottom + 14);
  ctx.textAlign = "center";
  ctx.fillText("Fragment m/z", (left + right) / 2, bottom + 28);
}

async function readJSON(file, label) {
  if (!file) throw new Error(`Choose a ${label} JSON file.`);
  if (file.size > 16 * 1024 * 1024) throw new Error(`The ${label} file must be 16 MiB or smaller.`);
  try {
    const content = (await file.text()).replace(/^\uFEFF/, "");
    return JSON.parse(content);
  } catch {
    throw new Error(`The ${label} file must be valid JSON.`);
  }
}

function setQuery(query) {
  if (!query || !Number.isFinite(query.precursor_mz) || query.precursor_mz <= 0 ||
      !Array.isArray(query.peaks) || !query.peaks.length || !query.peaks.every(
        (pair) => Array.isArray(pair) && pair.length === 2 && pair.every(
          (value) => Number.isFinite(value) && value > 0,
        ),
      )) {
    throw new Error("A spectrum needs a positive precursor_mz and an array of positive [m/z, intensity] pairs.");
  }
  precursor.value = query.precursor_mz;
  peakField.value = query.peaks.map((pair) => pair.join(", ")).join("\n");
  renderSpectrum();
}

async function getJSON(url, options) {
  const response = await fetch(url, options);
  let data;
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok) throw new Error(data.error || `The server returned status ${response.status}.`);
  return data;
}

function resetResults(message = "Run a search to see the candidates that match your precursor mass.") {
  resultMessage.textContent = message;
  resultSource.hidden = true;
  resultTable.hidden = true;
  candidates.replaceChildren();
}

function addTextCell(row, value) {
  const cell = row.insertCell();
  cell.textContent = value;
}

function showResults(data, libraryMode) {
  const total = data.mass_window_matches;
  const shown = data.candidates.length;
  resultSource.textContent = data.example || libraryMode === "demo" ? "Demo library" :
    libraryMode === "server" ? "Server library" : "Uploaded library";
  resultSource.hidden = false;
  resultMessage.textContent = shown ?
    `${shown} shown of ${total} entries in the precursor window · ${data.library_size} library entries` :
    `No candidates matched the search window across ${data.library_size} library entries.`;
  const fragment = document.createDocumentFragment();
  data.candidates.forEach((item, index) => {
    const row = document.createElement("tr");
    addTextCell(row, index + 1);
    const structure = row.insertCell();
    const title = document.createElement("strong");
    title.textContent = item.name || item.id;
    const smiles = document.createElement("code");
    smiles.textContent = item.smiles || "";
    structure.append(title, smiles);
    addTextCell(row, numberFormat.format(item.score));
    addTextCell(row, `${numberFormat.format(item.mass_error_ppm)} ppm`);
    addTextCell(row, item.matched_peaks);
    fragment.appendChild(row);
  });
  candidates.replaceChildren(fragment);
  resultTable.hidden = shown === 0;
}

let busy = false;
function setBusy(next) {
  busy = next;
  demo.disabled = next;
  submit.disabled = next;
}

demo.addEventListener("click", async () => {
  setBusy(true);
  showError();
  resetResults("Loading the example spectrum…");
  try {
    const data = await getJSON("/api/demo");
    setQuery(data.query);
    form.elements.library.value = "demo";
    setLibraryMode();
    resetResults("Example loaded. Select Rank candidates to search.");
  } catch (error) {
    showError(error.message);
    resetResults();
  } finally {
    setBusy(false);
  }
});

queryFile.addEventListener("change", async () => {
  showError();
  if (!queryFile.files[0]) return;
  try {
    setQuery(await readJSON(queryFile.files[0], "spectrum"));
    resetResults("Spectrum uploaded. Select Rank candidates to search.");
  } catch (error) {
    showError(error.message);
  } finally {
    queryFile.value = "";
  }
});

form.addEventListener("change", (event) => {
  if (event.target.name === "library") setLibraryMode();
  if (event.target !== queryFile && !busy) resetResults();
});
peakField.addEventListener("input", () => {
  renderSpectrum();
  if (!busy) resetResults();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  showError();
  resetResults("Searching the reference library…");
  setBusy(true);
  try {
    const peaks = parsePeaks();
    if (!peaks.length) throw new Error("Enter at least one fragment peak.");
    const payload = {
      query: { precursor_mz: Number(precursor.value), peaks },
      mass_tolerance_ppm: Number(document.querySelector("#mass-tolerance").value),
      fragment_tolerance_da: Number(document.querySelector("#fragment-tolerance").value),
    };
    const libraryMode = form.elements.library.value;
    if (libraryMode === "demo") payload.use_demo_library = true;
    if (libraryMode === "custom") {
      payload.library = await readJSON(libraryFile.files[0], "library");
      if (!Array.isArray(payload.library) || !payload.library.length) {
        throw new Error("The library JSON must contain a non-empty array of reference entries.");
      }
    }
    const data = await getJSON("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    showResults(data, libraryMode);
  } catch (error) {
    showError(error.message);
    resetResults();
  } finally {
    setBusy(false);
  }
});

setLibraryMode();
renderSpectrum();
new ResizeObserver(renderSpectrum).observe(canvas);
getJSON("/api/health").then((data) => {
  if (data.example === false) document.querySelector("#server-library").hidden = false;
}).catch(() => {
  // Demo and upload remain available with an older server that lacks the health route.
});
