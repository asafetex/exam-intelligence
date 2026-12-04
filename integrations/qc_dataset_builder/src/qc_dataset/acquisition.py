"""Public PDF acquisition workflows; QConcursos content capture is permission-gated."""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from urllib.request import urlopen

from .runtime import atomic_text, file_hash

QUESTION_SELECTOR = '[data-e2e="question-item"]'
COMMENT_SELECTOR = '[data-e2e="belt-comment-card"]'
ACCESS_CHALLENGE_TEXT = re.compile(
    r"captcha|verify you are human|confirm you are human|unusual traffic|security check|"
    r"checking your browser|access denied|complete the security check|verifica[cç][aã]o de seguran[cç]a",
    re.I,
)


def access_challenge(driver) -> str | None:
    """Identify access challenges and stop; never attempt to solve or evade them."""
    try:
        title = driver.title or ""
        url = driver.current_url or ""
        body = driver.find_element("tag name", "body").text[:12000]
        if ACCESS_CHALLENGE_TEXT.search(f"{title}\n{url}\n{body}"):
            return "CAPTCHA/verificação humana ou desafio de acesso"
        frames = driver.find_elements("css selector", "iframe[src], [class*='captcha'], [id*='captcha'], .cf-turnstile")
        for frame in frames:
            marker = " ".join((frame.get_attribute("src") or "", frame.get_attribute("class") or "",
                               frame.get_attribute("id") or ""))
            if re.search(r"captcha|recaptcha|hcaptcha|turnstile|challenge", marker, re.I):
                return "CAPTCHA/verificação humana ou desafio de acesso"
    except Exception:
        return None
    return None


def validate_url(url: str) -> str:
    parsed = urlparse(url)
    if (parsed.scheme != "https" or parsed.hostname not in {"www.qconcursos.com", "qconcursos.com"}
            or parsed.username or parsed.password or parsed.port not in {None, 443}):
        raise ValueError("Use uma URL HTTPS do QConcursos, sem credenciais.")
    return url


def page_url(url: str, number: int) -> str:
    parsed = urlparse(validate_url(url))
    query = [(key, val) for key, val in parse_qsl(parsed.query, keep_blank_values=True) if key != "page"]
    return urlunparse(parsed._replace(query=urlencode(query + [("page", str(number))]), fragment=""))


def create_browser(profile: str | Path):
    try:
        from selenium import webdriver
    except ImportError as exc:
        raise RuntimeError("Instale a aquisição opcional: python -m pip install -r requirements-browser.txt") from exc
    options = webdriver.ChromeOptions()
    options.add_argument(f"--user-data-dir={Path(profile).resolve()}")
    options.add_argument("--start-maximized")
    bundled_driver = (Path(__file__).resolve().parents[2] / "data" / "tools" /
                      "chromedriver" / "chromedriver-win64" / "chromedriver.exe")
    if bundled_driver.is_file():
        from selenium.webdriver.chrome.service import Service
        driver = webdriver.Chrome(service=Service(str(bundled_driver)), options=options)
    else:
        driver = webdriver.Chrome(options=options)
    driver.set_page_load_timeout(60)
    driver.set_script_timeout(45)
    return driver


def open_session(profile, url):
    parsed = urlparse(url)
    if (parsed.scheme != "https" or parsed.hostname not in {
            "www.qconcursos.com", "qconcursos.com", "www.vunesp.com.br"}
            or parsed.username or parsed.password or parsed.port not in {None, 443}):
        raise ValueError("Sessão manual aceita apenas HTTPS de QConcursos ou www.vunesp.com.br.")
    driver = create_browser(profile)
    try:
        driver.get(url)
        input("Faça login manualmente no navegador dedicado. Pressione Enter aqui para salvar a sessão e fechar: ")
    finally:
        driver.quit()
    return 0


