const specInput = document.querySelector("#spec");
const caseList = document.querySelector("#case-list");
const emptyState = document.querySelector("#empty-state");
const generateDemoButton = document.querySelector("#generate-demo");
const generateAiButton = document.querySelector("#generate-ai");
const evaluateButton = document.querySelector("#evaluate");
const downloadButton = document.querySelector("#download");
const generationStatus = document.querySelector("#generation-status");
const sourceBanner = document.querySelector("#source-banner");
const evaluationNote = document.querySelector("#evaluation-note");
let activeCases = [];
let currentEvaluation = null;
let generationSource = "";

const requirementNames = {
  R1: "SAVE10 percentage discount",
  R2: "$50 minimum boundary",
  R3: "$20 discount cap",
  R4: "Unknown coupon is rejected",
  R5: "Zero subtotal is safe",
};

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function money(cents) {
  return "$" + (cents / 100).toFixed(2);
}

function centsFromInput(value) {
  const text = value.trim();
  if (!/^\d{1,8}(?:\.\d{1,2})?$/.test(text)) return null;
  const [whole, fraction = ""] = text.split(".");
  return Number(whole) * 100 + Number((fraction + "00").slice(0, 2));
}

function updateSpecCount() {
  document.querySelector("#spec-count").textContent =
    `${specInput.value.length.toLocaleString()} / 12,000`;
}

function showGenerationStatus(message, isError = false) {
  generationStatus.textContent = message;
  generationStatus.classList.toggle("error", isError);
}

function clearMetrics() {
  currentEvaluation = null;
  document.querySelector("#coverage-value").textContent = "—";
  document.querySelector("#mutation-value").textContent = "—";
  document.querySelector("#coverage-bar").style.width = "0";
  document.querySelector("#mutation-bar").style.width = "0";
  document.querySelector("#coverage-count").textContent = "Not evaluated";
  document.querySelector("#mutant-count").textContent = "Not evaluated";
  document.querySelector("#requirements-list").replaceChildren(
    node("p", "placeholder", "Evaluate the suite to measure coverage."),
  );
  document.querySelector("#mutants-list").replaceChildren(
    node("p", "placeholder", "Evaluate the suite to measure detected mutants."),
  );
  evaluationNote.textContent =
    "Inputs changed. Evaluate again to refresh the measured results.";
  for (const card of caseList.querySelectorAll(".case-card")) {
    const outcome = card.querySelector(".outcome");
    outcome.replaceChildren(node("span", "", "Re-evaluate to see results."));
  }
}

function renderCases() {
  caseList.replaceChildren();
  emptyState.hidden = activeCases.length > 0;
  document.querySelector("#case-count").textContent = activeCases.length;
  evaluateButton.disabled = activeCases.length === 0;
  downloadButton.disabled = activeCases.length === 0;
  activeCases.forEach((testCase, index) => {
    const card = node("article", "case-card");
    const top = node("div", "case-top");
    const titleWrap = node("div", "case-title-wrap");
    const titleLine = node("div", "case-title-line");
    titleLine.append(
      node("span", "case-number", String(index + 1).padStart(2, "0")),
      node("strong", "case-title", testCase.title),
      node("span", "requirement-tag", testCase.requirement_id),
    );
    titleWrap.append(titleLine);
    top.append(titleWrap);
    card.append(top, node("p", "case-journey", testCase.journey));

    const fields = node("div", "case-fields");
    const amountLabel = node("label", "", "SUBTOTAL · USD");
    const amountInput = node("input");
    amountInput.type = "number";
    amountInput.min = "0";
    amountInput.max = "100000";
    amountInput.step = "0.01";
    amountInput.inputMode = "decimal";
    amountInput.value = (testCase.subtotal_cents / 100).toFixed(2);
    amountInput.dataset.field = "subtotal";
    amountInput.dataset.index = index;
    amountLabel.append(amountInput);
    const couponLabel = node("label", "", "COUPON");
    const couponInput = node("input");
    couponInput.type = "text";
    couponInput.maxLength = 40;
    couponInput.autocomplete = "off";
    couponInput.value = testCase.coupon;
    couponInput.dataset.field = "coupon";
    couponInput.dataset.index = index;
    couponLabel.append(couponInput);
    const outcome = node("div", "outcome");
    fields.append(amountLabel, couponLabel, outcome);
    card.append(fields);
    caseList.append(card);
  });
  sourceBanner.hidden = activeCases.length === 0;
}

