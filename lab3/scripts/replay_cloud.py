"""Rebuild search contexts and check saved llm7.io answers without network calls."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

from check_questions import fact_presence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.gateway import Gateway, valid_generated_answer
from app.kb import KnowledgeBase


def replay(kb, gateway, report_file, cases_file):
    report = json.loads((ROOT / 'evidence' / report_file).read_text())
    cases = json.loads((ROOT / 'checks' / cases_file).read_text())
    passed = 0
    for case, row in zip(cases, report['cases'], strict=True):
        assert case['id'] == row['id'] and case['query'] == row['query']
        assert row['provider'] == 'llm7.io' and row['route'] == 'cloud'
        assert row['calls'] == {'mcp': 1, 'cloud': 1, 'local': 0}
        filters = {k: case[k] for k in ('statuses', 'path', 'version') if k in case}
        search = kb.search_docs(case['query'], **filters)
        assert not search['requires_local']
        pairs = [c['id'] + '@' + c['version'] for c in search['cards']]
        assert pairs == row['top5'] and set(case.get('expected', [])) <= set(pairs)
        assert not case.get('expected_any') or set(case['expected_any']) & set(pairs)
        _, sources = gateway.context(case['query'], search)
        assert all(s['visibility'] == 'cloud_ok' for s in sources)
        snapshot = json.dumps({'generation': kb.generation, 'sources': sources},
                              sort_keys=True, ensure_ascii=False).encode()
        assert hashlib.sha256(snapshot).hexdigest() == row['context_id'], case['id']
        assert [{k: s[k] for k in ('number','doc_id','version','anchor','url','status')}
                for s in sources] == row['sources']
        answer = row['answer']
        if answer.startswith('Источники:'):
            answer = answer.split('\n', 1)[1]
        assert valid_generated_answer(answer, sources, case['query']), case['id']
        checks, _ = fact_presence(case, row['answer'], sources, row['payload'])
        assert checks == row['fact_presence_checks']
        passed += all(checks.values())
    assert passed == report['fact_presence_passed']
    print(f'{report_file}: contexts {len(cases)}/{len(cases)}, facts {passed}/{len(cases)}')


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--corpus', type=Path, required=True)
    parser.add_argument('--tokenizer', type=Path, default=Path('assets/tokenizer.json'))
    args = parser.parse_args()
    os.environ['TOKENIZER_PATH'] = str(args.tokenizer)
    with tempfile.TemporaryDirectory() as tmp:
        kb = KnowledgeBase(args.corpus, Path(tmp) / 'kb.sqlite', args.tokenizer)
        gateway = Gateway()
        try:
            replay(kb, gateway, 'cloud.json', 'questions.json')
            replay(kb, gateway, 'cloud-k07.json', 'k07-followup.json')
        finally:
            await asyncio.gather(gateway.http.aclose(), gateway.cloud_http.aclose())


if __name__ == '__main__':
    asyncio.run(main())
