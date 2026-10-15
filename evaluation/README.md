Для новой локальной проверки без API-ключа см. [GameMatch-checks.md](../GameMatch-checks.md). Ниже сохранены команды облачного варианта.

# Проверка поиска GameMatch AI

Команды выполняются из корня проекта в отдельном окружении Python. Для офлайн-сравнения достаточно NumPy. В PowerShell задайте `$env:GAMEMATCH_OFFLINE="1"` и `$env:OPENBLAS_NUM_THREADS="1"`.

```powershell
python -m unittest discover
python evaluation/evaluate.py --testset evaluation/testset_100.json --json evaluation/repeat.json
python evaluation/strict.py --out evaluation/strict_repeat.json
```

Для сравнения со старой версией распакуйте её отдельно и укажите `python evaluation/strict.py --engine ../original/gamematch-ai --out evaluation/before_repeat.json`. Установите requests для исходного проекта. В контрольном запуске импорт requests перенесён внутрь обращения к Ollama. Расчёт релевантности не менялся. Для старого каталога перед запуском evaluate.py задайте GAMEMATCH_DATA с полным путём к исходному games_steam.csv.

## Проверка чат-модели

Создайте отдельное окружение Python 3.11. Установите `python -m pip install -r requirements-ragas.txt`. Снимите GAMEMATCH_OFFLINE и задайте GAMEMATCH_LLM_API_KEY и GAMEMATCH_LLM_MODEL в локальном .env. Для совместимого API нужен GAMEMATCH_LLM_BASE_URL. Для локального сервера задайте GAMEMATCH_LLM_PROVIDER=ollama и укажите имя установленной модели. Для проверки одного запроса запустите `python evaluation/live.py --limit 1`.

Скрипт ждёт JSON от модели на этапах разбора запроса и объяснения. Он завершается с ошибкой при шаблонной или смешанной выдаче, пустом JSON и неполной пятёрке. Успех подтверждает обмен с моделью, но не гарантирует качество.

## RAGAS

Для судьи и эмбеддингов нужен OPENAI_API_KEY. RAGAS_JUDGE по умолчанию gpt-4o. Желательно использовать отдельную от рекомендателя модель. Если задан OPENAI_API_KEY, приложение может отправить весь каталог для эмбеддингов при первом запуске. Учитывайте передачу данных и расходы API.

```powershell
python evaluation/live.py --ragas --limit 1 --out evaluation/pilot.json
python evaluation/live.py --ragas --limit 120 --out evaluation/full.json
```

Вторая команда предназначена для запуска после проверки пилота. Сохраняются запросы, ответы, карточки контекста без сгенерированных объяснений и четыре оценки RAGAS. Faithfulness проверяет опору ответа на контекст, ResponseRelevancy — соответствие вопросу, LLMContextPrecisionWithReference и LLMContextRecall — точность и полноту контекста по эталону. Описания требований берутся из сценария. Это слабее ручных эталонных ответов. Для экспертного прогона передайте --cases с полем reference в каждом сценарии. Сценарий должен содержать id и messages. Каждая успешная строка записывается сразу. Сверяйте количество строк с --limit.

Код интеграции не проверен с установленным RAGAS и живой моделью. В исходной оценке поле faithfulness обозначает локальную эвристику.

Документация [RAGAS 0.2.15](https://docs.ragas.io/en/v0.2.15/howtos/integrations/langchain/).

