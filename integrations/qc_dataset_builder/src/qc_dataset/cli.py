from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from pathlib import Path

from .db import (open_db, stats, upsert_many, record_study_attempt,
                 select_study_questions, study_stats)
from .consensus import recompute_all_consensus
from .exporter import export_csv, export_jsonl, export_parquet
from .legacy import load_legacy
from .parser import parse_file
from .ingestion import iter_html, import_files
from .runtime import atomic_text
from .psychometrics import readiness_report
from .diagnostics import diagnose
from .vunesp_pdf import extract_pdf_text, build_questions, reconcile_exact_questions
from .similarity import similarity_report
from .taxonomy import classify_all, taxonomy_report
from .cebraspe_pdf import (build_questions as build_cebraspe_questions,
                           extract_pdf_text as extract_cebraspe_pdf_text,
                           preserve_question_images)
from .police_raw import sync_catalog as sync_police_raw_catalog, inventory as police_raw_inventory
from .exam_intelligence import sync_to_exam_intelligence


def _iter_html(path: Path):
    yield from iter_html(path)


def cmd_import_html(args) -> int:
    files = list(_iter_html(Path(args.path)))
    if not files:
        print("Nenhum .html/.htm encontrado.")
        return 2
    conn = open_db(args.db)
    try:
        result = import_files(conn, files, top_comments=args.top_comments, base_url=args.base_url,
                              asset_dir=args.asset_dir, checkpoint=args.checkpoint, log=args.log)
        print(f"Total processado: {result['imported']} | arquivos pulados: {result['skipped']} | falhas: {result['failed']}")
        return 1 if result['failed'] else 0
    finally:
        conn.close()


def cmd_police_raw(args) -> int:
    if args.action == "inventory":
        result = police_raw_inventory(args.db)
    else:
        result = sync_police_raw_catalog(args.manifest, db_path=args.db,
                                         raw_root=args.raw_root, download=args.download)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result.get("failed") else 0


def cmd_sync_exam_intelligence(args) -> int:
    conn = open_db(args.db)
    try:
        result = sync_to_exam_intelligence(
            conn, args.url, rights_status=args.rights_status,
            redistribution_allowed=args.redistribution_allowed, timeout=args.timeout,
        )
    finally:
        conn.close()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0



def cmd_inspect_html(args) -> int:
    files = list(_iter_html(Path(args.path)))
    if not files:
        print("Nenhum .html/.htm encontrado.")
        return 2
    total_q = total_answer = total_comments = total_bad_alts = 0
    for file in files:
        questions = parse_file(file, top_comments=args.top_comments, base_url=args.base_url, asset_dir=None)
        answered = sum(1 for q in questions if q.correct_answer)
        commented = sum(1 for q in questions if q.comments)
        bad_alts = sum(1 for q in questions if len(q.alternatives) < 2 or len({a.label for a in q.alternatives}) != len(q.alternatives))
        print(f"{file.name}: {len(questions)} questões | {answered} com gabarito oficial | {commented} com comentários | {bad_alts} com alternativas suspeitas")
        total_q += len(questions); total_answer += answered; total_comments += commented; total_bad_alts += bad_alts
    if len(files) > 1:
        print(f"TOTAL: {total_q} questões | {total_answer} com gabarito | {total_comments} com comentários | {total_bad_alts} suspeitas")
    return 0

def cmd_import_legacy(args) -> int:
    conn = open_db(args.db)
    questions = load_legacy(args.path)
    n = upsert_many(conn, questions)
    print(f"Importadas {n} questão(ões) do formato legado.")
    return 0


def cmd_stats(args) -> int:
    conn = open_db(args.db)
    s = stats(conn)
    print(f"Questões: {s['questions']}")
    print(f"Com gabarito oficial: {s['with_answer']}")
    print(f"Itens anulados: {s['annulled_keys']}")
    print(f"Com resposta comunitária: {s['with_community']} (VERY_HIGH={s['community_very_high']}, HIGH={s['community_high']}, PROVISIONAL={s['community_provisional']})")
    if s['community_official_compared']:
        print(f"Consenso x oficial: {s['community_official_agree']}/{s['community_official_compared']} concordantes")
    print(f"Com comentários: {s['with_comments']}")
    print(f"Com texto associado: {s['associated_text']}")
    print(f"Imagens detectadas: {s['images']} | preservadas localmente: {s['images_local']}")
    print(f"Respondidas no HTML: {s['attempted']}")
    if s['attempted']:
        print(f"Acertos nas respondidas: {s['correct_attempts']}/{s['attempted']} ({100*s['correct_attempts']/s['attempted']:.1f}%)")
    if s["disciplines"]:
        print("\nPor disciplina:")
        for name, n in s["disciplines"]:
            print(f"  {n:>6}  {name}")
    return 0