def open_vunesp_session(profile, url, port=9222):
    """Launch a visible, isolated Chrome profile for the user to authenticate manually."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in {"www.vunesp.com.br", "vunesp.com.br"}:
        raise ValueError("Use uma URL HTTPS oficial da VUNESP.")
    if not 1024 <= int(port) <= 65535:
        raise ValueError("A porta de depuração deve ficar entre 1024 e 65535.")
    chrome_candidates = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ]
    chrome = next((candidate for candidate in chrome_candidates if candidate.is_file()), None)
    if chrome is None:
        raise RuntimeError("Google Chrome não encontrado nos caminhos padrão do Windows.")
    profile_path = Path(profile).resolve()
    profile_path.mkdir(parents=True, exist_ok=True)
    try:
        with urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1) as response:
            running = json.loads(response.read().decode("utf-8"))
        if running.get("webSocketDebuggerUrl"):
            print(f"Chrome de automação já está ativo na porta {port}; perfil: {profile_path}")
            return 0
    except Exception:
        pass
    subprocess.Popen([
        str(chrome), f"--remote-debugging-port={int(port)}",
        f"--user-data-dir={profile_path}", "--no-first-run", "--new-window", url,
    ], close_fds=True)
    print(f"Chrome aberto com perfil dedicado: {profile_path}")
    print("Conclua o login e o CAPTCHA manualmente. Depois rode vunesp-download para baixar os PDFs visíveis.")
    return 0


def download_vunesp_pdfs(*, profile, out_dir, port=9222, wait_seconds=900, poll_seconds=3):
    """Download PDF anchors shown in the authenticated VUNESP page through Chrome."""
    try:
        from selenium import webdriver
    except ImportError as exc:
        raise RuntimeError("Instale Selenium: python -m pip install -r requirements-browser.txt") from exc
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    options = webdriver.ChromeOptions()
    options.debugger_address = f"127.0.0.1:{int(port)}"
    driver_path = (Path(__file__).resolve().parents[2] / "data" / "tools" /
                   "chromedriver" / "chromedriver-win64" / "chromedriver.exe")
    if driver_path.is_file():
        from selenium.webdriver.chrome.service import Service
        driver = webdriver.Chrome(service=Service(str(driver_path)), options=options)
    else:
        driver = webdriver.Chrome(options=options)
    try:
        driver.execute_cdp_cmd("Page.setDownloadBehavior", {"behavior": "allow", "downloadPath": str(out)})
        print("Navegue no Chrome até a área oficial Provas e Gabaritos do concurso e conclua o CAPTCHA, se aparecer.")
        print("Aguardando links PDF de prova e gabarito na página atual...")
        deadline = time.monotonic() + max(1, int(wait_seconds))
        candidates = []
        while time.monotonic() < deadline:
            current = urlparse(driver.current_url)
            challenge = access_challenge(driver)
            if challenge:
                raise RuntimeError(f"{challenge} detectado; coleta interrompida sem tentar resolvê-lo.")
            if current.scheme == "https" and current.hostname and (
                    current.hostname == "vunesp.com.br" or current.hostname.endswith(".vunesp.com.br")):
                candidates = driver.execute_script("""
                  return [...document.querySelectorAll('a[href]')].map(a => ({
                    href: a.href, text: (a.innerText || a.getAttribute('aria-label') || a.title || '').trim()
                  })).filter(x => /\\.pdf(?:$|[?#])/i.test(x.href));
                """)
                if any(re.search(r"prova|caderno", x["text"], re.I) for x in candidates) and any(
                        re.search(r"gabarito", x["text"], re.I) for x in candidates):
                    break
            time.sleep(max(1, int(poll_seconds)))
        if not candidates:
            raise RuntimeError("Não encontrei links PDF na página VUNESP atual; confirme o login e abra Provas e Gabaritos.")
        # Only follow direct PDF links from the official VUNESP domain. This avoids
        # silently fetching arbitrary third-party URLs discovered in page markup.
        official = [x for x in candidates if (
            (urlparse(x["href"]).hostname or "") == "vunesp.com.br" or
            (urlparse(x["href"]).hostname or "").endswith(".vunesp.com.br"))]
        proof = next((x for x in official if re.search(r"prova|caderno", x["text"], re.I)), None)
        key = next((x for x in official if re.search(r"gabarito", x["text"], re.I)), None)
        if not proof or not key:
            raise RuntimeError("Links PDF encontrados, mas não há caderno e gabarito diretos no domínio oficial para baixar com segurança.")
        new_files = []
        for kind, item in (("caderno", proof), ("gabarito", key)):
            before = {p.name for p in out.glob("*.pdf")}
            driver.execute_script("window.open(arguments[0], '_blank');", item["href"])
            deadline = time.monotonic() + 120
            current = []
            while time.monotonic() < deadline:
                current = [p for p in out.glob("*.pdf") if p.name not in before]
                if current and not list(out.glob("*.crdownload")):
                    break
                time.sleep(1)
            if not current:
                raise RuntimeError(f"Chrome não concluiu o download do {kind}; arquivos existentes preservados em {out}.")
            new_files.append((kind, current[0]))
        exam_match = re.search(r"PCSP\d{4}", urlparse(driver.current_url).path, re.I)
        exam_id = exam_match.group(0).upper() if exam_match else "VUNESP"
        manifest = {"source_page": driver.current_url, "exam_id": exam_id, "files": []}
        renamed = []
        for kind, path in new_files:
            target = out / f"{exam_id}_{kind}.pdf"
            if target.exists():
                target = out / f"{exam_id}_{kind}_{int(time.time())}.pdf"
            if path.resolve() != target.resolve():
                path.replace(target)
            renamed.append(target.name)
            manifest["files"].append({"role": kind, "file": target.name,
                                      "sha256": file_hash(target)})
        atomic_text(out / f"{exam_id}_source_manifest.json",
                    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        print("PDFs baixados: " + ", ".join(renamed))
        print(f"Manifesto de proveniência salvo em {exam_id}_source_manifest.json")
        print(f"Pasta: {out}")
        return 0
    finally:
        # Stop only the temporary ChromeDriver service; leave the user's Chrome open.
        driver.service.stop()


def expand_comments(driver, top_comments: int, timeout: int):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait

    cards = driver.find_elements(By.CSS_SELECTOR, QUESTION_SELECTOR)
    for card in cards:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", card)
        tabs = card.find_elements(By.CSS_SELECTOR, '[role="tab"]')
        tab = next((t for t in tabs if re.match(r"^Comentários\b", t.text.strip(), re.I)), None)
        if tab is None:
            raise RuntimeError("Aba de comentários ausente; seletores ou permissões precisam de inspeção.")
        digits = re.findall(r"\d+", tab.text)
        expected = min(top_comments, int(digits[-1])) if digits else top_comments
        if tab.get_attribute("aria-selected") != "true":
            tab.click()
        if not expected:
            continue
        def visible_comments():
            return [x for x in card.find_elements(By.CSS_SELECTOR, COMMENT_SELECTOR) if x.is_displayed()]
        WebDriverWait(driver, timeout).until(lambda _: visible_comments())
        # Use the actual visible UI control, scoped to the current question only.
        sort = next((t for t in card.find_elements(By.CSS_SELECTOR, '[role="tab"]')
                     if t.text.strip().lower() == "mais curtidos"), None)
        if sort is None:
            raise RuntimeError("Ordenação por mais curtidos não confirmada.")
        if sort.get_attribute("aria-selected") != "true":
            sort.click()
        def enough_comments(_):
            if len(visible_comments()) >= expected:
                return True
            more = next((b for b in card.find_elements(By.CSS_SELECTOR, 'button')
                         if re.fullmatch(r"(?:ver|mostrar|carregar) mais comentários(?:\s*\(\d+\))?", b.text.strip(), re.I)
                         and b.is_displayed() and b.is_enabled()), None)
            if more is not None:
                more.click()
            return False
        WebDriverWait(driver, timeout, poll_frequency=1).until(enough_comments)
        # Wait for rendered comment bodies to settle after tab/sort updates.
        previous = None
        stable_since = time.monotonic()
        def settled(_):
            nonlocal previous, stable_since
            value = tuple(x.text for x in visible_comments())
            if value != previous:
                previous, stable_since = value, time.monotonic()
            return len(value) >= expected and time.monotonic() - stable_since >= 1
        WebDriverWait(driver, timeout).until(settled)


def capture_html(driver, top_comments=5, timeout=30) -> str:
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait

    challenge = access_challenge(driver)
    if challenge:
        raise RuntimeError(f"{challenge} detectado; captura interrompida sem tentar resolvê-lo.")
    WebDriverWait(driver, timeout).until(lambda d: d.find_elements(By.CSS_SELECTOR, QUESTION_SELECTOR))
    validate_url(driver.current_url)
    expand_comments(driver, top_comments, timeout)
    media_selector = ('.print-question-statement img, .print-question-card-content > .print-block.mb-4 img, '
                      '.print-question-associated-text img, [data-e2e="question-alternative"] img')
    for image in driver.find_elements(By.CSS_SELECTOR, media_selector):
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", image)
        WebDriverWait(driver, timeout).until(
            lambda _: driver.execute_script("return arguments[0].complete && arguments[0].naturalWidth > 0", image))
    result = driver.execute_async_script("""
      const done = arguments[arguments.length-1];
      (async () => {
        const cards = [...document.querySelectorAll('[data-e2e="question-item"]')];
        const output = [];
        for (const card of cards) {
          const clone = card.cloneNode(true);
          const originals = [...card.querySelectorAll('img')];
          const images = [...clone.querySelectorAll('img')];
          for (let i=0; i<images.length; i++) {
            // Exclude avatars/comment images: only question media belongs to the dataset.
            if (!originals[i].closest('.print-question-statement,.print-question-card-content > .print-block.mb-4,.print-question-associated-text,[data-e2e="question-alternative"]')) {
              images[i].remove(); continue;
            }
            const src = originals[i].currentSrc || originals[i].src;
            let data;
            if (src.startsWith('data:')) { data = src; }
            else {
              const response = await fetch(src, {credentials:'same-origin'});
              if (!response.ok) throw new Error('asset-response');
              const blob = await response.blob();
              if (blob.size > 20*1024*1024 || !blob.type.startsWith('image/')) throw new Error('asset-limit');
              data = await new Promise((resolve, reject) => {
                const reader = new FileReader(); reader.onload = () => resolve(reader.result);
                reader.onerror = reject; reader.readAsDataURL(blob);
              });
            }
            images[i].setAttribute('src', data);
            images[i].removeAttribute('srcset');
            images[i].removeAttribute('data-src');
          }
          clone.querySelectorAll('script,iframe,input,textarea,[contenteditable="true"]').forEach(x=>x.remove());
          clone.querySelectorAll('*').forEach(el => {
            for (const attr of [...el.attributes]) {
              if (attr.name.startsWith('on')) el.removeAttribute(attr.name);
            }
          });
          output.push(clone.outerHTML);
        }
        done({html:'<!doctype html><meta charset="utf-8">'+output.join('\\n')});
      })().catch(() => done({error:'Falha ao preservar imagem; captura pendente para retomada.'}));
    """)
    if result.get("error"):
        raise RuntimeError(result["error"])
    return result["html"]


def acquire(conn, *, url, profile, out_dir, checkpoint, pages=1, start_page=1,
            top_comments=5, timeout=30, delay=3, asset_dir="data/assets",
            log="data/runs/acquire.jsonl", browser_factory=create_browser):
    raise PermissionError(
        "A captura automatizada de questões/comentários do QConcursos está pausada. "
        "Os termos atuais vedam a reprodução de conteúdo sem autorização escrita. "
        "Não forneça cookies ou credenciais. Reative somente após autorização escrita "
        "ou disponibilização de uma API/exportação licenciada."
    )
