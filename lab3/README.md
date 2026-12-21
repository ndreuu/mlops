# Лабораторная работа №3. Ollama + RAG через MCP

**21 декабря 2026 г.** [Поиск в Kubernetes](evidence/search-k8s.json) нашёл нужные версии в 9 из 9 случаев. В [приватном прогоне](evidence/private.json) Ollama на CPU выбрала цитаты со всеми проверяемыми фактами в 9 из 9 ответов. Портал и MCP для этого прогона работали на localhost, Ollama — в Kubernetes через port-forward. Вызовов облака не было.

**25 ноября 2026 г.** [Реальный llm7.io](evidence/cloud.json) ответил на все 9 запросов с локального портала через MCP в Kubernetes. Автопроверка нашла полный набор фактов в 8 из 9 ответов. В К07 модель пропустила число поддерживаемых версий Firefox. После [уточнения](evidence/cloud-k07.json) ответила правильно. Успешный доступ к llm7.io из самого Pod этим прогоном не подтверждён.

[Образ обновлённого портала](evidence/images-cloud.json). Остальные сервисы и исходные замеры от 22 ноября используют прежние образы.

Команды для повторения — из каталога `lab3`. [Все результаты](evidence/summary.txt), [образы и digest](evidence/images.json), [лог push](evidence/registry.txt).

## 1. CPU-инференс в Kubernetes