def cmd_export(args) -> int:
    conn = open_db(args.db)
    out = Path(args.out)
    if args.format == "csv":
        for p in export_csv(conn, out):
            print(p)
    elif args.format == "parquet":
        for p in export_parquet(conn, out):
            print(p)
    else:
        target = out if out.suffix else out / "questions.jsonl"
        print(export_jsonl(conn, target))
    return 0


def cmd_recompute_consensus(args) -> int:
    conn = open_db(args.db)
    n = recompute_all_consensus(conn)
    print(f"Consenso comunitário recalculado para {n} questão(ões).")
    s = stats(conn)
    print(f"Com resposta comunitária: {s['with_community']}")
    if s['community_official_compared']:
        print(f"Consenso x oficial: {s['community_official_agree']}/{s['community_official_compared']} concordantes")
    return 0


def cmd_audit(args) -> int:
    import re
    from .quality import integrity_report
    conn = open_db(args.db)
    likely_text = re.compile(r"(?:de acordo|conforme|com base).{0,30}(?:no|com o|ao)?\s*texto|leia\s+(?:o\s+)?texto|no trecho|o texto", re.I)
    rows = conn.execute("SELECT question_id,statement,associated_text FROM questions ORDER BY question_id").fetchall()
    missing_text = [r['question_id'] for r in rows if likely_text.search(r['statement'] or '') and not (r['associated_text'] or '').strip()]
    unresolved = conn.execute("SELECT question_id,ordinal,url FROM images WHERE local_path IS NULL OR local_path='' ORDER BY question_id,ordinal").fetchall()
    print(f"Questões possivelmente dependentes de texto-base sem associated_text: {len(missing_text)}")
    if missing_text:
        print("  " + ", ".join(missing_text[:30]) + (" ..." if len(missing_text) > 30 else ""))
    print(f"Imagens sem asset local preservado: {len(unresolved)}")
    for r in unresolved[:20]:
        print(f"  {r['question_id']} #{r['ordinal']}: {r['url']}")
    if len(unresolved) > 20:
        print(f"  ... +{len(unresolved)-20}")
    report = integrity_report(conn, args.asset_root)
    print(f"SQLite integrity_check: {', '.join(report['sqlite_integrity'])}")
    print(f"Falhas de integridade/estrutura/assets: {len(report['issues'])}")
    for issue in report['issues'][:30]:
        print(f"  {issue['kind']}: {issue.get('question_id', '')}")
    conn.close()
    return 0 if report['ok'] else 1


def cmd_acquire(args) -> int:
    print("Captura QConcursos pausada: exige autorização escrita ou API/exportação licenciada. Não forneça cookies ou credenciais.")
    return 2


def cmd_session(args) -> int:
    from .acquisition import open_session
    return open_session(args.profile, args.url)


def cmd_vunesp_session(args) -> int:
    from .acquisition import open_vunesp_session
    return open_vunesp_session(args.profile, args.url, args.port)


def cmd_vunesp_download(args) -> int:
    from .acquisition import download_vunesp_pdfs
    return download_vunesp_pdfs(profile=args.profile, out_dir=args.out,
                                 port=args.port, wait_seconds=args.wait_seconds)


def cmd_knowledge(args) -> int:
    from .knowledge import export_knowledge
    conn = open_db(args.db)
    try:
        print(export_knowledge(conn, args.out))
    finally:
        conn.close()
    return 0


def cmd_analyze(args) -> int:
    from .knowledge import save_report
    conn = open_db(args.db)
    try:
        print(save_report(conn, args.out, args.board))
    finally:
        conn.close()
    return 0


