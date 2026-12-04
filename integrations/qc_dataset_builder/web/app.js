const main = document.querySelector("#main");
const statsBox = document.querySelector("#bank-stats");
const state = { questions: [], index: 0, startedAt: 0, fsrs: false, sessionId: crypto.randomUUID() };
const $ = (selector, root = document) => root.querySelector(selector);

async function api(path, body) {
  const response = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Erro ${response.status}`);
  return data;
}

async function loadStats() {
  try {
    const data = await api("/api/stats");
    state.fsrs = data.fsrs_available;
    statsBox.textContent = `${data.bank.questions} questoes · ${data.study.attempts} tentativas · ${data.study.due_now} revisoes vencidas`;
  } catch (error) { statsBox.textContent = error.message; }
}

function filtersFromUrl() {
  const params = new URLSearchParams(location.search);
  for (const id of ["board", "discipline", "topic", "mode", "limit"]) {
    const element = document.getElementById(id);
    if (params.has(id)) element.value = params.get(id);
  }
}

function filtersToUrl() {
  const params = new URLSearchParams();
  for (const id of ["board", "discipline", "topic", "mode", "limit"]) {
    const value = document.getElementById(id).value.trim();
    if (value) params.set(id, value);
  }
  history.replaceState(null, "", `/?${params.toString()}`);
}

async function loadQuestions() {
  filtersToUrl();
  const params = new URLSearchParams();
  for (const id of ["board", "discipline", "topic", "mode", "limit"]) {
    const value = document.getElementById(id).value.trim();
    if (value) params.set(id, value);
  }
  main.replaceChildren(message("Carregando seu banco local...", "empty-state"));
  try {
    const data = await api(`/api/questions?${params}`);
    state.questions = data.questions;
    state.index = 0;
    if (!state.questions.length) return renderEmpty();
    renderQuestion();
  } catch (error) { main.replaceChildren(message(error.message, "error")); }
}

function message(text, className) {
  const node = document.createElement("div"); node.className = className; node.textContent = text; return node;
}

function renderEmpty() {
  const section = document.createElement("section"); section.className = "empty-queue";
  const title = document.createElement("h2"); title.textContent = "Fila concluida";
  const copy = document.createElement("p"); copy.textContent = "Nao ha mais questoes para esses filtros. Altere a fila ou os filtros para continuar.";
  section.append(title, copy); main.replaceChildren(section);
}

function renderQuestion() {
  const q = state.questions[state.index]; state.startedAt = performance.now();
  const head = document.createElement("div"); head.className = "session-head";
  const heading = document.createElement("div");
  const kicker = document.createElement("div"); kicker.className = "kicker"; kicker.textContent = q.discipline || "Questao";
  const title = document.createElement("h2"); title.textContent = q.board || "Banco local";
  const progress = document.createElement("div"); progress.className = "progress"; progress.textContent = `${state.index + 1} / ${state.questions.length}`;
  heading.append(kicker, title); head.append(heading, progress);
  const bar = document.createElement("div"); bar.className = "progress-track";
  const fill = document.createElement("span"); fill.style.width = `${((state.index + 1) / state.questions.length) * 100}%`; bar.append(fill);
  const card = document.createElement("article"); card.className = "question-card";
  const metadata = document.createElement("div"); metadata.className = "metadata";
  for (const value of [q.question_id, q.year, ...(q.topics || [])].filter(Boolean)) {
    const pill = document.createElement("span"); pill.className = "pill"; pill.textContent = String(value); metadata.append(pill);
  }
  card.append(metadata);
  if (q.associated_text) { const passage = document.createElement("div"); passage.className = "associated"; passage.textContent = q.associated_text; card.append(passage); }
  const statement = document.createElement("div"); statement.className = "statement"; statement.textContent = q.statement; card.append(statement);
  for (const image of q.images || []) { const img = document.createElement("img"); img.className = "question-image"; img.src = image.url; img.alt = image.alt; img.loading = "lazy"; card.append(img); }
  const choices = document.createElement("div"); choices.className = "choices";
  for (const option of q.alternatives) {
    const label = document.createElement("label"); label.className = "choice";
    const input = document.createElement("input"); input.type = "radio"; input.name = "answer"; input.value = option.label;
    const text = document.createElement("span"); text.textContent = `${option.label}) ${option.text}`;
    label.append(input, text); choices.append(label);
  }
  card.append(choices);
  const controls = document.createElement("div"); controls.className = "study-controls";
  const confidence = selectControl("Confianca", "confidence", [["", "Sem registro"], ["1", "1 · Baixa"], ["2", "2"], ["3", "3"], ["4", "4"], ["5", "5 · Alta"]]);
  controls.append(confidence);
  controls.append(selectControl("Motivo do erro", "error-type", [["", "Sem registro"], ["knowledge", "Conteudo"], ["attention", "Atencao"], ["interpretation", "Interpretacao"], ["time", "Tempo"], ["guess", "Chute"], ["other", "Outro"]]));
  if (state.fsrs && document.getElementById("mode").value === "due") {
    controls.append(selectControl("Lembranca", "rating", [["", "Sem agenda"], ["1", "Again · Esqueci"], ["2", "Hard · Dificil"], ["3", "Good · Lembrei"], ["4", "Easy · Facil"]]));
  }
  const checkButton = document.createElement("button"); checkButton.className = "button button-primary"; checkButton.textContent = "Conferir resposta";
  controls.append(checkButton); card.append(controls);
  const result = document.createElement("div"); result.id = "result"; result.hidden = true; card.append(result);
  const next = document.createElement("div"); next.className = "next-row"; next.hidden = true;
  const nextButton = document.createElement("button"); nextButton.className = "button button-dark"; nextButton.textContent = "Proxima questao →";
  nextButton.addEventListener("click", () => { state.index += 1; state.index < state.questions.length ? renderQuestion() : renderEmpty(); loadStats(); });
  next.append(nextButton); card.append(next);
  checkButton.addEventListener("click", async () => {
    const answer = $("input[name='answer']:checked", card)?.value;
    if (!answer) { showError(result, "Marque uma alternativa para continuar."); return; }
    checkButton.disabled = true;
    const common = { question_id: q.question_id, selected_answer: answer };
    let checked;
    try { checked = await api("/api/check", common); }
    catch (error) { showError(result, error.message); checkButton.disabled = false; return; }
    let selfAssessed;
    if (checked.official_answer) {
      selfAssessed = null;
      showOutcome(result, answer === checked.official_answer, "Gabarito oficial", checked.official_answer);
    } else {
      showOutcome(result, null, checked.community_answer ? "Evidencia comunitaria (nao oficial)" : "Sem gabarito registrado", checked.community_answer || "Nao ha resposta registrada para esta questao.");
      const grade = document.createElement("div"); grade.className = "self-grade";
      for (const [value, text] of [["true", "Minha resposta estava certa"], ["false", "Minha resposta estava errada"], ["", "Nao consigo avaliar"]]) {
        const button = document.createElement("button"); button.textContent = text;
        button.addEventListener("click", () => { selfAssessed = value === "" ? null : value === "true"; grade.remove(); finalize(answer, selfAssessed, checked); });
        grade.append(button);
      }
      result.append(grade);
      appendComments(result, checked.comments);
      result.hidden = false; checkButton.hidden = true; return;
    }
    await finalize(answer, selfAssessed, checked);

    async function finalize(selected, assessment, evidence) {
      const ratingRaw = $("#rating", card)?.value || "";
      const wrong = evidence.official_answer ? selected !== evidence.official_answer : assessment === false;
      try {
        const saved = await api("/api/attempt", {
          ...common, self_assessed: assessment, confidence: confidence.value ? Number(confidence.value) : null,
          duration_seconds: Math.max(0, Math.round((performance.now() - state.startedAt) / 1000)),
          srs_rating: ratingRaw ? Number(ratingRaw) : null,
          error_type: wrong ? (document.getElementById("error-type").value || null) : null,
          session_id: state.sessionId
        });
        if (saved.due_at) { const due = document.createElement("p"); due.textContent = `Proxima revisao: ${saved.due_at} UTC`; result.append(due); }
        if (evidence.official_answer) appendComments(result, saved.comments);
        controls.hidden = true; next.hidden = false; result.hidden = false; loadStats();
      } catch (error) { showError(result, error.message); checkButton.disabled = false; }
    }
  });
  main.replaceChildren(head, bar, card);
}

function selectControl(labelText, id, options) {
  const label = document.createElement("label"); label.textContent = labelText;
  const select = document.createElement("select"); select.id = id;
  for (const [value, text] of options) { const option = document.createElement("option"); option.value = value; option.textContent = text; select.append(option); }
  label.append(select); return label;
}

function showOutcome(node, correct, label, answer) {
  node.replaceChildren(); node.className = `result${correct === false ? " wrong" : ""}`;
  const title = document.createElement("h3"); title.textContent = correct === true ? "Resposta correta" : correct === false ? "Resposta incorreta" : label;
  const text = document.createElement("div"); text.textContent = `${label}: ${answer}`;
  node.append(title, text); node.hidden = false;
}

function appendComments(node, comments) {
  if (!comments?.length) return;
  const details = document.createElement("details"); details.className = "comments";
  const summary = document.createElement("summary"); summary.textContent = `Ver comentarios salvos (${comments.length})`; details.append(summary);
  for (const comment of comments) { const item = document.createElement("div"); item.className = "comment"; item.textContent = `#${comment.rank || "-"} · ${comment.votes ?? "?"} votos\n${comment.text}`; details.append(item); }
  node.append(details);
}

function showError(node, text) { node.hidden = false; node.className = "error"; node.textContent = text; }

document.querySelector("#start").addEventListener("click", loadQuestions);
document.querySelector("#start-empty").addEventListener("click", loadQuestions);
filtersFromUrl(); loadStats();