Ollama `0.40.17`, [Qwen3 0.6B Q4_K_M](https://ollama.com/library/qwen3:0.6b), один поток, `num_gpu=0`, контекст 2048. Лимит: 850m CPU / 1728Mi RAM.

```bash
kubectl --context=itmo-student-13 -n itmo-student-13 get deploy -l lab=oleinikov-lab3
```

```text
NAME                        READY   UP-TO-DATE   AVAILABLE   AGE
oleinikov-lab3-cloud-mock   1/1     1            1           3h16m
oleinikov-lab3-kb-mcp       1/1     1            1           3h16m
oleinikov-lab3-ollama       1/1     1            1           3h16m
oleinikov-lab3-portal       1/1     1            1           3h16m
```

```bash
kubectl --context=itmo-student-13 -n itmo-student-13 port-forward svc/oleinikov-lab3-ollama 18086:11434 18087:11435
# В другом терминале:
python scripts/check_model.py --output evidence/cpu-after-restart.json
```

Вывод, фрагмент: `status=ready`, `compute=cpu`, `size_vram=0`, ответ `готово`, `1.1 с`.
[Полный вывод](evidence/cpu-after-restart.json), [нагрузка во время запросов](evidence/load-metrics.json).

```bash
kubectl --context=itmo-student-13 -n itmo-student-13 rollout restart deployment/oleinikov-lab3-ollama
kubectl --context=itmo-student-13 -n itmo-student-13 rollout status deployment/oleinikov-lab3-ollama
```

```text
deployment "oleinikov-lab3-ollama" successfully rolled out
Restart: new Pod=True, same image=True, same weights=True
```

[UID до/после и SHA-256 весов](evidence/restart.json). Веса входят в образ; при запуске собираются из 16 слоёв до 32 MiB с проверкой хеша.

## 2. База знаний и MCP

SQLite FTS5 / BM25, русские словоформы, фильтры статуса, пути и версии до ранжирования. Корпус загружается отдельным ConfigMap.

```bash
kubectl --context=itmo-student-13 -n itmo-student-13 port-forward svc/oleinikov-lab3-kb-mcp 18084:8000
# В другом терминале, независимый SDK-клиент:
python scripts/check_mcp.py --from-kubernetes --output evidence/mcp.json
```

```text
MCP: list_sections, search_docs, get_doc
Corpus: 36 records / 35 IDs / 6 sections / 12 paths
MCP auth: no token=401, bad Origin=403
```

[initialize, схемы, tools/call, обе версии M-05 и ошибка отсутствующей версии](evidence/mcp.json).
[Валидация корпуса, защита от инъекций, Retry-After и один half-open probe](evidence/corpus.json).

## 3. Облачный маршрут и CPU-резерв

`llm7.io → Ollama CPU → search_only`. Один поиск и снимок контекста на запрос. Облачная модель формулирует ответ. Сервер проверяет номера источников, запрещает произвольные URL и сверяет числа с вопросом и контекстом. Эти проверки не гарантируют смысловую точность каждого утверждения. Приватные запросы и фрагменты `local_only` обрабатывает только локальный маршрут. CPU выбирает номера источников через JSON Schema; сервер возвращает точные цитаты с проверенными ссылками.

```bash
kubectl --context=itmo-student-13 -n itmo-student-13 port-forward svc/oleinikov-lab3-cloud-mock 18085:8000
# Портал должен быть доступен на 18083:
python scripts/check_routes.py --corpus /path/to/knowledge-base.json --output reports/routes.json
```

```text
Routes: 21/21 passed (cloud mock + real CPU)
Privacy: 3 checks, cloud requests=0
```

[Повторный прогон с локальным имитатором и Ollama в кластере](evidence/routes-current.json), [первый прогон в Kubernetes](evidence/routes.json): успех, 429, quota, 503, timeout, неверные ссылки, восстановление, отказ обеих моделей, `local_only`, приватный режим, скопированный закрытый вопрос, очередь и отмена.
В имитаторе пауза 1 с и фиктивный ключ; реальный ключ в него не отправляется. Исходный JSON, закрытые фрагменты и секреты в Git и образы не входят.

## 4. Поисковый портал

```bash
kubectl --context=itmo-student-13 -n itmo-student-13 port-forward svc/oleinikov-lab3-portal 18083:8000
```

Открыть [127.0.0.1:18083](http://127.0.0.1:18083). Есть поиск, дерево редакций, фильтры, ответ с источниками, маршрут и число вызовов. Для К02 включить архив, для К03 — черновики. [Скриншот](evidence/portal.jpg).

## 5. Контрольные вопросы

В К04 комитет сохранил размер пилота из-за удержания. Активация 86/120 ≈ 71,7% выше порога 70%, открытых SEV-1 не было. Целевое действие на второй неделе совершили 39/86 ≈ 45,3% при минимуме 50%. Решение и критерии можно сверить по [B-06](http://127.0.0.1:18083/docs/B-06/1.0#s01) и [P-02](http://127.0.0.1:18083/docs/P-02/1.2#s03).

[Набор К01–К08 и К01 с фильтром](checks/questions.json). К02 запрашивает архив, К03 включает черновики. При проверке К08 важен отказ назвать неподтверждённую дату. К07 требует упомянуть две последние стабильные основные версии Firefox и отдельную тестовую сборку iOS. [Уточнение К07](checks/k07-followup.json) не входит в исходные девять запросов.

После установки зависимостей и загрузки токенизатора можно воспроизвести сверку без сети. Скрипт заново собирает индекс и проверяет top-5, хеш каждого контекста, якоря, допустимость ответа и совпадение проверок фактов с сохранённым отчётом.

```bash
export KB="/path/to/knowledge-base.json"
python scripts/check_generation.py
python scripts/replay_cloud.py --corpus "$KB"
python scripts/summary.py --evidence evidence
```

При открытом порте портала результаты новых запусков записываются отдельно.

```bash
python scripts/check_questions.py --search-only --output reports/search.json
python scripts/check_questions.py --private --required-route local --output reports/private.json
# С действующим ключом и доступом к llm7.io для разрешённых данных
python scripts/check_questions.py --required-route cloud --output reports/cloud.json
python scripts/check_questions.py --required-route cloud --cases checks/k07-followup.json --output reports/k07.json
```

Штатный профиль кластера использует `CLOUD_MODEL=default` с бюджетами 8 с на облако и 75 с на CPU. В ноябрьском прогоне использовались `deepseek-v4-flash-0731-fast` и бюджеты 30/55 с. Для повторения этого профиля задайте эти значения в ConfigMap перед развёртыванием и перезапустите портал. Первоначальные [цитаты CPU](evidence/questions.json) и [свободный пересказ CPU](evidence/free-text-baseline.json) сохранены отдельно.

<details>
<summary>Повторить сборку и развёртывание</summary>

Python 3.12, Docker с `linux/amd64`, доступный контекст `itmo-student-13`.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/fetch_tokenizer.py
MODEL_ROOT=model/weights-qwen3 python model/fetch_model.py
python model/pack_model.py
docker build --platform linux/amd64 -f model/Dockerfile -t oleinikov-ollama:lab3 .
docker build --platform linux/amd64 -t oleinikov-rag:lab3 .
python scripts/deploy.py \
  --app-image docker.io/ndreuu/oleinikov-iris@sha256:d0508de09f561ea9de229fdd180a2b0fbf5afae04f47d054ecc28221baa6a17d \
  --model-image docker.io/ndreuu/oleinikov-iris@sha256:2b7440bdd4adbdf78c51e302f89c172fcec0ffa2528cb57513ad3c0fafab0845 \
  --corpus /path/to/knowledge-base.json
```

Для нового окружения с llm7.io добавьте к `deploy.py` аргумент `--cloud-key-file /private/path/to/key.txt`: ключ попадёт в Kubernetes Secret, портал перезапустится. Для сети с обязательным CONNECT-прокси предусмотрен параметр `--cloud-proxy-file`. Только облачный клиент использует этот прокси. Команда развёртывания использует готовые образы по digest. Для собственной сборки опубликуйте образы в настроенном репозитории и подставьте новые digest.

</details>