def _show_question(conn, q) -> None:
    if q["associated_text"]:
        print(f"\nTexto-base:\n{q['associated_text']}")
    print(f"\n{q['question_id']} | {q['board'] or 'Banca não informada'} | {q['discipline'] or 'Disciplina não informada'}")
    print(q["statement"])
    for alt in conn.execute("SELECT label,text FROM alternatives WHERE question_id=? ORDER BY label", (q["question_id"],)):
        print(f"  {alt['label']}) {alt['text']}")
    for image in conn.execute("SELECT local_path,alt_text FROM images WHERE question_id=? ORDER BY ordinal", (q["question_id"],)):
        if image["local_path"]:
            print(f"  [Imagem: data/{image['local_path']}] {image['alt_text'] or ''}")
    topics = [r[0] for r in conn.execute("SELECT topic FROM topics WHERE question_id=? ORDER BY ordinal", (q["question_id"],))]
    if topics:
        print("Assuntos: " + " > ".join(topics))


def cmd_questions(args) -> int:
    conn = open_db(args.db)
    clauses, params = ["1=1"], []
    for field, value in (("board", args.board), ("discipline", args.discipline)):
        if value:
            clauses.append(f"q.{field} LIKE ? COLLATE NOCASE")
            params.append(f"%{value}%")
    if args.topic:
        clauses.append("""(EXISTS(SELECT 1 FROM topics t WHERE t.question_id=q.question_id AND t.topic LIKE ? COLLATE NOCASE)
            OR EXISTS(SELECT 1 FROM taxonomy_assignments x WHERE x.question_id=q.question_id
              AND (x.subject LIKE ? COLLATE NOCASE OR x.topic LIKE ? COLLATE NOCASE
                OR x.subtopic LIKE ? COLLATE NOCASE OR x.atomic_topic LIKE ? COLLATE NOCASE)))""")
        params.extend([f"%{args.topic}%"] * 5)
    rows = conn.execute(f"""SELECT q.question_id,q.year,q.board,q.discipline,q.statement,
        (SELECT COUNT(*) FROM study_attempts a WHERE a.question_id=q.question_id) AS attempts
        FROM questions q WHERE {' AND '.join(clauses)} ORDER BY q.board,q.discipline,q.question_id LIMIT ?""",
        (*params, args.limit)).fetchall()
    print(f"Questões encontradas: {len(rows)}")
    for q in rows:
        excerpt = " ".join(q["statement"].split())[:120]
        print(f"{q['question_id']} | {q['year'] or 's/ano'} | {q['board'] or 's/banca'} | {q['discipline'] or 's/disciplina'} | tentativas {q['attempts']} | {excerpt}")
    conn.close()
    return 0