function getEditedCases() {
  const cards = [...caseList.querySelectorAll(".case-card")];
  return activeCases.map((testCase, index) => {
    const amount = centsFromInput(
      cards[index].querySelector('[data-field="subtotal"]').value,
    );
    const coupon = cards[index].querySelector('[data-field="coupon"]').value;
    if (amount === null || amount > 10_000_000) {
      throw new Error(`Case ${index + 1} needs a subtotal from $0.00 to $100,000.00 with at most two decimals.`);
    }
    return { ...testCase, subtotal_cents: amount, coupon };
  });
}

function showCaseOutcomes(results) {
  [...caseList.querySelectorAll(".case-card")].forEach((card, index) => {
    const result = results[index];
    const outcome = card.querySelector(".outcome");
    outcome.replaceChildren();
    const expected = node("span", "expected");
    expected.append(
      node("small", "", "EXPECTED · REFERENCE"),
      node(
        "strong",
        "",
        `${money(result.expected.total_cents)} total · −${money(result.expected.discount_cents)}`,
      ),
    );
    const actual = node("span", "actual");
    actual.append(
      node("small", "", "ACTUAL · BUILT-IN"),
      node(
        "strong",
        "",
        `${money(result.actual.total_cents)} total · −${money(result.actual.discount_cents)}`,
      ),
    );
    outcome.append(expected, actual);
  });
}

function renderChecks(evaluation) {
  const requirements = document.querySelector("#requirements-list");
  requirements.replaceChildren();
  for (const item of evaluation.requirements) {
    const row = node("div", "check-row");
    row.append(
      node("span", `check-icon${item.covered ? "" : " uncovered"}`, item.covered ? "✓" : "○"),
      node("span", "", `${item.id} · ${requirementNames[item.id]}`),
    );
    requirements.append(row);
  }
  const mutants = document.querySelector("#mutants-list");
  mutants.replaceChildren();
  for (const mutant of evaluation.mutants) {
    const row = node("div", "check-row");
    row.append(
      node("span", `check-icon${mutant.killed ? "" : " uncovered"}`, mutant.killed ? "✓" : "○"),
      node("span", "", `${mutant.killed ? "Detected" : "Survived"} · ${mutant.label}`),
    );
    mutants.append(row);
  }
}

async function postJson(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || `Request failed (${response.status}).`);
  return result;
}

async function generate(mode) {
  const spec = specInput.value.trim();
  if (!spec || spec.length > 12000) {
    showGenerationStatus("Enter a feature specification (1–12,000 characters).", true);
    return;
  }
  generateDemoButton.disabled = true;
  generateAiButton.disabled = true;
  showGenerationStatus(
    mode === "ai"
      ? "Waiting for Gemini. Free-tier requests can take up to 90 seconds…"
      : "Loading fixed offline examples…",
  );
  try {
    const result = await postJson("/api/generate", { mode, spec });
    activeCases = result.cases;
    generationSource = result.source;
    currentEvaluation = null;
    renderCases();
    sourceBanner.dataset.source = result.source;
    sourceBanner.replaceChildren(
      node("span", "source-dot"),
      node(
        "span",
        "",
        result.source === "offline_demo"
          ? "OFFLINE DEMO · Fixed illustrative suggestions; no AI request."
          : "AI-GENERATED SUGGESTIONS · Review before use; not verified until evaluated.",
      ),
    );
    document.querySelector("#suite-caption").textContent =
      result.source === "offline_demo"
        ? "Eight fixed scenarios · editable inputs · deterministic and offline."
        : "AI suggestions · editable inputs · review wording and assumptions before use.";
    evaluationNote.textContent =
      "Generated scenarios are suggestions. Evaluate the suite to measure outputs and quality.";
    showGenerationStatus(
      result.source === "offline_demo"
        ? "Offline demo loaded. These fixed examples require no AI or network call."
        : "Structured AI suggestions received. Expected results are measured separately.",
    );
    clearMetrics();
  } catch (error) {
    showGenerationStatus(error.message, true);
  } finally {
    generateDemoButton.disabled = false;
    generateAiButton.disabled = false;
  }
}

