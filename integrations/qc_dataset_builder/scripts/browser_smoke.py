"""Opt-in Chrome smoke test against synthetic local HTML, without a QC session."""
import json
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tests'))

from selenium import webdriver
from qc_dataset.acquisition import capture_html
from qc_dataset.parser import parse_file
from test_pipeline import fixture


def main():
    out = ROOT / 'exports' / 'browser-smoke' / uuid.uuid4().hex[:12]
    out.mkdir(parents=True)
    html = fixture()
    # Fixture includes rendered cards, but needs the interactive comment tab controls.
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'lxml')
    card = soup.select_one('[data-e2e="question-item"]')
    comments = card.select('[data-e2e="belt-comment-card"]')
    comment_html = ''.join(str(x) for x in comments)
    for comment in comments:
        comment.decompose()
    for title in ('Comentários 2', 'Mais curtidos'):
        button = soup.new_tag('button', role='tab')
        button['aria-selected'] = 'false'
        if title.startswith('Comentários'):
            button['onclick'] = "this.setAttribute('aria-selected','true'); setTimeout(()=>this.parentElement.insertAdjacentHTML('beforeend',window.fixtureComments),150)"
        else:
            button['onclick'] = "this.setAttribute('aria-selected','true')"
        button.string = title
        card.insert(0, button)
    answer = soup.new_tag('button')
    answer.string = 'Responder'
    answer['onclick'] = 'window.fixtureAnswered=true'
    card.append(answer)
    script = soup.new_tag('script')
    script.string = 'window.fixtureComments=' + json.dumps(comment_html) + ';window.fixtureAnswered=false;'
    soup.append(script)
    original = out / 'input.html'
    original.write_text(str(soup), encoding='utf-8')
    options = webdriver.ChromeOptions()
    options.add_argument('--headless=new')
    options.add_argument(f'--user-data-dir={out / "profile"}')
    driver = webdriver.Chrome(options=options)
    try:
        driver.set_script_timeout(30)
        driver.get(original.as_uri())
        # Only this synthetic fixture bypasses the production QC URL guard.
        with patch('qc_dataset.acquisition.validate_url', return_value=driver.current_url):
            captured = capture_html(driver, timeout=10)
        target = out / 'captured.html'
        target.write_text(captured, encoding='utf-8')
        questions = parse_file(target, asset_dir=out / 'assets')
        assert len(questions) == 1
        assert len(questions[0].comments) == 2
        assert questions[0].associated_text == 'Texto-base'
        assert questions[0].images[0].local_path
        assert '<script' not in captured
        assert driver.execute_script('return window.fixtureAnswered') is False
        report = dict(ok=True, questions=1, comments=2, assets=1, fixture_only=True,
                      dynamic_comments=True, answer_untouched=True)
        (out / 'result.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report))
        return 0
    finally:
        driver.quit()


if __name__ == '__main__':
    raise SystemExit(main())