def cmd_study(args) -> int:
    if args.mode == "due":
        from .study import fsrs_available
        if not fsrs_available():
            print("Revisao espacada requer Py-FSRS. Instale com: pip install -e .")
            return 1
    conn = open_db(args.db)
    session_id = uuid.uuid4().hex
    seen = []
    try:
        for _ in range(args.count):
            selected = select_study_questions(conn, count=1, board=args.board,
                discipline=args.discipline, topic=args.topic, mode=args.mode, exclude=seen)
            if not selected:
                print("Não há mais questões neste filtro/modo.")
                break
            q = selected[0]
            seen.append(q["question_id"])
            _show_question(conn, q)
            started = time.monotonic()
            answer = input("Sua resposta (A-E; Enter para pular; q para sair): ").strip().upper()
            duration = round(time.monotonic() - started, 2)
            if answer.lower() == "q":
                print("Sessão encerrada.")
                break
            valid = {r[0] for r in conn.execute("SELECT label FROM alternatives WHERE question_id=?", (q["question_id"],))}
            if answer and answer not in valid:
                print("Alternativa inválida; a questão ficou sem resposta.")
                answer = ""
            confidence = input("Confiança antes de ver a resposta (1-5; Enter=sem registro): ").strip()
            if confidence and confidence not in {"1", "2", "3", "4", "5"}:
                print("Confiança inválida; omitida.")
                confidence = ""
            official = (q["correct_answer"] or "").strip().upper()
            if q["official_key_status"] == "annulled":
                print("Item anulado no gabarito oficial; a tentativa não será corrigida como certa ou errada.")
                correct, source = None, "unknown"
            elif answer and official:
                correct = answer == official
                source = "official"
            elif answer:
                community = (q["community_answer"] or "").strip().upper()
                if community:
                    print(f"Ainda sem gabarito oficial. Há consenso comunitário com confiança {q['community_confidence'] or 'não informada'}.")
                else:
                    print("Esta questão não tem gabarito oficial nem consenso comunitário registrado.")
                while True:
                    grade = input("Autoavaliação depois de conferir: c=certo, e=errado, Enter=sem avaliação: ").strip().lower()
                    if grade in {"", "c", "e"}:
                        break
                    print("Digite c, e ou Enter.")
                correct = True if grade == "c" else False if grade == "e" else None
                source = "self_assessed" if grade else "unknown"
            else:
                correct, source = None, "unknown"
            srs_rating = None
            card_json = due_at = None
            if args.mode == "due" and answer:
                if correct is False:
                    srs_rating = 1
                    print("Resposta avaliada como falha; o FSRS registra Again.")
                else:
                    while True:
                        rating = input("Lembranca: 1=Again, 2=Hard, 3=Good, 4=Easy (Enter=sem agenda): ").strip()
                        if rating in {"", "1", "2", "3", "4"}:
                            break
                        print("Digite 1, 2, 3, 4 ou Enter.")
                    srs_rating = int(rating) if rating else None
                if srs_rating is not None:
                    from .study import next_review_state
                    card_json, due_at = next_review_state(conn, q["question_id"], srs_rating)
            error_type = None
            if correct is False:
                print("Erro: 1=conteúdo, 2=atenção, 3=interpretação, 4=tempo, 5=chute, 6=outro")
                choices = {"1": "knowledge", "2": "attention", "3": "interpretation", "4": "time", "5": "guess", "6": "other"}
                error_type = choices.get(input("Categoria (Enter=omitir): ").strip())
            record_study_attempt(conn, question_id=q["question_id"], selected_answer=answer or None,
                is_correct=correct, evaluation_source=source,
                confidence=int(confidence) if confidence else None,
                duration_seconds=duration, error_type=error_type, session_id=session_id,
                srs_rating=srs_rating, card_json=card_json, due_at=due_at)
            if due_at:
                print(f"Proxima revisao: {due_at} UTC")
            if q["official_key_status"] == "annulled":
                print("Status oficial: item anulado")
            elif official:
                print(f"Gabarito oficial: {official} — {'acerto' if correct else 'erro' if correct is False else 'não respondida'}")
            elif q["community_answer"]:
                print("Consenso comunitário (evidência, não gabarito oficial): " + q["community_answer"])
            comments = conn.execute("SELECT rank,votes,text FROM comments WHERE question_id=? ORDER BY rank LIMIT 3", (q["question_id"],)).fetchall()
            if comments:
                print("Comentários salvos:")
                for comment in comments:
                    print(f"  #{comment['rank'] or '-'} | {comment['votes'] if comment['votes'] is not None else '?'} votos | {comment['text'][:500]}")
        summary = study_stats(conn)
        print(f"Sessão {session_id[:8]}: {len(seen)} vistas | histórico total: {summary['attempts']} tentativas em {summary['questions']} questões.")
    except KeyboardInterrupt:
        print("\nSessão interrompida. As tentativas já registradas foram preservadas.")
        return 130
    finally:
        conn.close()
    return 0


def cmd_study_stats(args) -> int:
    conn = open_db(args.db)
    summary = study_stats(conn)
    print(f"Tentativas: {summary['attempts']} | questões vistas: {summary['questions']}")
    print(f"Acertos: {summary['correct']} | erros: {summary['incorrect']} | sem avaliação: {summary['unknown']}")
    if summary.get("scheduled"):
        print(f"Agendadas: {summary['scheduled']} | vencidas: {summary['due_now']}")
    observed = summary['correct'] + summary['incorrect']
    if observed:
        print(f"Taxa observada: {summary['correct'] / observed:.1%} (somente tentativas avaliadas)")
    for row in summary['error_types']:
        print(f"  {row['error_type']}: {row['n']}")
    conn.close()
    return 0


def cmd_psychometric_readiness(args) -> int:
    conn = open_db(args.db)
    try:
        report = readiness_report(conn)
        payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        atomic_text(args.out, payload)
        print(payload, end="")
        return 0
    finally:
        conn.close()