async function evaluateSuite() {
  let cases;
  try {
    cases = getEditedCases();
  } catch (error) {
    evaluationNote.textContent = error.message;
    return;
  }
  evaluateButton.disabled = true;
  evaluationNote.textContent = "Measuring reference outcomes, requirement probes, and toy mutants…";
  try {
    const result = await postJson("/api/evaluate", { cases });
    activeCases = cases;
    currentEvaluation = result;
    showCaseOutcomes(result.cases);
    document.querySelector("#coverage-value").textContent = `${result.coverage_percent}%`;
    document.querySelector("#mutation-value").textContent =
      `${result.mutants_killed}/${result.mutants_total}`;
    document.querySelector("#coverage-bar").style.width = `${result.coverage_percent}%`;
    document.querySelector("#mutation-bar").style.width = `${result.mutant_score_percent}%`;
    document.querySelector("#coverage-count").textContent =
      `${result.requirements.filter((item) => item.covered).length}/${result.requirements.length} covered`;
    document.querySelector("#mutant-count").textContent =
      `${result.mutants_killed}/${result.mutants_total} detected`;
    renderChecks(result);
    evaluationNote.textContent =
      "MEASURED · Expected values use the reference rules; actual values use the built-in model. Coverage and mutation score are computed from the current edited cases.";
  } catch (error) {
    evaluationNote.textContent = `Evaluation failed: ${error.message}`;
  } finally {
    evaluateButton.disabled = activeCases.length === 0;
  }
}

async function exportTests() {
  try {
    const result = await postJson("/api/export", { cases: getEditedCases() });
    const file = new Blob([result.code], { type: "text/x-python;charset=utf-8" });
    const url = URL.createObjectURL(file);
    const link = document.createElement("a");
    link.href = url;
    link.download = result.filename;
    link.click();
    URL.revokeObjectURL(url);
    evaluationNote.textContent =
      "Test file downloaded for human review. Edge Case Factory does not execute exported code.";
  } catch (error) {
    evaluationNote.textContent = `Export failed: ${error.message}`;
  }
}

function updateLiveResult() {
  const subtotal = centsFromInput(document.querySelector("#live-subtotal").value);
  const coupon = document.querySelector("#live-coupon").value;
  const message = document.querySelector("#live-message");
  if (subtotal === null || subtotal > 10_000_000 || coupon.length > 40) {
    message.textContent = "Enter a valid subtotal and coupon.";
    document.querySelector("#live-discount").textContent = "—";
    document.querySelector("#live-total").textContent = "—";
    return;
  }
  const normalized = coupon.trim().toUpperCase();
  const eligible = normalized === "SAVE10" && subtotal >= 5000;
  const discount = eligible ? Math.min(Math.floor((subtotal * 10 + 50) / 100), 2000) : 0;
  message.textContent = eligible
    ? "10% discount applied"
    : normalized === "SAVE10"
      ? "Minimum spend is $50.00"
      : normalized
        ? "Coupon not recognized"
        : "Enter a coupon code";
  document.querySelector("#live-discount").textContent = `−${money(discount)}`;
  document.querySelector("#live-total").textContent = money(subtotal - discount);
}

generateDemoButton.addEventListener("click", () => generate("demo"));
generateAiButton.addEventListener("click", () => generate("ai"));
evaluateButton.addEventListener("click", evaluateSuite);
downloadButton.addEventListener("click", exportTests);
specInput.addEventListener("input", updateSpecCount);
caseList.addEventListener("input", (event) => {
  if (event.target.matches("[data-field]")) clearMetrics();
});
document.querySelector("#live-subtotal").addEventListener("input", updateLiveResult);
document.querySelector("#live-coupon").addEventListener("input", updateLiveResult);

async function initialize() {
  updateSpecCount();
  updateLiveResult();
  try {
    const response = await fetch("/api/status");
    const status = await response.json();
    generateAiButton.title = status.ai_configured
      ? `Optional server-configured Gemini AI (${status.model})`
      : "Set GEMINI_API_KEY in the server environment to enable Gemini generation.";
  } catch {
    generateAiButton.title = "Optional Gemini generation requires server-side configuration.";
  }
  await generate("demo");
}

initialize();
