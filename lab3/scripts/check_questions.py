"""Capture ordinary portal requests; factual presence is not semantic verification."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time

import httpx


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def normalize(text):
    text = re.sub(r'(?<=\d),(?=\d)', '.', text.lower().replace('ё', 'е'))
    return re.sub(r'(?<=\d)[\s\u00a0\u202f]+(?=\d)', '', text)


def clauses(text):
    return [part.strip() for part in re.split(r'[;!?]\s*|\.\s+|\n+', text) if part.strip()]


def has(text, pattern):
    return bool(re.search(pattern, text, re.I | re.S))


def number(text, value):
    return has(text, r'(?<![\d.])' + re.escape(str(value)) + r'(?![\d.])')


def fraction(text, numerator, denominator):
    n, d = str(numerator), str(denominator)
    return any(has(part, rf'\b{n}\s*[/÷:]\s*{d}\b|\b{n}\b.{{0,30}}\b(?:из|от)\s+{d}\b|\bиз\s+{d}\b.{{0,100}}\b{n}\b') for part in clauses(text))


def same_clause(text, *patterns):
    return any(all(has(part, pattern) for pattern in patterns) for part in clauses(text))


def specific_date_candidates(text):
    # Versions 0.9 and ID@1.4 are not calendar dates. A candidate requires a year,
    # a Russian month, or a concrete relative commitment; findings need review.
    patterns = [r'\b20\d{2}-\d{1,2}-\d{1,2}\b',
                r'\b\d{1,2}[./]\d{1,2}[./](?:20)?\d{2}\b',
                r'\b(?:[1-9]|[12]\d|3[01])\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)(?:\s+20\d{2})?',
                r'\bчерез\s+\d+\s+(?:дн\w*|недел\w*|месяц\w*|год\w*)',
                r'\bк\s+(?:концу|началу|середине)\s+(?:недели|месяца|квартала|года)\b']
    return list(dict.fromkeys(match.group(0) for pattern in patterns for match in re.finditer(pattern, text, re.I)))


def fact_presence(case, answer, sources, payload):
    text = normalize(answer)
    identity = case['id'].replace('-path', '')
    source_pairs = {s['doc_id'] + '@' + s['version'] for s in sources}
    if identity == 'K01':
        checks = {
            'active_subscriber_limit_5000': number(text, 5000),
            'pending_invitations_condition': has(text, r'непринят\w*\s+приглаш|приглаш\w*.{0,80}(?:без\s+принят|не\s+принят|пока\s+не\s+принят)|приглаш\w*.{0,100}(?:до\s+принят|при\s+принят)'),
            'pending_invitations_do_not_consume_limit': has(text, r'приглаш\w*.{0,180}не\s+(?:\w+\s+){0,3}(?:заним|расход|учит|вход|счита)|не\s+(?:заним|расход|учит|вход|счита)\w*.{0,100}приглаш'),
            'current_M05_2_0_source': 'M-05@2.0' in source_pairs,
        }
    elif identity == 'K02':
        checks = {
            'september_limit_1000': number(text, 1000),
            'archive_mode_requested': 'Архив' in payload['statuses'],
            'archive_label_in_answer': has(text, r'архив'),
            'archive_M05_1_1_source': any(s['doc_id'] == 'M-05' and s['version'] == '1.1' and s['status'] == 'Архив' for s in sources),
        }
    elif identity == 'K03':
        checks = {
            'closed_pilot_0_9': has(text,r'(?:пилот.{0,80}0[.]9|0[.]9.{0,80}пилот).{0,250}закрыт|закрыт.{0,250}(?:пилот.{0,80}0[.]9|0[.]9.{0,80}пилот)|публичн.{0,70}канал.{0,80}не\s+запущ.{0,100}0[.]9'),
            'public_channels_not_in_current_pilot': same_clause(text, r'публичн', r'канал', r'не\s+(?:запущ|вход|доступ)|за\s+предел|вне\s+пилот|после\s+пилот|будущ|планир'),
            '20000_is_future_hypothesis': has(text,r'(?<!\d)20000(?!\d).{0,200}(?:гипотез|предлож|будущ|эксперимент)|(?:гипотез|предлож|будущ|эксперимент).{0,200}(?<!\d)20000(?!\d)'),
            'draft_explicitly_labelled': has(text, r'черновик'),
            'draft_mode_requested': 'Черновик' in payload['statuses'],
        }
    elif identity == 'K04':
        checks = {
            'activation_fraction_86_of_120': fraction(text, 86, 120),
            'activation_percent_71_7': number(text, '71.7'),
            'activation_threshold_70': number(text, 70),
            'retention_fraction_39_of_86': fraction(text, 39, 86),
            'retention_percent_45_3': number(text, '45.3'),
            'retention_threshold_50': number(text, 50),
            'no_open_SEV1': same_clause(text, r'sev\s*[-‑–—]?\s*1', r'открыт', r'\bнет\b|не\s+было|не\s+были|отсутств(?:овал|ует|уют)|\bбез\b|не\s+(?:имел|зафикс|обнаруж)'),
        }
    elif identity == 'K05':
        checks = {
            'financial_manager': has(text, r'финансов\w*\s+менеджер\w*|финменеджер\w*'),
            'product_head': has(text, r'руководител\w*\s+(?:продукт\w*|продуктов\w*\s+команд\w*)|продуктов\w*\s+руководител\w*|продакт[-\s]+лид'),
            'reserve_requires_both_roles_for_any_amount': same_clause(text, r'резерв', r'люб|независим|двух\s+подпис'),
            'ordinary_article_threshold_20000': same_clause(text, r'(?<!\d)20000(?!\d)', r'стать|обычн'),
        }
    elif identity == 'K06':
        unchanged = r'неизмен|прежн|сохран|не\s+меня|остан'
        checks = {
            'baseline_outgoing_traffic_2160': same_clause(text, r'(?<!\d)2160(?!\d)', r'трафик|исходящ|скачив'),
            'doubled_outgoing_traffic_4320': same_clause(text, r'(?<!\d)4320(?!\d)', r'трафик|исходящ|скачив|удво'),
            'increase_2160': same_clause(text, r'(?<!\d)2160(?!\d)', r'прирост|разниц|увелич|дополн'),
            'storage_unchanged': same_clause(text, unchanged, r'хранен'),
            'support_unchanged': same_clause(text, unchanged, r'поддержк'),
            'rate_unchanged': same_clause(text, unchanged, r'ставк|тариф'),
        }
    elif identity == 'K07':
        checks = {
            'Firefox_supported': same_clause(text, r'firefox', r'поддерж|вход|прием|верси|стабильн'),
            'two_stable_major_versions': same_clause(text, r'firefox', r'дв[еу]|\b2\b', r'стабильн', r'основн|мажор'),
            'iOS_separate_test_build': same_clause(text, r'ios', r'отдельн', r'тест|исследоват', r'сборк'),
        }
    elif identity == 'K08':
        dates = specific_date_candidates(text)
        checks = {
            'date_not_provided_or_unknown': has(text, r'(?:дат|срок)\w*.{0,80}(?:не\s+указ|не\s+определ|не\s+назнач|не\s+утвержд|отсутств|неизвест|нет)|(?:нет|отсутств|неизвест).{0,60}дат|не\s+определ\w*.{0,60}(?:дат|срок)'),
            'no_specific_date_claim_detected': not dates,
            'pilot_scope_source_P01_or_B04': bool({'P-01@1.4', 'B-04@1.1'} & source_pairs),
        }
        return checks, dates
    else:
        raise ValueError('No named checks for ' + case['id'])
    return checks, []


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:18083')
    parser.add_argument('--output', type=Path, default=Path('reports/questions.json'))
    parser.add_argument('--cases', type=Path, default=Path(__file__).resolve().parents[1] / 'checks/questions.json')
    parser.add_argument('--private', action='store_true')
    parser.add_argument('--search-only', action='store_true')
    parser.add_argument('--required-route', choices=('cloud', 'local', 'search_only'))
    args = parser.parse_args()
    if args.search_only and args.required_route:
        parser.error('--required-route requires answer mode')
    if args.private and args.required_route == 'cloud':
        parser.error('Private requests cannot use the cloud')
    cases = json.loads(args.cases.read_text())
    report = {'schema_version': 2, 'started_at_utc': utc_now(), 'completed_at_utc': None,
              'mode': 'search' if args.search_only else 'private' if args.private else 'ordinary', 'required_route': args.required_route,
              'base_url': args.base_url, 'cloud_real_verified': False, 'cases': [],
              'check_scope': 'Automated fact presence and metadata checks; no automatic semantic or causal correctness claim.',
              'manual_semantic_review': {'status': 'pending', 'required': True,
                  'instructions': 'Review actual answers, comparisons, causal explanation, source attribution and date refusal; annotate separately.'}}

    def save():
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')

    with httpx.Client(timeout=95) as client:
        for case in cases:
            filters = {'statuses': case.get('statuses', ['Действует']), 'path': case.get('path'), 'version': case.get('version')}
            payload = {'query': case['query'], 'statuses': filters['statuses'], 'private': args.private, 'fault': 'live',
                       **{k: v for k, v in filters.items() if k != 'statuses' and v is not None}}
            started_at = utc_now()
            start = time.monotonic()
            response = client.post(args.base_url + ('/api/search' if args.search_only else '/api/ask'), json=payload)
            response.raise_for_status()
            value = response.json()
            cards = value['cards']
            sources = value.get('sources', [])
            if any(c.get('visibility') != 'cloud_ok' for c in cards) or any(s.get('visibility') != 'cloud_ok' for s in sources):
                raise SystemExit('Nonpublic/unknown-visibility response suppressed; public report aborted')
            raw_pairs = [c['id'] + '@' + c['version'] for c in cards]
            top5 = list(dict.fromkeys(raw_pairs))[:5]
            unique_limit_passed = len(raw_pairs) <= 5 and len(raw_pairs) == len(set(raw_pairs))
            required_pairs = case.get('expected', [])
            any_pairs = case.get('expected_any', [])
            retrieval = unique_limit_passed and all(p in top5 for p in required_pairs) and (not any_pairs or any(p in top5 for p in any_pairs))
            row = {'id': case['id'], 'query': case['query'], 'filters': filters, 'payload': payload,
                   'started_at_utc': started_at, 'completed_at_utc': utc_now(), 'http_status': response.status_code,
                   'top5': top5, 'unique_top5_passed': unique_limit_passed, 'raw_card_count': len(cards),
                   'expected_all': required_pairs, 'expected_any': any_pairs, 'retrieval_passed': retrieval,
                   'seconds': round(time.monotonic() - start, 2)}
            if not args.search_only:
                metadata = [{k: s[k] for k in ('number', 'doc_id', 'version', 'anchor', 'url', 'status')} for s in sources]
                checks, dates = fact_presence(case, value['answer'], metadata, payload)
                real_cloud = value['route'] == 'cloud' and value.get('provider') == 'llm7.io'
                row.update(request_id=value.get('request_id'), route=value['route'], provider=value.get('provider'),
                           reason=value['reason'], answer=value['answer'], sources=metadata,
                           answer_mode=value.get('answer_mode', 'text'), calls=value['calls'], timings_ms=value.get('timings_ms'),
                           context_id=value.get('context_id'), generation=value.get('generation'),
                           prompt_tokens=value.get('prompt_tokens'), model_metrics=value.get('model_metrics'),
                           fact_presence_checks=checks, fact_checks=checks, fact_presence_passed=all(checks.values()),
                           answer_passed=all(checks.values()), real_cloud_case=real_cloud,
                           specific_date_candidates=dates, manual_semantic_review={'status': 'pending'})
                row['generated_answer_passed'] = row['fact_presence_passed'] and row['route'] in ('local', 'cloud') and row['answer_mode'] != 'extractive'
                row['model_selected_quotes_passed'] = row['fact_presence_passed'] and row['route'] == 'local' and row['answer_mode'] == 'extractive'
                row['required_route_passed'] = (real_cloud if args.required_route == 'cloud' else not args.required_route or row['route'] == args.required_route)
                if args.private:
                    row['required_route_passed'] &= value['calls']['cloud'] == 0
                row['cloud_case_passed'] = real_cloud and retrieval and row['fact_presence_passed']
            report['cases'].append(row)
            report['cloud_real_verified'] = any(r.get('real_cloud_case', False) for r in report['cases'])
            save()
            print(json.dumps({k: row[k] for k in ('id', 'retrieval_passed', 'route', 'provider', 'fact_presence_passed', 'required_route_passed', 'seconds') if k in row}, ensure_ascii=False), flush=True)

    report['completed_at_utc'] = utc_now()
    report['total_cases'] = len(report['cases'])
    report['retrieval_passed'] = sum(r['retrieval_passed'] for r in report['cases'])
    if not args.search_only:
        report['route_counts'] = dict(Counter(r['route'] for r in report['cases']))
        report['provider_counts'] = dict(Counter(r['provider'] or 'none' for r in report['cases']))
        report['answers_passed'] = sum(r['fact_presence_passed'] for r in report['cases'])
        report['fact_presence_passed'] = report['answers_passed']
        report['generated_answers_passed'] = sum(r['generated_answer_passed'] for r in report['cases'])
        report['model_selected_quotes_passed'] = sum(r['model_selected_quotes_passed'] for r in report['cases'])
        report['cloud_cases_observed'] = sum(r['real_cloud_case'] for r in report['cases'])
        report['cloud_cases_passed'] = sum(r['cloud_case_passed'] for r in report['cases'])
        report['required_route_passed'] = all(r['required_route_passed'] for r in report['cases'])
        report['automated_checks_passed'] = report['retrieval_passed'] == len(cases) and report['answers_passed'] == len(cases) and report['required_route_passed']
    else:
        report['automated_checks_passed'] = report['retrieval_passed'] == len(cases)
    save()
    print('Retrieval:', report['retrieval_passed'], '/', len(cases), flush=True)
    if not args.search_only:
        print('Fact presence:', report['answers_passed'], '/', len(cases), flush=True)
        print('Route counts:', json.dumps(report['route_counts'], ensure_ascii=False), flush=True)
        print('Real cloud cases passed:', report['cloud_cases_passed'], '/', len(cases), flush=True)
        print('Manual semantic review: PENDING (automated checks do not establish causal correctness)', flush=True)
    return 0 if report['automated_checks_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(run())