def cmd_similarity_report(args) -> int:
    conn = open_db(args.db)
    try:
        report = similarity_report(conn, similar_threshold=args.threshold)
        payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        atomic_text(args.out, payload)
        print(f"Questões: {report['question_count']} | grupos idênticos: {len(report['identical_groups'])} | candidatos parecidos: {len(report['similar_candidates'])} | grupos por tópico: {len(report['same_topic_groups'])}")
        print(f"Relatório: {args.out}")
        return 0
    finally:
        conn.close()


def cmd_taxonomy_report(args) -> int:
    conn = open_db(args.db)
    try:
        classification = classify_all(conn, args.rules)
        report = taxonomy_report(conn, board=args.board, organization=args.organization,
                                 exam_filter=args.exam, year_from=args.year_from,
                                 year_to=args.year_to, last_exams=args.last_exams)
        report["classification_run"] = classification
        payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        atomic_text(args.out, payload)
        print(f"Ocorrências no recorte: {report['question_occurrences']} | regras: {classification['rules_version']}")
        print("Cobertura por nível: " + ", ".join(
            f"{level} {dim['classified_questions']}/{report['question_occurrences']}"
            for level, dim in report["dimensions"].items()))
        print(f"Relatório: {args.out}")
        return 0
    finally:
        conn.close()


def cmd_doctor(args) -> int:
    report = diagnose(args.db, Path(__file__).resolve().parents[2])
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    atomic_text(args.out, payload)
    print(payload, end="")
    return 0 if report["ready"] else 1


