(function installCapture() {
  if (window.qcDatasetCapture) return;

  const questionSelector = '[data-e2e="question-item"]';
  const commentSelector = '[data-e2e="belt-comment-card"]';
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const visible = (element) => !!element && element.getClientRects().length > 0;

  async function waitFor(predicate, label, timeout = 15000) {
    const started = Date.now();
    while (!predicate()) {
      if (Date.now() - started > timeout) throw new Error(label);
      await pause(250);
    }
  }

  async function prepareComments(card) {
    const tabs = [...card.querySelectorAll('[role="tab"]')];
    const commentsTab = tabs.find((el) => /^Comentários\b/i.test(el.textContent.trim()));
    if (!commentsTab) throw new Error("Aba de comentários não encontrada nesta questão.");
    const count = Number((commentsTab.textContent.match(/\d+/g) || []).at(-1) || 5);
    const expected = Math.min(5, count);
    if (commentsTab.getAttribute("aria-selected") !== "true") commentsTab.click();
    if (!expected) return;
    await waitFor(() => [...card.querySelectorAll(commentSelector)].some(visible), "Os comentários não abriram.");

    const mostLiked = [...card.querySelectorAll('[role="tab"]')]
      .find((el) => el.textContent.trim().toLocaleLowerCase("pt-BR") === "mais curtidos");
    if (mostLiked && mostLiked.getAttribute("aria-selected") !== "true") mostLiked.click();

    while ([...card.querySelectorAll(commentSelector)].filter(visible).length < expected) {
      const more = [...card.querySelectorAll("button")].find((el) =>
        visible(el) && /^(ver|mostrar|carregar) mais comentários(?:\s*\(\d+\))?$/i.test(el.textContent.trim()));
      if (!more) break;
      more.click();
      await waitFor(() => [...card.querySelectorAll(commentSelector)].filter(visible).length >= expected,
        "Não foi possível carregar os comentários visíveis.", 10000);
    }
    await waitFor(() => [...card.querySelectorAll(commentSelector)].filter(visible).length >= expected,
      "A página não carregou os cinco comentários solicitados.");
    await pause(600);
  }

  async function preserveImage(image) {
    if (!image.complete || image.naturalWidth < 1) {
      await waitFor(() => image.complete && image.naturalWidth > 0, "Uma imagem da questão não carregou.");
    }
    const src = image.currentSrc || image.src;
    if (src.startsWith("data:")) return src;
    const response = await fetch(src, { credentials: "same-origin" });
    if (!response.ok) throw new Error("Não consegui preservar uma imagem; capture a página novamente.");
    const blob = await response.blob();
    if (blob.size > 20 * 1024 * 1024 || !blob.type.startsWith("image/")) {
      throw new Error("Uma imagem excedeu 20 MiB ou não é um formato reconhecido.");
    }
    return await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error("Falha ao converter uma imagem para o HTML."));
      reader.readAsDataURL(blob);
    });
  }

  async function capture() {
    const cards = [...document.querySelectorAll(questionSelector)];
    if (!cards.length) return { error: "Não encontrei questões renderizadas nesta página." };
    const output = [];
    for (const card of cards) {
      await prepareComments(card);
      const clone = card.cloneNode(true);
      const sourceImages = [...card.querySelectorAll("img")];
      const targetImages = [...clone.querySelectorAll("img")];
      for (let i = 0; i < targetImages.length; i += 1) {
        const target = targetImages[i];
        if (!target.closest(".print-question-statement,.print-question-card-content > .print-block.mb-4,.print-question-associated-text,[data-e2e='question-alternative']")) {
          target.remove();
          continue;
        }
        const source = sourceImages[i];
        if (!source) throw new Error("Não foi possível identificar uma imagem da questão.");
        target.setAttribute("src", await preserveImage(source));
        target.removeAttribute("srcset");
        target.removeAttribute("data-src");
      }
      clone.querySelectorAll("script,iframe,input,textarea,[contenteditable='true']").forEach((el) => el.remove());
      clone.querySelectorAll("*").forEach((el) => [...el.attributes].forEach((attr) => {
        if (attr.name.toLowerCase().startsWith("on")) el.removeAttribute(attr.name);
      }));
      output.push(clone.outerHTML);
    }
    return { count: output.length, html: `<!doctype html><html lang="pt-BR"><meta charset="utf-8"><body>${output.join("\n")}</body></html>` };
  }

  window.qcDatasetCapture = { capture };
})();