def cmd_import_vunesp_pdf(args) -> int:
    questions_text, question_pages, question_images = extract_pdf_text(args.questions_pdf)
    key_text, key_pages, key_images = extract_pdf_text(args.answer_key_pdf)
    questions, report = build_questions(
        questions_text, key_text, exam_id=args.exam_id, year=args.year, booklet=args.booklet,
        source_url=args.source_url, question_file=args.questions_pdf,
        key_file=args.answer_key_pdf, discipline=args.discipline,
        key_version=args.key_version, exam_role=args.exam_role, exam_date=args.exam_date,
    )
    report.update({"question_pdf_pages": question_pages, "answer_key_pdf_pages": key_pages,
                   "image_objects_detected": question_images + key_images,
                   "image_warning": "PDF images are not extracted as question assets." if question_images + key_images else None,
                   "applied": False})
    conn = open_db(args.db)
    try:
        report.update(reconcile_exact_questions(conn, questions))
        payload = {"report": report, "questions": [question.to_dict() for question in questions]}
        atomic_text(args.out, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        if args.apply:
            if (question_images + key_images) and not args.allow_unextracted_images:
                raise ValueError("O PDF contém objetos de imagem. Revise o preview e passe --allow-unextracted-images para importar sabendo que essas imagens não serão preservadas.")
            upsert_many(conn, questions)
            report["applied"] = True
    finally:
        conn.close()
    payload = {"report": report, "questions": [question.to_dict() for question in questions]}
    atomic_text(args.out, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"Preview: {args.out}")
    return 0


def cmd_import_cebraspe_pdf(args) -> int:
    question_text, question_pages, question_images = extract_cebraspe_pdf_text(args.questions_pdf)
    # Answer-key tables are laid out as parallel item/answer rows; pypdf's
    # layout mode preserves those rows for the table parser.
    key_text, key_pages, key_images = extract_pdf_text(args.answer_key_pdf)
    questions, report = build_cebraspe_questions(
        question_text, key_text, exam_id=args.exam_id, year=args.year, cargo=args.cargo,
        booklet=args.booklet, source_url=args.source_url,
        question_file=args.questions_pdf, key_file=args.answer_key_pdf,
        exam_date=args.exam_date)
    image_report = preserve_question_images(args.questions_pdf, questions, "data/assets/cebraspe")
    report.update({"question_pdf_pages": question_pages, "answer_key_pdf_pages": key_pages,
                   "image_objects_detected": question_images + key_images,
                   "question_images": image_report,
                   "image_warning": "Some question PDF images were not preserved." if image_report["unhandled"] else None,
                   "applied": False})
    conn = open_db(args.db)
    try:
        atomic_text(args.out, json.dumps({"report": report, "questions": [q.to_dict() for q in questions]},
                                         ensure_ascii=False, indent=2) + "\n")
        if args.apply:
            if image_report["unhandled"] and not args.allow_unextracted_images:
                raise ValueError("Há imagens da prova sem associação/preservação. Confira o preview e informe --allow-unextracted-images se aceitar perdê-las.")
            upsert_many(conn, questions)
            report["applied"] = True
    finally:
        conn.close()
    atomic_text(args.out, json.dumps({"report": report, "questions": [q.to_dict() for q in questions]},
                                     ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"Preview: {args.out}")
    return 0


def cmd_export_study(args) -> int:
    conn = open_db(args.db)
    try:
        rows = conn.execute("""SELECT attempt_id,question_id,selected_answer,is_correct,
            evaluation_source,confidence,duration_seconds,error_type,srs_rating,due_at,
            session_id,created_at FROM study_attempts ORDER BY created_at,attempt_id""").fetchall()
        payload = "".join(json.dumps({"schema_version": "1.0", **dict(row)}, ensure_ascii=False) + "\n" for row in rows)
        print(atomic_text(args.out, payload))
        print(f"Tentativas exportadas: {len(rows)}")
        return 0
    finally:
        conn.close()


def cmd_backup(args) -> int:
    from .backup import backup_database
    conn = open_db(args.db)
    try:
        print(backup_database(conn, args.out, asset_root=args.asset_root))
        return 0
    finally:
        conn.close()


def cmd_serve(args) -> int:
    from .webapp import serve
    serve(args.db, asset_root=args.asset_root, port=args.port)
    return 0


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Use um inteiro positivo.")
    return number


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Construtor local de dataset de questões a partir de páginas salvas/exportações.")
    p.add_argument("--db", default=os.getenv("QC_DB", "data/qconcursos.sqlite"), help="Arquivo SQLite")
    sub = p.add_subparsers(dest="command", required=True)

    html = sub.add_parser("import-html", help="Importa um HTML ou diretório de HTMLs salvos manualmente")
    html.add_argument("path")
    html.add_argument("--top-comments", type=positive_int, default=5, help="Quantidade máxima de comentários por questão")
    html.add_argument("--base-url", default="https://www.qconcursos.com")
    html.add_argument("--asset-dir", default="data/assets", help="Pasta persistente para copiar imagens da questão")
    html.add_argument("--checkpoint", help="JSON opcional para retomar arquivos já importados")
    html.add_argument("--log", default="data/runs/import.jsonl")
    html.set_defaults(func=cmd_import_html)

    inspect = sub.add_parser("inspect-html", help="Valida HTMLs sem gravar no banco")
    inspect.add_argument("path")
    inspect.add_argument("--top-comments", type=positive_int, default=5)
    inspect.add_argument("--base-url", default="https://www.qconcursos.com")
    inspect.set_defaults(func=cmd_inspect_html)

    legacy = sub.add_parser("import-legacy", help="Importa JSON/JSONL produzido pelo scraper antigo")
    legacy.add_argument("path")
    legacy.set_defaults(func=cmd_import_legacy)

    st = sub.add_parser("stats", help="Mostra estatísticas do banco")
    st.set_defaults(func=cmd_stats)

    rc = sub.add_parser("recompute-consensus", help="Recalcula resposta comunitária ponderada a partir dos comentários")
    rc.set_defaults(func=cmd_recompute_consensus)

    au = sub.add_parser("audit", help="Audita completude de texto associado e assets de imagem")
    au.add_argument("--asset-root", default="data", help="Raiz usada para resolver local_path (padrão: data)")
    au.set_defaults(func=cmd_audit)

    ex = sub.add_parser("export", help="Exporta o banco")
    ex.add_argument("--format", choices=["csv", "jsonl", "parquet"], default="csv")
    ex.add_argument("--out", default="exports")
    ex.set_defaults(func=cmd_export)

    session = sub.add_parser("browser-session", help="Desativado: exige autorizacao escrita/API licenciada para QConcursos")
    session.set_defaults(func=cmd_acquire)

    vunesp_session = sub.add_parser("vunesp-session", help="Abre Chrome visível e isolado para login manual na VUNESP")
    vunesp_session.add_argument("--profile", default="data/vunesp-browser-profile")
    vunesp_session.add_argument("--url", default="https://www.vunesp.com.br/?b=PCSP23")
    vunesp_session.add_argument("--port", type=positive_int, default=9222)
    vunesp_session.set_defaults(func=cmd_vunesp_session)

    vunesp_download = sub.add_parser("vunesp-download", help="Baixa o par de PDFs exposto na página oficial aberta no Chrome autenticado")
    vunesp_download.add_argument("--profile", default="data/vunesp-browser-profile")
    vunesp_download.add_argument("--out", default="data/incoming/vunesp")
    vunesp_download.add_argument("--port", type=positive_int, default=9222)
    vunesp_download.add_argument("--wait-seconds", type=positive_int, default=900)
    vunesp_download.set_defaults(func=cmd_vunesp_download)

    capture = sub.add_parser("acquire", help="Desativado: exige autorizacao escrita/API licenciada para QConcursos")
    capture.set_defaults(func=cmd_acquire)

    knowledge = sub.add_parser("export-knowledge", help="Exporta documentos versionados com proveniência para KB/RAG")
    knowledge.add_argument("--out", default="exports/knowledge.jsonl")
    knowledge.set_defaults(func=cmd_knowledge)

    analyze = sub.add_parser("analyze", help="Relatório de incidência da amostra e erros pessoais presentes no HTML")
    analyze.add_argument("--board")
    analyze.add_argument("--out", default="exports/bank-report.json")
    analyze.set_defaults(func=cmd_analyze)

    questions = sub.add_parser("questions", help="Lista questões locais com filtros de banca, disciplina e assunto")
    questions.add_argument("--board")
    questions.add_argument("--discipline")
    questions.add_argument("--topic")
    questions.add_argument("--limit", type=positive_int, default=30)
    questions.set_defaults(func=cmd_questions)

    study = sub.add_parser("study", help="Resolve questões locais e registra tentativas pessoais no SQLite")
    study.add_argument("--board")
    study.add_argument("--discipline")
    study.add_argument("--topic")
    study.add_argument("--mode", choices=["random", "unseen", "errors", "due"], default="unseen")
    study.add_argument("--count", type=positive_int, default=10)
    study.set_defaults(func=cmd_study)

    study_summary = sub.add_parser("study-stats", help="Resumo do histórico pessoal local de resolução")
    study_summary.set_defaults(func=cmd_study_stats)

    psych = sub.add_parser("psychometric-readiness", help="Mede cobertura e respostas sem fabricar parâmetros IRT")
    psych.add_argument("--out", default="exports/psychometric-readiness.json")
    psych.set_defaults(func=cmd_psychometric_readiness)

    similarity = sub.add_parser("similarity-report", help="Analisa recorrência exata, similaridade textual e tópicos sem fundir ocorrências")
    similarity.add_argument("--threshold", type=float, default=0.86, help="Limite de similaridade do enunciado entre 0 e 1")
    similarity.add_argument("--out", default="exports/similarity-report.json")
    similarity.set_defaults(func=cmd_similarity_report)

    taxonomy = sub.add_parser("taxonomy-report", help="Classifica por regras determinísticas e gera raio-X hierárquico com Pareto 80/20")
    taxonomy.add_argument("--rules", default="config/taxonomy_rules.json")
    taxonomy.add_argument("--board")
    taxonomy.add_argument("--organization")
    taxonomy.add_argument("--exam")
    taxonomy.add_argument("--year-from", type=int)
    taxonomy.add_argument("--year-to", type=int)
    taxonomy.add_argument("--last-exams", type=positive_int)
    taxonomy.add_argument("--out", default="exports/taxonomy-report.json")
    taxonomy.set_defaults(func=cmd_taxonomy_report)

    doctor = sub.add_parser("doctor", help="Verifica dependências, clone FSRS, extensão e banco local sem alterar o banco")
    doctor.add_argument("--out", default="exports/doctor/latest.json")
    doctor.set_defaults(func=cmd_doctor)

    vunesp = sub.add_parser("import-vunesp-pdf", help="Extrai caderno/gabarito VUNESP baixados localmente; primeiro gera preview")
    vunesp.add_argument("--questions-pdf", required=True)
    vunesp.add_argument("--answer-key-pdf", required=True)
    vunesp.add_argument("--exam-id", required=True)
    vunesp.add_argument("--year", type=int, required=True)
    vunesp.add_argument("--key-version", help="Versao numerica dentro do PDF de gabarito, se houver varias")
    vunesp.add_argument("--exam-role", help="Cargo/função identificado na fonte oficial")
    vunesp.add_argument("--exam-date", help="Data oficial (YYYY-MM-DD), confirme na fonte oficial")
    vunesp.add_argument("--booklet", required=True, help="Versão/tipo do caderno correspondente ao gabarito")
    vunesp.add_argument("--source-url", required=True, help="Página HTTPS oficial do concurso para proveniência")
    vunesp.add_argument("--discipline", help="Disciplina, se o PDF for específico")
    vunesp.add_argument("--out", default="exports/vunesp-review/latest.json")
    vunesp.add_argument("--apply", action="store_true", help="Grava no SQLite depois da validação estrutural")
    vunesp.add_argument("--allow-unextracted-images", action="store_true", help="Permite importar mesmo sem preservar imagens do PDF")
    vunesp.set_defaults(func=cmd_import_vunesp_pdf)

    cebraspe = sub.add_parser("import-cebraspe-pdf", help="Extrai itens C/E e gabarito CEBRASPE localmente; primeiro gera preview")
    cebraspe.add_argument("--questions-pdf", required=True)
    cebraspe.add_argument("--answer-key-pdf", required=True)
    cebraspe.add_argument("--exam-id", required=True)
    cebraspe.add_argument("--year", type=int, required=True)
    cebraspe.add_argument("--cargo", required=True, help="Cargo correspondente ao caderno e ao gabarito")
    cebraspe.add_argument("--exam-date", help="Data oficial (YYYY-MM-DD), confirme na fonte oficial")
    cebraspe.add_argument("--booklet", required=True, help="Tipo/matriz do caderno")
    cebraspe.add_argument("--source-url", required=True, help="Página HTTPS oficial do concurso")
    cebraspe.add_argument("--out", default="exports/cebraspe-review/latest.json")
    cebraspe.add_argument("--apply", action="store_true", help="Grava no SQLite depois da validação")
    cebraspe.add_argument("--allow-unextracted-images", action="store_true")
    cebraspe.set_defaults(func=cmd_import_cebraspe_pdf)

    police_raw = sub.add_parser("police-raw", help="Cataloga e arquiva PDFs policiais em banco raw separado, sem interpretar conteúdo")
    police_raw.add_argument("action", choices=["sync", "inventory"], nargs="?", default="sync")
    police_raw.add_argument("--manifest", default="config/police_raw_catalog.json")
    police_raw.add_argument("--db", default="data/police_raw.sqlite")
    police_raw.add_argument("--raw-root", default="data/police_raw/files")
    police_raw.add_argument("--download", action="store_true", help="Baixa somente URLs HTTPS públicas explicitamente listadas no catálogo")
    police_raw.set_defaults(func=cmd_police_raw)

    ei_sync = sub.add_parser(
        "sync-exam-intelligence",
        help="Envia questões normalizadas à API local do Exam Intelligence, sem comentários ou tentativas pessoais",
    )
    ei_sync.add_argument("url", help="URL loopback do Exam Intelligence, ex.: http://127.0.0.1:8000")
    ei_sync.add_argument(
        "--rights-status", choices=["unknown", "user_authorized", "licensed", "public_domain", "restricted"],
        default="unknown", help="Estado de direitos declarado para os registros enviados",
    )
    ei_sync.add_argument(
        "--redistribution-allowed", action="store_true",
        help="Declara que a fonte permite redistribuição; falso por padrão",
    )
    ei_sync.add_argument("--timeout", type=float, default=30)
    ei_sync.set_defaults(func=cmd_sync_exam_intelligence)

    study_export = sub.add_parser("export-study", help="Exporta o histórico pessoal local em JSONL")
    study_export.add_argument("--out", default="exports/study-attempts.jsonl")
    study_export.set_defaults(func=cmd_export_study)

    backup = sub.add_parser("backup", help="Cria backup ZIP verificado do SQLite e dos assets referenciados")
    backup.add_argument("--out", default="exports/backups/qc-backup.zip")
    backup.add_argument("--asset-root", default="data", help="Raiz usada para resolver os caminhos dos assets")
    backup.set_defaults(func=cmd_backup)

    web = sub.add_parser("serve", help="Abre interface de estudo local, acessivel somente neste computador")
    web.add_argument("--port", type=positive_int, default=8765)
    web.add_argument("--asset-root", default="data", help="Raiz usada para resolver imagens locais")
    web.set_defaults(func=cmd_serve)
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
