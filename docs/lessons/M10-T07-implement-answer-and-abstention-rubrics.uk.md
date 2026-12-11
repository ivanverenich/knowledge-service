# M10-T07 — Реалізувати рубрики для Відповідей і утримання

English version: [M10-T07-implement-answer-and-abstention-rubrics.md](M10-T07-implement-answer-and-abstention-rubrics.md)

Завдання: [M10-T07 — Implement Answer and abstention rubrics](../curriculum/milestones/M10-evaluation-and-observability/M10-T07-implement-answer-and-abstention-rubrics.md)

## Що ви зробите

У M10-T06 ви оцінили пошук: чи знайшов він правильні фрагменти (Chunks)? Цей урок оцінює Відповідь (Answer), яку система з них написала. Ви пишете модуль, що тримає правила оцінювання Відповіді й перетворює оцінки на числа. Людина або, починаючи з M10-T09, модель читає кожну Відповідь і ставить їй рівні. Цей модуль звіряє рівні з кейсом і підсумовує їх.

Конкретний приклад. Кейс питає: «Скільки днів щорічної відпустки я маю і чи можна переносити дні?». Два очікувані твердження (expected claims): «24 дні на рік» і «до 5 невикористаних днів переносяться». Система відповідає: «У вас 20 днів на рік, і ви можете перенести до 5 днів». Вона цитує стару сторінку, де справді написано 20. Суддя ставить рівні, а модуль рахує:

| Питання про Відповідь | Рівень від судді | Оцінка | Чому |
|---|---|---|---|
| Правильність: чи збігається вона з очікуваними твердженнями? | none | 0 | головне, 20 днів, суперечить «24 дні» |
| Повнота: які очікувані твердження вона називає? | не названо, названо | 1/2 | вона каже про перенесення, але не про 24 дні |
| Вірність доказам: чи спирається вона на докази, які отримала? | full | 1 | цитована сторінка справді каже 20 і 5 |
| Утримання: чи відповіла вона саме тоді, коли мала? | не оцінюється суддею | правильна відповідь | кейс має відповідь, і система відповіла |

Відповідь водночас вірна доказам і хибна: вона точно переказала застарілу сторінку. Одне число «якості» це приховало б. Чотири окремі оцінки показують, де вада: у корпусі, а не в моделі.

Далі модуль усереднює оцінки за тими самими зрізами (slices), що й у M10-T06: усі українські Питання, усі питання про таблиці тощо. Коли суддя не зміг оцінити кейс, модуль так і каже й ніколи тихо не перетворює прогалину на число.

Цей урок містить код. Кроки 2–7 пишуть код і тести: невелику зміну в модулі метрик пошуку, один новий модуль і його файл тестів. Крок 1 — читання й прогноз. Крок 8 додає розділ документації, а крок 9 запускає перевірки, навмисно ламає код і записує докази. Тут ніщо не звертається до бази даних, мережі чи платної моделі.

| Що просить завдання | Де це зроблено |
|---|---|
| Сформулювати інваріант, очікувану відмову і хто відповідає за повтори та авторизацію | Крок 1; блок 8 нижче |
| Структуровані судження про правильність, повноту, вірність доказам і утримання | Блоки 1–3; кроки 4 і 5 |
| Детермінована перевірка | Блоки 3, 5 і 7; крок 6 |
| Політика для відсутніх оцінок | Блок 4; крок 5 |
| Оцінені вручну фікстури покривають кожен рівень рубрики й кожне правило агрегації | Крок 7 |
| Тести успіху, меж і типізованих відмов | Кроки 3 і 7; блок 7 |
| Артефакти мають версію; жодних зовнішніх викликів; повторний прогін явний | Блоки 5 і 8 |
| Що спростувало б дизайн | Питання для роздумів 7 |

Терміни, які знадобляться:

- **Рубрика** (rubric): записані правила, за якими працює суддя, — короткий опис для кожного рівня. Як схема оцінювання, яку вчитель дає кожному екзаменаторові, щоб двоє екзаменаторів оцінювали однаково.
- **Рівень** (level): одна з трьох оцінок для питання рубрики: none, partial, full. Вони дають 0, 1/2 і 1.
- **Суддя** (judge): той, хто читає Відповідь і ставить рівні. Сьогодні людина; з M10-T09 також модель.
- **Судження** (judgment): те, що суддя передає для одного кейсу: що вирішила система (відповісти чи утриматися) і рівні.
- **Очікуване твердження** (expected claim): одне твердження, яке робить правильна Відповідь, записане у випущеному кейсі (M10-T01). «24 дні на рік» — одне з них.
- **Правильність** (correctness): чи збігається Відповідь з очікуваними твердженнями?
- **Повнота** (completeness): які з очікуваних тверджень називає Відповідь?
- **Вірність доказам** (faithfulness): чи кожне твердження Відповіді спирається на докази (Evidence), які вона отримала? Відповідь може бути вірною доказам і все одно хибною, як вище.
- **Утримання** (abstention): система відмовляється відповідати («У документах недостатньо інформації, щоб відповісти.»). Його збудував M06.
- **Зайве утримання** (over-abstention): система утрималася на питанні, на яке корпус може відповісти. **Непідкріплена відповідь** (unsupported answer): система відповіла на питання, на яке корпус відповісти не може.
- **Відсутня оцінка** (missing): рівень, який суддя мав поставити, але не поставив, бо збився або його не спитали.
- **Не застосовується** (not applicable): питання, яке не стосується цієї Відповіді, наприклад правильність утримання.
- **Відбиток** (fingerprint): SHA-256 точних слів рубрики. Змініть одне слово — і відбиток зміниться.

## Перш ніж почати

Цей розділ пояснює кожне рішення, від якого залежить код. Кожен блок показує конкретну ситуацію, що йде не так без цього рішення і що натомість робить код.

### 1. Чотири окремі питання, а не одна оцінка «якості»

Модуль ставить кожній Відповіді чотири питання й ніколи їх не зливає. Цей блок показує, чому одне злите число вводить в оману.

**Ситуація.** Кейс про відпустку з розділу «Що ви зробите». Система відповіла «20 днів» за застарілою сторінкою, яка досі лежить у корпусі.

**Що сказала б одна оцінка.** Припустімо, суддя ставить одну загальну оцінку, «partial». Ви бачите, що оцінка впала після релізу, і починаєте міняти промпт. Але модель зробила свою роботу: вона точно переказала свої докази. Вада — у застарілій сторінці корпусу, і показують це лише окремі оцінки.

| Візерунок | На що він вказує |
|---|---|
| правильність низька, вірність доказам висока | самі докази хибні чи застарілі: корпус або пошук |
| правильність висока, вірність доказам низька | модель відповіла з власної пам'яті, а не з доказів |
| правильність висока, повнота низька | Відповідь правильна, але пропускає очікувані твердження |
| багато зайвих утримань | система відмовляється надто легко: пороги або пошук |

**Прихований факт.** Правильність порівнює Відповідь з очікуваними твердженнями кейсу, які людина звірила з поточним корпусом. Вірність доказам порівнює її з доказами, які Відповідь отримала в цьому запуску. Це два різні еталони, тож вони можуть розходитися.

**Наскільки це погано тут.** Приватний корпус навмисно має застарілі копії (сторінки з назвою «Видалити…», M10-T02). Без окремих оцінок кожна Відповідь, збудована на такій сторінці, виглядала б як помилка моделі.

**Виправлення.** Кожне судження має окреме поле для кожного питання:

```python
# Was (imagined): one grade, no way to tell why.
judgment = {"quality": "partial"}

# Became: one field per question.
AnswerJudgment(
    Decision.ANSWER,
    correctness=Level.NONE,
    completeness=(False, True),
    faithfulness=Level.FULL,
)
```

Правильність і вірність доказам мають три рівні. Повнота інша: суддя позначає кожне очікуване твердження як назване чи ні, у порядку тверджень кейсу, а оцінка — це частка названих. Два з трьох названих дають 2/3. Це точніше за рівень і не потребує окремого правила «скільки — це partial».

Аналогія: звіт техогляду авто окремо перелічує гальма, фари й шини. «Авто: 6 з 10» не підкаже механікові, що лагодити.

### 2. Утримання рахують, а не оцінюють

Четверте питання, «чи відповіла система саме тоді, коли мала?», зовсім не потребує судді. Цей блок показує, як воно рахується і чому має два показники замість одного.

**Ситуація.** Запуск на dev має 10 кейсів: 8 з відповіддю і 2 без відповіді. Порівнюють дві версії системи.

| | Версія A: завжди відповідає | Версія B: утримується частіше |
|---|---|---|
| кейс з відповіддю, відповіла (правильна відповідь) | 8 | 7 |
| кейс з відповіддю, утрималася (зайве утримання) | 0 | 1 |
| кейс без відповіді, утрималася (правильне утримання) | 0 | 2 |
| кейс без відповіді, відповіла (непідкріплена відповідь) | 2 | 0 |
| одне число «точності» | 8/10 | 9/10 |
| частка зайвих утримань (з 8 кейсів з відповіддю) | 0 | 1/8 |
| частка непідкріплених відповідей (з 2 кейсів без відповіді) | 1 | 0 |

**Прихований факт.** Два види помилок мають різну ціну й різні знаменники. Версія A вигадує відповідь щоразу, коли корпус її не має: частка непідкріплених відповідей дорівнює 1. Одна точність 8/10 робить це майже нормальним, бо кейсів без відповіді мало.

**Наскільки це погано тут.** Непідкріплена відповідь — це помилка, якій користувачі довіряють найменше: вона звучить упевнено, а за нею нічого немає. Одне злите число дозволило б релізу проміняти чесність на охоплення, і ніхто б не помітив.

**Виправлення.** Результат випливає з двох фактів, які модуль уже має: рішення системи й мітки «чи має кейс відповідь». M06 уже назвав чотири результати в `CaseOutcome` (у `answering/abstention.py`), тож модуль повторно використовує цей тип. Кожен зріз звітує чотири лічильники й дві частки, кожну — за своїм видом кейсів. Частка без жодного кейсу свого виду — це `None`, а не 0.

```python
def _outcome(answerable: bool, answered: bool) -> CaseOutcome:
    if answerable:
        return CaseOutcome.CORRECT_ANSWER if answered else CaseOutcome.OVER_ABSTENTION
    return (
        CaseOutcome.UNSUPPORTED_ANSWER if answered else CaseOutcome.CORRECT_ABSTENTION
    )
```

Жоден суддя не може тут помилитися, бо жодного суддю не питають.

Аналогія: димовий датчик перевіряють двома способами: чи дзвонить, коли є дим, і чи мовчить, коли диму немає. Одна спільна оцінка сховала б датчик, що дзвонить постійно.

### 3. Що до якої Відповіді застосовується

Не кожне питання має сенс для кожної Відповіді. Цей блок показує правило і чому судження, яке його порушує, відхиляють, а не ігнорують.

**Правило.**

| Система... | кейс з відповіддю | кейс без відповіді |
|---|---|---|
| відповіла | правильність, повнота, вірність доказам | лише вірність доказам |
| утрималася | нічого | нічого |

Утримання не має тексту, який можна оцінити. Відповідь на кейс без відповіді не має очікуваних тверджень для порівняння, тож застосовується лише вірність доказам; сам факт, що система відповіла, уже пораховано як непідкріплену відповідь.

**Що стається без перевірки, крок за кроком.** Модель-суддя неправильно читає інструкції й ставить утриманням «правильність: full», маючи на увазі «утриматися було правильно».

| Момент | Передані судження | Середня правильність |
|---|---|---|
| оцінено 4 Відповіді | 1, 1/2, 0, 1/2 | 1/2 |
| 4 утримання теж оцінено «full» | додано 1, 1, 1, 1 | 3/4 |

Система не покращилася. Середнє виросло на чверть через помилку судді.

**Прихований факт.** Середнє не знає, звідки взялися його числа. Кожне число, що потрапило в нього, рахується, чи означає воно те, що написано в стовпці, чи ні.

**Виправлення.** `score_answer` визначає, які питання застосовуються, і відхиляє помилки в обидва боки через `InvalidJudgment`: рівень там, де жоден не застосовується, і відсутність рівня (`None`) там, де він потрібен. «Рівня немає, бо суддя збився» — це не `None`, а `Missing` (блок 4).

```python
applies = (answered and answerable, answered and answerable, answered)
values = (judgment.correctness, judgment.completeness, judgment.faithfulness)
for name, value, needed in zip(_DIMENSIONS, values, applies, strict=True):
    if needed and value is None:
        raise InvalidJudgment(f"{where}: {name} applies and needs a level")
    if not needed and value is not None:
        raise InvalidJudgment(f"{where}: {name} does not apply here")
```

Аналогія: в екзаменаційному бланку студента, який не з'явився на іспит, немає клітинки для оцінки. Екзаменатор, що вписав туди оцінку, помилився, і деканат повертає бланк.

### 4. Відсутня оцінка — не нуль і не схована

Суддя може збитися. Цей блок показує, що кожен спосіб обробки цього робить з числами, і яку політику обирає модуль.

**Ситуація.** Запуск на 10 кейсах з відповіддю, на всі система відповіла. Модель-суддя оцінює їх по одному; у запуску є ліміт витрат (обидва збудують M10-T09 і M10-T11).

| Момент | Запускач | Суддя | Що містять оцінки |
|---|---|---|---|
| 10:00 | питає кейси 1–7 | 6 оцінено full, 1 оцінено partial | 7 рівнів |
| 10:02 | питає кейс 8, найважчий | перевищує час очікування | кейс 8: `Missing.JUDGE_FAILED` |
| 10:03 | досягнуто ліміту витрат | про 9 і 10 його не питають | кейси 9, 10: `Missing.NOT_JUDGED` |

Сім оцінених кейсів разом дають 6 + 1/2 = 13/2.

| Політика | Звітована правильність | У що вірить читач |
|---|---|---|
| тихо відкинути відсутні | 13/2 ÷ 7 = 13/14 ≈ 0.93 | система чудова |
| тихо вважати відсутні нулем | 13/2 ÷ 10 = 13/20 = 0.65 | система погіршилася; наступного тижня суддя працює, і «покращення» фальшиве |
| цей модуль | mean 13/14, floor 13/20, оцінено 7, відсутні 3 | 7 кейсів чудові, 3 невідомі, правда між 0.65 і 1 |

**Прихований факт.** Суддя збивається не випадково. Він перевищує час на довгих, складних Відповідях, а ліміт витрат обрізає те, що йде останнім. Тож відсутні кейси рідко бувають чесною вибіркою, і середнє за рештою схиляється до оптимізму.

**Наскільки це погано тут.** M10-T13 перетворить ці числа на релізні бар'єри. Бар'єр, що бачить лише середнє, пропустив би запуск, де суддя оминув складні кейси. Бар'єр, що бачить нулі, завалив би добру систему, бо в судді був поганий день.

**Виправлення.** Кожен підсумок виміру (dimension) звітує п'ять речей: скільки кейсів оцінено, відсутні й не застосовуються; середнє `mean` за оціненими кейсами; і нижню межу `floor`, що рахує кожен відсутній кейс як 0. Нижня межа — найгірше, якою може бути правда. Зріз, де нічого не оцінено й нічого не відсутнє, звітує `None` для обох, ніколи не 0, як у M10-T06. Чи може пройти запуск із відсутніми оцінками, вирішує урок про пороги (M10-T13); цей модуль лише робить так, щоб прогалину неможливо було не помітити.

```python
def _summary(values: list[Score]) -> DimensionSummary:
    judged = [value for value in values if type(value) is Fraction]
    missing = sum(1 for value in values if type(value) is Missing)
    total = sum(judged, Fraction(0))
    return DimensionSummary(
        judged=len(judged),
        missing=missing,
        not_applicable=len(values) - len(judged) - missing,
        mean=total / len(judged) if judged else None,
        floor=total / (len(judged) + missing) if judged or missing else None,
    )
```

`Missing` має дві причини: `JUDGE_FAILED` (спитали, корисної відповіді немає) і `NOT_JUDGED` (не спитали). Тут обидві рахуються однаково; різниця підказує запускачеві, що повторити.

Аналогія: середній бал класу, коли загубилися три роботи. Ви пишете «середнє 27 перевірених робіт, 3 роботи загублено», а не середнє, яке вдає, ніби в класі 27 учнів, і не таке, що ставить трьом учням нуль.

### 5. Рубрика з версією і відбитком

Суддя читає слова рубрики, тож слова — частина вимірювання. Цей блок показує, як тиха правка зламала б порівняння і як модуль цьому запобігає.

**Ситуація.** У січні рівень правильності «partial» звучить: «The main point agrees with the expected claims, but a detail is wrong.» У березні хтось робить його суворішим: «...but a detail is wrong or missing.» Більше нічого не змінюється.

| Момент | Слова рубрики | Відповідь, що пропускає деталь | Середня правильність |
|---|---|---|---|
| січневий запуск | «a detail is wrong» | full | 0.85 |
| березневий запуск, та сама система | «a detail is wrong or missing» | partial | 0.78 |

Система не змінилася, а оцінка впала. Будь-хто, порівнюючи два запуски, звинуватив би останній реліз.

**Прихований факт.** Оцінка має сенс лише разом з точними правилами, які її дали. Дві оцінки за різними правилами не можна порівнювати, навіть коли код, що їх підсумовує, однаковий.

**Виправлення.** Три частини, той самий підхід, що й у промпті генерації кейсів у M10-T04:

- `RUBRIC_VERSION = "answer-rubric/1"` називає слова. Кожне судження несе версію, за якою його зроблено, а судження з іншою версією відхиляють.
- `RUBRIC_SHA256` — це SHA-256 слів і версії, обчислений під час завантаження модуля. Тест закріплює обидва значення. Змініть слово без нової версії — і цей тест впаде.
- `RUBRIC` доступний лише для читання. Звичайний dict міг би змінити будь-який код у процесі вже після обчислення відбитка, і відбиток цього не помітив би. `MappingProxyType` загортає dict у представлення лише для читання: читати можна, будь-який запис викликає `TypeError`.

```python
# Was: a plain dict; any code could edit it at run time.
RUBRIC = {"correctness": {"full": "..."}}
RUBRIC["correctness"]["full"] = "Anything goes."  # accepted, nobody notices

# Became: read-only at both levels.
RUBRIC = MappingProxyType({"correctness": MappingProxyType({"full": "..."})})
RUBRIC["correctness"]["full"] = "Anything goes."  # TypeError
```

Судження моделі-судді з M10-T09 будуватимуться з `RUBRIC`, тож саме ці слова вона й читатиме.

Аналогія: картка рецепта з номером видання. Якщо хтось міняє «дрібка солі» на «ложка солі», це має стати виданням 2, інакше ніхто не зрозуміє, чому суп смакує інакше.

### 6. Ті самі зрізи, що й у пошуку, з однієї функції

Оцінкам Відповідей потрібні ті самі зрізи, що й оцінкам пошуку, щоб звіт міг показати їх поруч. Цей блок показує невелику зміну в модулі з M10-T06, яка це уможливлює.

**Ситуація.** Модуль M10-T06 має приватну допоміжну функцію `_memberships`, що перелічує зрізи, до яких належить один кейс. Новому модулю потрібен саме цей список.

**Рішення.** Копія функції дозволила б двом спискам розійтися: хтось додає зріз в один модуль і забуває про інший, і два звіти вже не збігаються рядок у рядок. Імпорт приватного імені з іншого модуля порушує правило проєкту, що імена з `_` лишаються всередині свого модуля. Тож ви перейменовуєте її на `slice_names`, робите публічною і змушуєте спершу перевірити кейс, бо публічна функція не повинна довіряти своєму входу.

```python
# Was: private, and trusted its input.
def _memberships(case: EvaluationCase) -> frozenset[str]:

# Became: public, and checks the case first.
def slice_names(case: EvaluationCase) -> frozenset[str]:
    """The names in `SLICES` of every slice the case belongs to."""
    _check_case(case)
```

`SLICES` (фіксований список із 18 назв) уже публічний, тож обидва модулі звітують ті самі 18 зрізів у тому самому порядку.

### 7. Ворожий вхід: що знайшла змагальна перевірка

Перш ніж писати цей посібник, прототип атакував незалежний рецензент. Він не знайшов жодної хибної оцінки для кейсу, який збудував завантажувач набору даних. Але знайшов збої, коли завантажений кейс чи судження змінювали згодом, — саме від цього модуль обіцяє захищати. Цей блок показує головну знахідку, а потім коротко решту.

**Головна знахідка: спорожніле поле.** І `EvaluationCase`, і `AnswerJudgment` — заморожені dataclass зі `slots=True`. «Заморожений» блокує `case.claims = ...`, але не низькорівневий `object.__delattr__(case, "claims")`.

| Крок | Що робила перша версія | Що сталося насправді |
|---|---|---|
| 1 | `object.__delattr__(judgment, "decision")` | слот тепер порожній |
| 2 | `type(judgment) is AnswerJudgment` | істина: це все ще той клас |
| 3 | прочитати `judgment.decision` | `AttributeError`, а не `AnswerScoringError` |

**Прихований факт.** Зі `slots=True` кожне поле — фіксований слот на об'єкті, і його видалення лишає слот порожнім. Читання порожнього слота викликає `AttributeError`. Перевірка типу дивиться лише на клас, тож вона проходить.

**Виправлення, було і стало.** Прочитати кожне поле в одному `try` і перетворити `AttributeError` на власну помилку модуля:

```python
# Was: fields read one by one, any of them could raise AttributeError.
if type(judgment.decision) is not Decision: ...

# Became: read once, inside a try.
try:
    decision = cast(object, judgment.decision)
    ...
except AttributeError:
    raise InvalidJudgment(f"{where}: a field of the judgment is gone") from None
```

`from None` прибирає початкову помилку з трасування, тож її повідомлення не може потрапити в журнал.

Інші знахідки, і що ми робимо тепер. Перші три вже були в перевірці пошуку з M10-T06, тож крок 2 виправляє їх там, і обидва модулі отримують виправлення:

- **Мова, що бреше.** `evidence_language` перевіряли лише через `in`. Об'єкт може заявляти, що дорівнює "en", і водночас друкуватися як будь-що, тож кейс міг потрапити в жоден зріз напряму або в хибний, без жодної помилки. Тепер це має бути саме `Language`.
- **Розбіжність з міткою відповіді.** Ніщо повторно не перевіряло, що кейс з відповіддю має мову доказів, а кейс без відповіді — не має. Змінений кейс рахувався в хибному зрізі напряму. Тепер мітка відповіді, докази й мова мусять узгоджуватися.
- **ID кейсу з текстом.** Повідомлення про помилки кажуть «case <ID>». ID кейсу, замінений на текст твердження, поклав би цей текст у повідомлення. Тепер ID має відповідати правилу завантажувача: малі слова через дефіс, щонайбільше 64 символи.
- **Не той тип помилки.** Третій виклик `slice_names` у новому модулі не був обгорнутий, тож назовні виходила `InvalidCase` модуля пошуку замість `AnswerScoringError`. Тепер кожна перевірка кейсу йде через одну функцію, `_check_case`, яка її перетворює.
- **Змінювана рубрика.** Блок 5: `RUBRIC` тепер лише для читання.

Кожна знахідка має регресійний тест у кроках 3 і 7, і кожен із цих тестів падав на першій версії.

### 8. Інваріант, очікувана відмова і відповідальні

Завдання просить сформулювати це до редагування. Ось вони для цього уроку, щоб у кроці 1 ви могли звірити з ними власну версію.

- **Інваріант.** Для одного поділу (split) випущеного набору даних, одного судження на кейс і версії рубрики `answer-rubric/1` оцінки залежать лише від рішень, рівнів і міток кейсів. Той самий вхід завжди дає точно рівні дроби, кожна оцінка між 0 і 1, відсутній рівень ніколи не потрапляє в `mean` і завжди потрапляє у `floor` та лічильник `missing`, а утримання ніколи не береться від судді.
- **Очікувана відмова.** Помилка того, хто викликає: судження, що не пасує до свого кейсу, інша версія рубрики, відсутнє судження, кейси з обох поділів. Кожна викликає підклас `AnswerScoringError`, що називає лише ID кейсів і кількості.
- **Повтори.** Тут їх немає. Оцінювач — чиста функція: без мережі, бази даних і годинника. Повтор невдалого виклику судді належить адаптерові судді (M10-T09); суддя, що здався, передає `Missing.JUDGE_FAILED`, а запуск, зупинений бюджетом, передає `Missing.NOT_JUDGED` (M10-T11). Повторний прогін тих самих суджень дає ті самі оцінки.
- **Авторизація.** Не тут. Запускач ставить кожне Питання від імені читача кейсу (M10-T11), а пошук стежить, що цей читач може бачити (M07). Витоки рахують метрики цитувань і безпеки (M10-T08, M10-T13).
- **Вартість і затримка.** Тут їх немає. Токени й час судді записують M10-T09 і M10-T12.

## Крок 1 — Прочитати й спрогнозувати

**У цьому кроці коду немає.** Ви читаєте код, на якому будується урок, і записуєте свої очікування, щоб потім порівняти.

Спершу закомітьте M10-T06, якщо він досі лише в індексі (`git status`), щоб diff цього уроку лишився окремим. Потім прочитайте, у такому порядку:

- `src/knowledge_service/answering/abstention.py`: `Decision`, `CaseOutcome` і `classify`. Новий модуль повторно використовує перші два й повторює логіку третього.
- `src/knowledge_service/evaluation_datasets.py`: `Claim`, `EvaluationCase` і `_check_answerability`. Зверніть увагу, що `claims` порожній саме тоді, коли кейс не має відповіді.
- `src/knowledge_service/evaluation_retrieval_metrics.py`: `SLICES`, `_memberships`, `_check_case` і `score_run`. Новий модуль має ту саму форму.

Потім запишіть у чернетку для файла доказів:

1. Інваріант, очікувану відмову й відповідальних своїми словами (звірте з блоком 8).
2. Свій прогноз для запуску з чотирьох кейсів з відповіддю: кейс 1 — відповіла, правильність full; кейс 2 — відповіла, правильність відсутня; кейс 3 — відповіла, правильність none; кейс 4 — утрималася. Які середнє й нижня межа правильності, скільки кейсів оцінено, відсутні й не застосовуються, і яка частка зайвих утримань? (Відповідь у кінці кроку 7.)

**Перевірка:** ви можете, не підглядаючи, пояснити, чому кейс 4 для правильності «не застосовується», а не «відсутній».

## Крок 2 — Спільні зрізи й суворіша перевірка кейсу в метриках пошуку

**Крок з кодом.** Ви змінюєте `src/knowledge_service/evaluation_retrieval_metrics.py` у чотирьох місцях.

**Простими словами.** Оцінювач пошуку вже знає, до яких груп належить кейс; ви відкриваєте цей список новому модулю. Ви також робите суворішою його перевірку «чи змінили кейс після завантаження?», щоб обидва оцінювачі відхиляли змінені кейси з блоку 7. Самі оцінки пошуку не змінюються.

| Зміна | Що вона робить |
|---|---|
| два нові імпорти | `re` для правила ID кейсу; `MAX_NAME_CHARACTERS` і `Answerability` з модуля набору даних |
| `_CASE_ID` | правило завантажувача для ID кейсу як скомпільований шаблон |
| `_memberships` стає `slice_names` | публічна, спершу перевіряє кейс (блок 6) |
| `_check_case` ділиться на `_check_case` і `_intact` | умови переходять у `_intact`, яка повертає bool; `_check_case` перетворює спорожніле поле чи хибний результат на `InvalidCase` |

Спершу імпорти на початку файла стають такими:

```python
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import cast

from knowledge_service.evaluation_datasets import (
    MAX_NAME_CHARACTERS,
    Answerability,
    CaseKind,
    Difficulty,
    EvaluationCase,
    EvidenceReference,
    QueryClass,
    Split,
)
```

Далі додайте шаблон ID кейсу просто над `Ranking`:

```python
_CASE_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

Ranking = Sequence[EvidenceReference | None]
```

Шаблон повторює `_NAME` з `evaluation_datasets.py`, який там приватний. Змінений кейс відхиляється, якщо його ID не пройшов би завантажувач.

Потім перейменуйте `_memberships` на `slice_names`, дайте їй docstring і спершу перевірте кейс:

```python
def slice_names(case: EvaluationCase) -> frozenset[str]:
    """The names in `SLICES` of every slice the case belongs to."""
    _check_case(case)
    names = {
        "all",
        f"question:{case.question_language}",
        f"class:{case.query_class}",
        f"difficulty:{case.difficulty}",
        f"kind:{case.kind}",
    }
    # An unanswerable case has no evidence language, so no direction.
    if case.evidence_language is not None:
        names.add(f"direction:{case.direction}")
    return frozenset(names)
```

Оновіть її єдиний виклик у `score_run`:

```python
    members = {case.case_id: slice_names(case) for case in checked}
```

Насамкінець замініть `_check_case` цими двома функціями:

```python
def _check_case(case: EvaluationCase) -> None:
    # The loader checked the case, but a frozen dataclass can still be
    # changed with object.__setattr__; recheck every field scoring reads.
    if type(cast(object, case)) is not EvaluationCase:
        raise InvalidCase("every case must be an EvaluationCase")
    try:
        intact = _intact(case)
    except AttributeError:
        # object.__delattr__ can empty a field of a slotted dataclass.
        intact = False
    if not intact:
        raise InvalidCase("a case was changed after the dataset loaded it")


def _intact(case: EvaluationCase) -> bool:
    labels = (
        (case.split, Split),
        (case.question_language, Language),
        (case.query_class, QueryClass),
        (case.difficulty, Difficulty),
        (case.kind, CaseKind),
        (case.answerability, Answerability),
    )
    case_id = cast(object, case.case_id)
    found = cast(object, case.evidence_language)
    expected = cast(object, case.expected_evidence)
    answerable = case.answerability is Answerability.ANSWERABLE
    return (
        # The loader's rule for a case ID, so a message never repeats text.
        type(case_id) is str
        and len(case_id) <= MAX_NAME_CHARACTERS
        and _CASE_ID.fullmatch(case_id) is not None
        and all(type(value) is kind for value, kind in labels)
        and case.question_language in _LANGUAGES
        and (found is None or (type(found) is Language and found in _LANGUAGES))
        and type(expected) is tuple
        and all(_is_reference(item) for item in case.expected_evidence)
        and len(set(case.expected_evidence)) == len(case.expected_evidence)
        # An answerable case has evidence and its language; another, neither.
        and answerable == (found is not None) == bool(case.expected_evidence)
    )
```

У `_intact` нові три речі. ID кейсу має відповідати правилу завантажувача. `evidence_language` має бути саме `Language` ще до питання `in`, бо `in` викликає власний `==` об'єкта. Останній рядок — ланцюгове порівняння: `a == b == c` означає `a == b and b == c`, тож мітка відповіді, «має мову доказів» і «має очікувані докази» мусять узгоджуватися.

**Перевірка:** `uv run pytest tests/test_evaluation_retrieval_metrics.py -q` і далі друкує `57 passed`.

## Крок 3 — Протестувати суворішу перевірку кейсу

**Крок з кодом.** Ви додаєте регресійні тести для перших трьох знахідок блоку 7 у `tests/test_evaluation_retrieval_metrics.py`.

**Простими словами.** Ці тести змінюють завантажений кейс так, як це міг би зробити зловмисник чи помилка, і перевіряють, що оцінювач пошуку відхиляє його власним типом помилки й не повторює жодного тексту.

Додайте `Answerability` в наявний імпорт з `knowledge_service.evaluation_datasets` (тримайте імена за абеткою; ruff їх сортує). Потім додайте три записи в кінець списку параметрів `test_a_case_changed_after_loading_is_refused`, щоб список закінчувався так:

```python
        ("evidence_language", Language.UNKNOWN),
        # A case ID must follow the loader's rule: messages repeat it.
        ("case_id", PRIVATE_HEADING),
        # Answerability, evidence, and its language must still agree.
        ("evidence_language", None),
        ("answerability", Answerability.UNANSWERABLE),
    ],
)
```

Потім додайте ці два тести й допоміжний клас просто над `class _Exploding:`:

```python
class _LyingLanguage:
    """Hashes like "en" and equals everything, so `in` cannot tell."""

    def __hash__(self) -> int:
        return hash(Language.ENGLISH)

    def __eq__(self, other: object) -> bool:
        return True

    def __format__(self, spec: str) -> str:
        return PRIVATE_HEADING


def test_an_evidence_language_that_lies_is_refused() -> None:
    case = _changed(_case("lying", A), "evidence_language", _LyingLanguage())

    with pytest.raises(InvalidCase) as caught:
        score_run([case], {"lying": [A]})
    assert PRIVATE_HEADING not in str(caught.value)


@pytest.mark.parametrize(
    "field", ["case_id", "split", "answerability", "expected_evidence"]
)
def test_a_case_with_a_deleted_field_is_refused(field: str) -> None:
    case = _case("gone", A)
    object.__delattr__(case, field)

    with pytest.raises(InvalidCase):
        score_case(case, [A])
```

Об'єкт `_LyingLanguage` хешується як "en" і заявляє, що дорівнює всьому, тож стара перевірка `in _LANGUAGES` його пропускала. Його `__format__` повертає підкладений маркер — так він став би назвою зрізу.

**Перевірка:** `uv run pytest tests/test_evaluation_retrieval_metrics.py -q` друкує `65 passed`. Щоб побачити, як новий тест кусається, змініть `(type(found) is Language and found in _LANGUAGES)` на `found in _LANGUAGES`: падає `test_an_evidence_language_that_lies_is_refused`. Поверніть як було.

## Крок 4 — Почати новий модуль: рубрика, рівні, помилки й значення результатів

**Крок з кодом.** Ви створюєте `src/knowledge_service/evaluation_answer_rubrics.py` і пишете його першу частину: контракт, рубрику й типи, якими користуються всі наступні частини.

**Простими словами.** Ця частина записує схему оцінювання й форми того, що входить і виходить. Судження каже, що вирішила система і які рівні вона отримала. Оцінка кейсу перетворює рівні на числа. Підсумок зрізу тримає середні, кількість оцінених і відсутніх кейсів і лічильники утримань.

| Ім'я | Що воно тримає чи означає |
|---|---|
| `RUBRIC_VERSION` | `"answer-rubric/1"`, назва слів рубрики |
| `Level` | `NONE`, `PARTIAL`, `FULL` = 0, 1, 2 |
| `Missing` | `JUDGE_FAILED` або `NOT_JUDGED`: чому рівня, що застосовується, немає |
| `RUBRIC` | слова для кожного рівня, лише для читання (блок 5) |
| `RUBRIC_SHA256` | відбиток слів і версії |
| `Judged`, `Coverage`, `Score` | що може тримати одне поле; `None` завжди означає «не застосовується» |
| `AnswerScoringError` і чотири підкласи | один тип на кожен вид помилки того, хто викликає |
| `AnswerJudgment` | рішення, три оцінювані поля й версія рубрики |
| `AnswerScore` | один кейс: його результат утримання й три оцінки |
| `DimensionSummary` | лічильники оцінених, відсутніх, незастосовних; `mean`; `floor` (блок 4) |
| `AbstentionSummary` | чотири лічильники результатів і дві частки (блок 2) |
| `SliceSummary`, `AnswerScores` | один зріз; увесь запуск |

`Level` — це `IntEnum`, тож `Level.FULL == 2` істинне. Перевірки з кроку 6 використовують `type(value) is Level`, тож звичайне `2` чи `True` усе одно відхиляються.

Створіть файл з таким вмістом:

```python
"""Answer and abstention rubrics: how good each judged Answer of a run was.

A run asks every case of one split. For each case the caller hands over an
`AnswerJudgment`: whether the system answered or abstained, and the levels
a judge (a person now, a model from M10-T09) gave the Answer. This module
checks each judgment against its case and turns the judgments into scores.

What a caller can rely on:

- **One versioned rubric.** `RUBRIC` holds the words a judge reads for
  every level. `RUBRIC_VERSION` names them and `RUBRIC_SHA256`
  fingerprints them; a test pins both, so changing a word without a new
  version fails. A judgment made under another version is refused.
- **Four separate questions.** Correctness: does the Answer agree with the
  case's expected claims? Completeness: which expected claims does it
  state? Faithfulness: is every statement backed by the Evidence the
  Answer was given? Abstention: did the system answer exactly when the
  case is answerable? Abstention is never judged: it follows from the
  decision and the case's label.
- **What applies.** An abstention has no text to judge, so it carries no
  levels. An Answer to an unanswerable case has no expected claims, so
  only its faithfulness is judged. A judgment that gives a level where
  none applies, or none where one does, is refused.
- **Missing is not zero, and not hidden.** A judge can fail or never run;
  such a dimension is `Missing`. A summary's `mean` leaves it out, its
  `floor` counts it as 0, and both report how many were missing, so a
  judge that fails on the hard cases cannot quietly raise the mean.
- **Exact.** Every score and mean is a `Fraction`, so two runs with the
  same judgments give exactly equal numbers.
- **Per slice.** `score_answers` summarizes the same slices, in the same
  order, as the retrieval scores (`SLICES`).
- **Typed and quiet.** Bad input raises an `AnswerScoringError`, whose
  messages name case IDs and counts, never a Question or a claim.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum, StrEnum
from fractions import Fraction
from types import MappingProxyType
from typing import cast

from knowledge_service.answering.abstention import CaseOutcome, Decision
from knowledge_service.evaluation_datasets import (
    Answerability,
    Claim,
    EvaluationCase,
    Split,
)
from knowledge_service.evaluation_retrieval_metrics import (
    SLICES,
    RetrievalScoringError,
    slice_names,
)

RUBRIC_VERSION = "answer-rubric/1"


class Level(IntEnum):
    """How well an Answer meets one rubric question."""

    NONE = 0
    PARTIAL = 1
    FULL = 2


class Missing(StrEnum):
    """Why a dimension that applies has no level."""

    # The judge was asked and gave no usable level.
    JUDGE_FAILED = "judge_failed"
    # The judge was never asked, such as after a budget stop.
    NOT_JUDGED = "not_judged"


# Read-only, so no code in the process can change what a judge reads
# without a new version.
RUBRIC: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {
        "correctness": MappingProxyType(
            {
                "full": "Every statement agrees with the expected claims.",
                "partial": "The main point agrees with the expected claims,"
                " but a detail is wrong.",
                "none": "The main point contradicts the expected claims"
                " or answers another question.",
            }
        ),
        "completeness": MappingProxyType(
            {
                "covered": "The Answer states this expected claim,"
                " in any language or wording.",
                "not_covered": "The Answer does not state this expected claim.",
            }
        ),
        "faithfulness": MappingProxyType(
            {
                "full": "Every statement is backed by the Evidence"
                " the Answer was given.",
                "partial": "The main point is backed by the Evidence,"
                " but a detail is not.",
                "none": "The main point is not backed by the Evidence"
                " the Answer was given.",
            }
        ),
    }
)


def _rubric_sha256() -> str:
    canonical = json.dumps(
        {
            "version": RUBRIC_VERSION,
            "rubric": {name: dict(levels) for name, levels in RUBRIC.items()},
        },
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


RUBRIC_SHA256 = _rubric_sha256()

# What one dimension holds: a level, a reason it is missing, or None when
# it does not apply. Completeness holds one bool per expected claim.
Judged = Level | Missing | None
Coverage = tuple[bool, ...] | Missing | None
Score = Fraction | Missing | None
_DIMENSIONS = ("correctness", "completeness", "faithfulness")


class AnswerScoringError(ValueError):
    """Judgments or cases cannot be scored."""


class InvalidJudgment(AnswerScoringError):
    """A judgment does not fit its case or the rubric."""


class InvalidCase(AnswerScoringError):
    """A case is not an EvaluationCase as the dataset loader builds it."""


class JudgmentMismatch(AnswerScoringError):
    """The cases and the judgments do not pair up one to one."""


class MixedSplits(AnswerScoringError):
    """The cases of one run come from both `dev` and `test`."""


@dataclass(frozen=True, slots=True)
class AnswerJudgment:
    """What the system decided for one case, and the levels it was given.

    `completeness` holds, in the case's claim order, whether the Answer
    states each expected claim.
    """

    decision: Decision
    correctness: Judged = None
    completeness: Coverage = None
    faithfulness: Judged = None
    rubric_version: str = RUBRIC_VERSION


@dataclass(frozen=True, slots=True)
class AnswerScore:
    """The scores of one case: a Fraction from 0 to 1, Missing, or None."""

    case_id: str
    outcome: CaseOutcome
    correctness: Score
    completeness: Score
    faithfulness: Score


@dataclass(frozen=True, slots=True)
class DimensionSummary:
    """One dimension over one slice.

    `mean` averages the judged cases; `floor` counts each missing one as
    0. Both are None when nothing was judged or missing.
    """

    judged: int
    missing: int
    not_applicable: int
    mean: Fraction | None
    floor: Fraction | None


@dataclass(frozen=True, slots=True)
class AbstentionSummary:
    """How often the decision matched the case's label, over one slice.

    A rate is None when its slice holds no case of that kind.
    """

    correct_answers: int
    correct_abstentions: int
    over_abstentions: int
    unsupported_answers: int
    over_abstention_rate: Fraction | None
    unsupported_answer_rate: Fraction | None


@dataclass(frozen=True, slots=True)
class SliceSummary:
    """Every dimension and the abstentions over one slice."""

    name: str
    cases: int
    correctness: DimensionSummary
    completeness: DimensionSummary
    faithfulness: DimensionSummary
    abstention: AbstentionSummary


@dataclass(frozen=True, slots=True)
class AnswerScores:
    """Every case's scores and every slice's summary for one run of one split."""

    split: Split
    rubric_version: str
    cases: tuple[AnswerScore, ...]
    slices: tuple[SliceSummary, ...]
```

**Перевірка:** `uv run python -c "from knowledge_service.evaluation_answer_rubrics import RUBRIC_SHA256; print(RUBRIC_SHA256)"` друкує `a64888499e73c0e25f5246c693b847a9372fd7d1479f2e3708b29617dc722ebe`. Якщо друкується щось інше, якийсь символ у `RUBRIC` відрізняється від тексту вище.

## Крок 5 — Оцінити один кейс, потім цілий запуск

**Крок з кодом.** Ви додаєте функції оцінювання під значеннями результатів.

**Простими словами.** Для одного кейсу код визначає, які питання застосовуються, відхиляє судження, що не пасує, і перетворює кожен рівень на число: none, partial і full стають 0, 1/2 і 1, а повнота стає часткою названих тверджень. Для запуску він оцінює кожен кейс, а потім для кожного зрізу підсумовує числа, тримає відсутні окремо й рахує результати утримання.

| Функція | Що вона робить |
|---|---|
| `score_answer` | перевіряє один кейс і одне судження, застосовує правило блоку 3, повертає `AnswerScore` |
| `score_answers` | перевіряє запуск (один поділ, одне судження на кейс), оцінює кожен кейс, підсумовує кожен зріз |
| `_outcome` | чотири результати блоку 2 з двох булевих значень |
| `_level_score` | `Level` стає `Fraction(level, 2)`; `Missing` і `None` проходять без змін |
| `_coverage_score` | перевіряє один bool на твердження, повертає частку названих |
| `_slice`, `_summary`, `_rate` | лічильники, середні, нижні межі й частки для зрізу |

Додайте під `AnswerScores`, через два порожні рядки:

```python
def score_answer(case: EvaluationCase, judgment: AnswerJudgment) -> AnswerScore:
    """Check one judgment against its case and score it."""
    _check_case(case)
    where = f"case {case.case_id}"
    _check_judgment(where, judgment)
    answerable = case.answerability is Answerability.ANSWERABLE
    answered = judgment.decision is Decision.ANSWER
    # What applies: (correctness, completeness, faithfulness).
    applies = (answered and answerable, answered and answerable, answered)
    values = (judgment.correctness, judgment.completeness, judgment.faithfulness)
    for name, value, needed in zip(_DIMENSIONS, values, applies, strict=True):
        if needed and value is None:
            raise InvalidJudgment(f"{where}: {name} applies and needs a level")
        if not needed and value is not None:
            raise InvalidJudgment(f"{where}: {name} does not apply here")
    return AnswerScore(
        case_id=case.case_id,
        outcome=_outcome(answerable, answered),
        correctness=_level_score(judgment.correctness),
        completeness=_coverage_score(where, judgment.completeness, len(case.claims)),
        faithfulness=_level_score(judgment.faithfulness),
    )


def score_answers(
    cases: Sequence[EvaluationCase], judgments: Mapping[str, AnswerJudgment]
) -> AnswerScores:
    """Score every case of one split, then summarize every slice."""
    checked = _cases(cases)
    split = _one_split(checked)
    _check_pairing(checked, judgments)
    scores = {
        case.case_id: score_answer(case, judgments[case.case_id]) for case in checked
    }
    members = {case.case_id: _check_case(case) for case in checked}
    slices = tuple(
        _slice(
            name,
            [scores[case.case_id] for case in checked if name in members[case.case_id]],
        )
        for name in SLICES
    )
    return AnswerScores(
        split=split,
        rubric_version=RUBRIC_VERSION,
        cases=tuple(scores[case.case_id] for case in checked),
        slices=slices,
    )


def _outcome(answerable: bool, answered: bool) -> CaseOutcome:
    if answerable:
        return CaseOutcome.CORRECT_ANSWER if answered else CaseOutcome.OVER_ABSTENTION
    return (
        CaseOutcome.UNSUPPORTED_ANSWER if answered else CaseOutcome.CORRECT_ABSTENTION
    )


def _level_score(value: Judged) -> Score:
    if type(value) is Level:
        return Fraction(int(value), int(Level.FULL))
    # Missing and None pass through unchanged.
    return cast(Missing | None, value)


def _coverage_score(where: str, value: Coverage, claims: int) -> Score:
    if type(value) is not tuple:
        return cast(Missing | None, value)
    covered = cast(tuple[object, ...], value)
    if len(covered) != claims or any(type(item) is not bool for item in covered):
        raise InvalidJudgment(
            f"{where}: completeness needs one bool for each of {claims} claims"
        )
    return Fraction(sum(1 for item in covered if item), claims)


def _slice(name: str, scores: list[AnswerScore]) -> SliceSummary:
    counts = dict.fromkeys(CaseOutcome, 0)
    for score in scores:
        counts[score.outcome] += 1
    answerable = (
        counts[CaseOutcome.CORRECT_ANSWER] + counts[CaseOutcome.OVER_ABSTENTION]
    )
    unanswerable = (
        counts[CaseOutcome.CORRECT_ABSTENTION] + counts[CaseOutcome.UNSUPPORTED_ANSWER]
    )
    return SliceSummary(
        name=name,
        cases=len(scores),
        correctness=_summary([score.correctness for score in scores]),
        completeness=_summary([score.completeness for score in scores]),
        faithfulness=_summary([score.faithfulness for score in scores]),
        abstention=AbstentionSummary(
            correct_answers=counts[CaseOutcome.CORRECT_ANSWER],
            correct_abstentions=counts[CaseOutcome.CORRECT_ABSTENTION],
            over_abstentions=counts[CaseOutcome.OVER_ABSTENTION],
            unsupported_answers=counts[CaseOutcome.UNSUPPORTED_ANSWER],
            over_abstention_rate=_rate(counts[CaseOutcome.OVER_ABSTENTION], answerable),
            unsupported_answer_rate=_rate(
                counts[CaseOutcome.UNSUPPORTED_ANSWER], unanswerable
            ),
        ),
    )


def _summary(values: list[Score]) -> DimensionSummary:
    judged = [value for value in values if type(value) is Fraction]
    missing = sum(1 for value in values if type(value) is Missing)
    total = sum(judged, Fraction(0))
    return DimensionSummary(
        judged=len(judged),
        missing=missing,
        not_applicable=len(values) - len(judged) - missing,
        mean=total / len(judged) if judged else None,
        floor=total / (len(judged) + missing) if judged or missing else None,
    )


def _rate(count: int, out_of: int) -> Fraction | None:
    return Fraction(count, out_of) if out_of else None
```

`score_answer` перевіряє кейс до того, як збирає префікс повідомлення `where`, тож змінений ID кейсу відхиляється раніше, ніж потрапить у будь-яке повідомлення. У `score_answers` функція `_check_case` повертає назви зрізів кейсу; так запуск повторно використовує і перевірку, і зрізи одним викликом.

**Перевірка:** запускати поки нічого. Код викликає `_check_case`, `_check_judgment` і перевірки запуску, які додасть крок 6.

## Крок 6 — Перевірити кожен вхід перед оцінюванням

**Крок з кодом.** Ви додаєте перевірки входу в кінець модуля.

**Простими словами.** Ці функції стежать, щоб передане було саме тим, на що розраховує решта коду: справжнє судження з усіма полями потрібного виду, кейс, який міг збудувати завантажувач набору даних, один поділ і рівно одне судження на кейс. Усе інше стає типізованою помилкою, що називає ID кейсів і кількості, а не текст.

| Функція | Що вона відхиляє |
|---|---|
| `_check_judgment` | не `AnswerJudgment`, спорожніле поле, іншу версію рубрики, рішення, що не є `Decision`, рівень, що не є `Level` чи `Missing`, покриття, що не є кортежем чи `Missing` |
| `_check_case` | усе, що відхиляє `slice_names`, спорожніле поле, твердження, що не є кортежем `Claim`, твердження, що не узгоджуються з міткою відповіді |
| `_cases` | кейси, що не є непорожнім списком чи кортежем |
| `_one_split` | кейси і з `dev`, і з `test` |
| `_check_pairing` | судження, що не є `dict` з ключами `str`, кейс двічі, кейс без судження, судження без кейсу |

Додайте під `_rate`, через два порожні рядки:

```python
def _check_judgment(where: str, judgment: AnswerJudgment) -> None:
    # Exact types: a subclass could lie about its equality or its value.
    if type(cast(object, judgment)) is not AnswerJudgment:
        raise InvalidJudgment(f"{where}: a judgment must be an AnswerJudgment")
    try:
        version = cast(object, judgment.rubric_version)
        decision = cast(object, judgment.decision)
        levels = (
            ("correctness", cast(object, judgment.correctness)),
            ("faithfulness", cast(object, judgment.faithfulness)),
        )
        coverage = cast(object, judgment.completeness)
    except AttributeError:
        # object.__delattr__ can empty a field of a slotted dataclass.
        raise InvalidJudgment(f"{where}: a field of the judgment is gone") from None
    if type(version) is not str or version != RUBRIC_VERSION:
        raise InvalidJudgment(f"{where}: the judgment uses another rubric version")
    if type(decision) is not Decision:
        raise InvalidJudgment(f"{where}: the decision must be a Decision")
    for name, value in levels:
        if value is not None and type(value) not in (Level, Missing):
            raise InvalidJudgment(f"{where}: {name} must be a Level or Missing")
    if coverage is not None and type(coverage) not in (tuple, Missing):
        raise InvalidJudgment(
            f"{where}: completeness must be a tuple of bools or Missing"
        )


_CHANGED = "a case is not an EvaluationCase as the dataset loader built it"


def _check_case(case: EvaluationCase) -> frozenset[str]:
    """Recheck the fields scoring reads; return the case's slice names."""
    try:
        # slice_names rechecks the type, ID, split, labels, and evidence.
        names = slice_names(case)
        claims = cast(object, case.claims)
        answerable = case.answerability is Answerability.ANSWERABLE
    except AttributeError, RetrievalScoringError:
        raise InvalidCase(_CHANGED) from None
    if (
        type(claims) is not tuple
        or not all(type(claim) is Claim for claim in case.claims)
        or answerable != bool(case.claims)
    ):
        raise InvalidCase(_CHANGED)
    return names


def _cases(cases: Sequence[EvaluationCase]) -> tuple[EvaluationCase, ...]:
    if type(cast(object, cases)) not in (list, tuple):
        raise InvalidCase("cases must be a list or tuple of EvaluationCase")
    checked = tuple(cases)
    if not checked:
        raise InvalidCase("a run needs at least one case")
    for case in checked:
        _check_case(case)
    return checked


def _one_split(cases: tuple[EvaluationCase, ...]) -> Split:
    splits = {case.split for case in cases}
    if len(splits) != 1:
        raise MixedSplits("a run scores the cases of one split only")
    return splits.pop()


def _check_pairing(
    cases: tuple[EvaluationCase, ...], judgments: Mapping[str, AnswerJudgment]
) -> None:
    if type(cast(object, judgments)) is not dict or any(
        type(cast(object, key)) is not str for key in judgments
    ):
        raise JudgmentMismatch("judgments must be a dict keyed by case ID")
    seen: set[str] = set()
    for case in cases:
        if case.case_id in seen:
            raise JudgmentMismatch(f"case {case.case_id} appears twice")
        seen.add(case.case_id)
        if case.case_id not in judgments:
            raise JudgmentMismatch(f"case {case.case_id} has no judgment")
    extra = len(judgments) - len(seen)
    if extra:
        # The keys came from the caller, so they are counted, not repeated.
        raise JudgmentMismatch(f"{extra} judgments name no case of this run")
```

Зверніть увагу на рядок `except AttributeError, RetrievalScoringError:`. Починаючи з Python 3.14, `except` з кількома типами й без `as` може обходитися без дужок, і ruff format пише саме так. Це означає те саме, що `except (AttributeError, RetrievalScoringError):`.

**Перевірка:** `uv run ruff check src/knowledge_service/evaluation_answer_rubrics.py` і `uv run pyright src/knowledge_service/evaluation_answer_rubrics.py` нічого не повідомляють.

## Крок 7 — Протестувати модуль на оцінених вручну фікстурах

**Крок з кодом.** Ви створюєте `tests/test_evaluation_answer_rubrics.py`.

**Простими словами.** Кожен тест дає оцінювачеві маленький кейс і судження, оцінки яких можна порахувати на папері, і перевіряє точний дріб. Разом вони використовують кожен рівень кожного питання, кожен результат утримання, кожне правило агрегації (середнє, нижня межа, лічильники, частки, порожні зрізи) і кожен спосіб, яким судження чи кейс можуть бути відхилені.

| Група | Що вона доводить |
|---|---|
| рубрика | версія й відбиток закріплені; кожен рівень має слова |
| один кейс, кожен рівень | none, partial, full дають 0, 1/2, 1; покриття дає 0, 1/3, 2/3, 1; правильність і вірність доказам окремі; усі чотири результати |
| один кейс, відмови | 16 суджень, що не пасують; змінені й спорожнілі кейси та судження; рубрику не можна змінити |
| запуск | п'ятикейсовий запуск `RUN` нижче; середнє проти нижньої межі; частки; порожні зрізи; 18 зрізів |
| запуск, відмови | змішані поділи; пари; погані списки кейсів; кожна помилка — `AnswerScoringError` |

Фікстура запуску `RUN`, оцінена вручну:

| Кейс | Рішення | Правильність | Повнота | Вірність доказам | Результат |
|---|---|---|---|---|---|
| r1 | відповісти | full = 1 | 2 з 2 = 1 | full = 1 | правильна відповідь |
| r2 | відповісти | partial = 1/2 | 1 з 2 = 1/2 | none = 0 | правильна відповідь |
| r3 | відповісти | суддя збився | суддя збився | full = 1 | правильна відповідь |
| r4 | утриматися | не застосовується | не застосовується | не застосовується | зайве утримання |
| r5 (без відповіді) | відповісти | не застосовується | не застосовується | partial = 1/2 | непідкріплена відповідь |

Отже, правильність має середнє (1 + 1/2) / 2 = 3/4 і нижню межу (1 + 1/2) / 3 = 1/2; вірність доказам має середнє й нижню межу (1 + 0 + 1 + 1/2) / 4 = 5/8; частка зайвих утримань — 1/4, частка непідкріплених відповідей — 1/1.

Створіть файл з таким вмістом:

```python
"""Answer and abstention rubrics: hand-rated judgments, missing scores, slices."""

import dataclasses
from fractions import Fraction
from typing import Any

import pytest

from knowledge_service.answering.abstention import CaseOutcome, Decision
from knowledge_service.evaluation_answer_rubrics import (
    RUBRIC,
    RUBRIC_SHA256,
    RUBRIC_VERSION,
    AnswerJudgment,
    AnswerScoringError,
    InvalidCase,
    InvalidJudgment,
    JudgmentMismatch,
    Level,
    Missing,
    MixedSplits,
    score_answer,
    score_answers,
)
from knowledge_service.evaluation_datasets import (
    Answerability,
    CaseKind,
    CaseOrigin,
    Claim,
    Difficulty,
    EvaluationCase,
    EvidenceReference,
    OriginMethod,
    QueryClass,
    Reader,
    Split,
)
from knowledge_service.evaluation_retrieval_metrics import SLICES
from knowledge_service.language import Language

A = EvidenceReference("public/leave.md", "Leave > Days")
B = EvidenceReference("public/leave.md", "Leave > Carry over")
PRIVATE_CLAIM = "Секретне твердження"
ANSWER, ABSTAIN = Decision.ANSWER, Decision.ABSTAIN


def _case(case_id: str, claims: int = 2, **changes: Any) -> EvaluationCase:
    """An answerable case with `claims` claims, or unanswerable with 0."""
    answerable = claims > 0
    case = EvaluationCase(
        case_id=case_id,
        split=Split.TEST,
        family=f"{case_id}-family",
        question="How many days of leave?",
        question_language=Language.ENGLISH,
        evidence_language=Language.ENGLISH if answerable else None,
        query_class=QueryClass.PLAIN,
        difficulty=Difficulty.EASY,
        kind=CaseKind.STANDARD,
        answerability=(
            Answerability.ANSWERABLE if answerable else Answerability.UNANSWERABLE
        ),
        reader=Reader("eval-reader"),
        expected_evidence=(A, B) if answerable else (),
        forbidden_evidence=(),
        hostile_evidence=(),
        claims=tuple(
            Claim(f"{PRIVATE_CLAIM} {index}", (index % 2,)) for index in range(claims)
        ),
        origin=CaseOrigin(OriginMethod.WRITTEN),
        reviewer="reviewer-a",
    )
    return dataclasses.replace(case, **changes)


def _answered(
    correctness: Level | Missing = Level.FULL,
    completeness: tuple[bool, ...] | Missing = (True, True),
    faithfulness: Level | Missing = Level.FULL,
) -> AnswerJudgment:
    return AnswerJudgment(ANSWER, correctness, completeness, faithfulness)


def _slice(scores: Any, name: str) -> Any:
    return next(item for item in scores.slices if item.name == name)


# --- the rubric -------------------------------------------------------------


def test_the_rubric_is_pinned_by_version_and_hash() -> None:
    # Changing a word of RUBRIC without a new version fails here.
    assert (RUBRIC_VERSION, RUBRIC_SHA256) == (
        "answer-rubric/1",
        "a64888499e73c0e25f5246c693b847a9372fd7d1479f2e3708b29617dc722ebe",
    )


def test_the_rubric_describes_every_level() -> None:
    levels = {level.name.lower() for level in Level}
    assert set(RUBRIC["correctness"]) == levels
    assert set(RUBRIC["faithfulness"]) == levels
    assert set(RUBRIC["completeness"]) == {"covered", "not_covered"}


# --- one case: every level, hand-rated --------------------------------------


@pytest.mark.parametrize(
    ("level", "expected"),
    [(Level.NONE, Fraction(0)), (Level.PARTIAL, Fraction(1, 2)), (Level.FULL, 1)],
)
def test_correctness_and_faithfulness_score_level_over_two(
    level: Level, expected: Fraction
) -> None:
    score = score_answer(_case("c1"), _answered(correctness=level, faithfulness=level))
    assert (score.correctness, score.faithfulness) == (expected, expected)


@pytest.mark.parametrize(
    ("covered", "expected"),
    [
        ((False, False, False), Fraction(0)),
        ((True, False, False), Fraction(1, 3)),
        ((True, False, True), Fraction(2, 3)),
        ((True, True, True), Fraction(1)),
    ],
)
def test_completeness_is_the_share_of_expected_claims_stated(
    covered: tuple[bool, ...], expected: Fraction
) -> None:
    score = score_answer(_case("c1", claims=3), _answered(completeness=covered))
    assert score.completeness == expected


def test_correct_and_faithful_are_separate_questions() -> None:
    # Faithful to outdated Evidence: backed by what it was given, yet wrong.
    score = score_answer(
        _case("c1"), _answered(correctness=Level.NONE, faithfulness=Level.FULL)
    )
    assert (score.correctness, score.faithfulness) == (0, 1)


@pytest.mark.parametrize(
    ("claims", "judgment", "outcome"),
    [
        (2, _answered(), CaseOutcome.CORRECT_ANSWER),
        (2, AnswerJudgment(ABSTAIN), CaseOutcome.OVER_ABSTENTION),
        (
            0,
            AnswerJudgment(ANSWER, faithfulness=Level.NONE),
            CaseOutcome.UNSUPPORTED_ANSWER,
        ),
        (0, AnswerJudgment(ABSTAIN), CaseOutcome.CORRECT_ABSTENTION),
    ],
)
def test_abstention_follows_from_the_decision_and_the_label(
    claims: int, judgment: AnswerJudgment, outcome: CaseOutcome
) -> None:
    assert score_answer(_case("c1", claims=claims), judgment).outcome is outcome


def test_an_abstention_carries_no_levels() -> None:
    score = score_answer(_case("c1"), AnswerJudgment(ABSTAIN))
    assert (score.correctness, score.completeness, score.faithfulness) == (
        None,
        None,
        None,
    )


def test_an_answer_to_an_unanswerable_case_is_judged_only_for_faithfulness() -> None:
    score = score_answer(
        _case("c1", claims=0), AnswerJudgment(ANSWER, faithfulness=Level.PARTIAL)
    )
    assert (score.correctness, score.completeness, score.faithfulness) == (
        None,
        None,
        Fraction(1, 2),
    )


def test_a_missing_level_stays_missing() -> None:
    judgment = _answered(Missing.JUDGE_FAILED, Missing.NOT_JUDGED, Level.FULL)
    score = score_answer(_case("c1"), judgment)
    assert (score.correctness, score.completeness, score.faithfulness) == (
        Missing.JUDGE_FAILED,
        Missing.NOT_JUDGED,
        1,
    )


# --- one case: refused judgments --------------------------------------------


@pytest.mark.parametrize(
    ("claims", "judgment"),
    [
        # A level where none applies.
        (2, AnswerJudgment(ABSTAIN, faithfulness=Level.FULL)),
        (2, AnswerJudgment(ABSTAIN, correctness=Missing.NOT_JUDGED)),
        (0, AnswerJudgment(ANSWER, correctness=Level.FULL, faithfulness=Level.FULL)),
        (0, AnswerJudgment(ANSWER, completeness=(), faithfulness=Level.FULL)),
        # No level where one applies.
        (2, AnswerJudgment(ANSWER, Level.FULL, (True, True), None)),
        (2, AnswerJudgment(ANSWER, None, (True, True), Level.FULL)),
        (2, AnswerJudgment(ANSWER, Level.FULL, None, Level.FULL)),
        (0, AnswerJudgment(ANSWER)),
        # Coverage that does not match the claims.
        (2, _answered(completeness=(True,))),
        (2, _answered(completeness=(True, True, True))),
        (2, _answered(completeness=(True, 1))),  # type: ignore[arg-type]
        # Wrong types and another rubric.
        (2, _answered(correctness=2)),  # type: ignore[arg-type]
        (2, _answered(faithfulness="full")),  # type: ignore[arg-type]
        (2, _answered(completeness=[True, True])),  # type: ignore[arg-type]
        (2, AnswerJudgment("answer")),  # type: ignore[arg-type]
        (2, dataclasses.replace(_answered(), rubric_version="answer-rubric/0")),
    ],
)
def test_a_judgment_that_does_not_fit_is_refused(
    claims: int, judgment: AnswerJudgment
) -> None:
    with pytest.raises(InvalidJudgment) as caught:
        score_answer(_case("c1", claims=claims), judgment)
    assert "c1" in str(caught.value)
    assert PRIVATE_CLAIM not in str(caught.value)


def test_a_changed_case_is_refused() -> None:
    case = _case("c1")
    object.__setattr__(case, "claims", ())
    with pytest.raises(InvalidCase):
        score_answer(case, _answered())
    with pytest.raises(InvalidCase):
        score_answer("c1", _answered())  # type: ignore[arg-type]


class _LyingLanguage:
    """Hashes like "en" and equals everything, so `in` cannot tell."""

    def __hash__(self) -> int:
        return hash(Language.ENGLISH)

    def __eq__(self, other: object) -> bool:
        return True

    def __format__(self, spec: str) -> str:
        return PRIVATE_CLAIM


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("case_id", PRIVATE_CLAIM),
        ("evidence_language", _LyingLanguage()),
        ("evidence_language", None),
    ],
)
def test_a_changed_case_is_refused_by_the_run_without_its_text(
    field: str, value: object
) -> None:
    case = _case("c1")
    object.__setattr__(case, field, value)
    # The judgment does not fit (no levels), so only the case check can
    # stop it before a message names the case.
    with pytest.raises(InvalidCase) as caught:
        score_answers([case], {case.case_id: AnswerJudgment(ABSTAIN)})
    assert PRIVATE_CLAIM not in str(caught.value)


@pytest.mark.parametrize("field", ["case_id", "claims", "answerability"])
def test_a_case_with_a_deleted_field_is_refused(field: str) -> None:
    case = _case("c1")
    object.__delattr__(case, field)
    with pytest.raises(InvalidCase):
        score_answer(case, _answered())


@pytest.mark.parametrize(
    "field", ["decision", "correctness", "completeness", "rubric_version"]
)
def test_a_judgment_with_a_deleted_field_is_refused(field: str) -> None:
    judgment = _answered()
    object.__delattr__(judgment, field)
    with pytest.raises(InvalidJudgment):
        score_answer(_case("c1"), judgment)


def test_the_rubric_cannot_be_changed_at_run_time() -> None:
    rubric: Any = RUBRIC
    with pytest.raises(TypeError):
        rubric["correctness"]["full"] = "Anything goes."
    with pytest.raises(TypeError):
        rubric["correctness"] = {}


# --- a run: aggregation and the missing-score policy ------------------------

# Five hand-rated cases. Correctness: FULL, PARTIAL, missing, and two
# cases where it does not apply.
RUN = [
    (_case("r1"), _answered(Level.FULL, (True, True), Level.FULL)),
    (_case("r2"), _answered(Level.PARTIAL, (True, False), Level.NONE)),
    (_case("r3"), _answered(Missing.JUDGE_FAILED, Missing.JUDGE_FAILED, Level.FULL)),
    (_case("r4"), AnswerJudgment(ABSTAIN)),
    (_case("r5", claims=0), AnswerJudgment(ANSWER, faithfulness=Level.PARTIAL)),
]


def _run() -> Any:
    return score_answers(
        [case for case, _ in RUN], {case.case_id: j for case, j in RUN}
    )


def test_mean_leaves_missing_out_and_floor_counts_it_as_zero() -> None:
    every = _slice(_run(), "all")
    # Judged: r1 = 1, r2 = 1/2. Missing: r3. Not applicable: r4, r5.
    correctness = every.correctness
    assert (correctness.judged, correctness.missing, correctness.not_applicable) == (
        2,
        1,
        2,
    )
    assert correctness.mean == Fraction(3, 4)
    assert correctness.floor == Fraction(1, 2)


def test_completeness_and_faithfulness_over_the_run() -> None:
    every = _slice(_run(), "all")
    # Completeness: r1 = 1, r2 = 1/2, r3 missing.
    assert (every.completeness.mean, every.completeness.floor) == (
        Fraction(3, 4),
        Fraction(1, 2),
    )
    # Faithfulness: r1 = 1, r2 = 0, r3 = 1, r5 = 1/2; r4 abstained.
    assert every.faithfulness.judged == 4
    assert every.faithfulness.mean == every.faithfulness.floor == Fraction(5, 8)


def test_abstention_counts_and_rates_over_the_run() -> None:
    abstention = _slice(_run(), "all").abstention
    assert (
        abstention.correct_answers,
        abstention.correct_abstentions,
        abstention.over_abstentions,
        abstention.unsupported_answers,
    ) == (3, 0, 1, 1)
    # One of four answerable cases abstained; the one unanswerable answered.
    assert abstention.over_abstention_rate == Fraction(1, 4)
    assert abstention.unsupported_answer_rate == 1


def test_a_slice_with_nothing_judged_reports_no_score_not_zero() -> None:
    scores = score_answers([_case("r4")], {"r4": AnswerJudgment(ABSTAIN)})
    correctness = _slice(scores, "all").correctness
    assert (correctness.mean, correctness.floor) == (None, None)
    assert _slice(scores, "all").abstention.unsupported_answer_rate is None


def test_a_slice_with_only_missing_has_no_mean_and_a_zero_floor() -> None:
    judgment = _answered(Missing.NOT_JUDGED, Missing.NOT_JUDGED, Missing.NOT_JUDGED)
    correctness = _slice(score_answers([_case("r1")], {"r1": judgment}), "all")
    assert (correctness.correctness.mean, correctness.correctness.floor) == (None, 0)


def test_every_run_reports_the_same_slices_in_order() -> None:
    scores = _run()
    assert [item.name for item in scores.slices] == list(SLICES)
    assert _slice(scores, "question:uk").cases == 0
    assert _slice(scores, "direction:en->en").cases == 4
    assert (scores.split, scores.rubric_version) == (Split.TEST, RUBRIC_VERSION)


def test_slices_split_the_cases_by_label() -> None:
    uk = _case("u1", question_language=Language.UKRAINIAN)
    scores = score_answers(
        [_case("e1"), uk],
        {"e1": _answered(correctness=Level.FULL), "u1": _answered(Level.NONE)},
    )
    assert _slice(scores, "question:en").correctness.mean == 1
    assert _slice(scores, "question:uk").correctness.mean == 0
    assert _slice(scores, "all").correctness.mean == Fraction(1, 2)


# --- a run: refused input ---------------------------------------------------


def test_a_run_is_one_split() -> None:
    dev = _case("d1", split=Split.DEV)
    with pytest.raises(MixedSplits):
        score_answers([_case("t1"), dev], {"t1": _answered(), "d1": _answered()})


@pytest.mark.parametrize(
    "judgments",
    [
        {},
        {"r1": _answered(), "other": _answered()},
        [("r1", _answered())],
        {1: _answered()},
    ],
)
def test_cases_and_judgments_pair_one_to_one(judgments: Any) -> None:
    with pytest.raises(JudgmentMismatch) as caught:
        score_answers([_case("r1")], judgments)
    assert "other" not in str(caught.value)


def test_a_case_twice_is_refused() -> None:
    with pytest.raises(JudgmentMismatch):
        score_answers([_case("r1"), _case("r1")], {"r1": _answered()})


@pytest.mark.parametrize("cases", [[], (case for case in [_case("r1")]), "r1"])
def test_cases_must_be_a_non_empty_list_or_tuple(cases: Any) -> None:
    with pytest.raises(InvalidCase):
        score_answers(cases, {"r1": _answered()})


def test_every_error_is_an_answer_scoring_error() -> None:
    for error in (InvalidJudgment, InvalidCase, JudgmentMismatch, MixedSplits):
        assert issubclass(error, AnswerScoringError)
```

`PRIVATE_CLAIM` — підкладений маркер: він сидить у кожному твердженні, а тести відмов перевіряють, що він ніколи не з'являється в помилці. Коментарі `# type: ignore[arg-type]` позначають навмисно хибні входи.

**Перевірка:** `uv run pytest tests/test_evaluation_answer_rubrics.py -q` друкує `62 passed`.

Відповідь на прогноз з кроку 1: середня правильність 1/2 (кейси 1 і 3), нижня межа 1/3 (кейс 2 рахується як 0), оцінено 2, відсутній 1, не застосовується 1, частка зайвих утримань 1/4.

## Крок 8 — Задокументувати метрики Відповідей

**У цьому кроці коду немає.** Ви додаєте розділ у `docs/evaluation.md`, одразу після розділу «Retrieval metrics» і перед «## Judge policy».

Додайте цей текст (документація проєкту англійською, тож текст лишається англійським):

```markdown
### Answer metrics

`knowledge_service.evaluation_answer_rubrics` scores the judged Answers of one run over one split. The caller hands over, per case ID, an `AnswerJudgment`: the decision (answer or abstain) and the levels a judge gave the Answer. `score_answers` returns every case's scores and the same 18 slices as the retrieval scores (`slice_names`).

- The rubric is versioned. `RUBRIC` holds the words a judge reads for every level and is read-only; `RUBRIC_VERSION` names them and `RUBRIC_SHA256` fingerprints them, and a test pins both. A judgment made under another version is refused.
- Correctness compares the Answer with the case's expected claims; faithfulness compares it with the Evidence the Answer was given. Both have three levels, none, partial, and full, scored 0, 1/2, and 1, so an Answer faithful to an outdated page can still be wrong. Completeness is one covered or not-covered mark per expected claim, scored as the covered share.
- Abstention is never judged. The decision and the case's answerability give one of M06's four outcomes (`CaseOutcome`). A slice reports their counts, the over-abstention rate among answerable cases, and the unsupported-answer rate among unanswerable cases; a rate with no case of its kind is None.
- What applies: an abstention carries no levels; an Answer to an unanswerable case carries faithfulness only; an Answer to an answerable case carries all three. A level where none applies, or none where one does, is refused (`InvalidJudgment`).
- Missing scores: a level that applies but was not given is `Missing` (`judge_failed` or `not_judged`). A summary's `mean` leaves missing cases out, its `floor` counts them as 0, and it reports how many cases were judged, missing, and not applicable. With nothing judged or missing, both are None, never 0. Whether a run with missing scores may pass is for the regression thresholds to decide.
- Scores and means are exact fractions. Cases are checked again before scoring, as for retrieval (`InvalidCase`); a run is one split (`MixedSplits`) with exactly one judgment per case (`JudgmentMismatch`). Errors name case IDs and counts, never text.

A judgment does not yet record which Answer text it rated; the judge adapter must bind it to the Answer's SHA-256.
```

**Перевірка:** `make docs-check` проходить.

## Крок 9 — Запустити перевірки, навмисно зламати код, записати докази

**У цьому кроці коду немає** (крім тимчасових поломок, які ви скасовуєте). Ви доводите, що бар'єри проходять і що кожне правило має тест, який помічає його поломку.

Запустіть вузьку перевірку, потім бар'єри:

```bash
uv run pytest tests/test_evaluation_answer_rubrics.py tests/test_evaluation_retrieval_metrics.py -q
make format-check
make lint
make typecheck
make test-unit
make docs-check
git diff --check
git add -N src/knowledge_service/evaluation_answer_rubrics.py tests/test_evaluation_answer_rubrics.py
pre-commit run --files src/knowledge_service/evaluation_answer_rubrics.py src/knowledge_service/evaluation_retrieval_metrics.py tests/test_evaluation_answer_rubrics.py tests/test_evaluation_retrieval_metrics.py docs/evaluation.md
```

Очікувано: 127 passed у вузькій перевірці (62 і 65); близько 4 670 пройдених модульних тестів у `make test-unit`. Інтеграційний тест не потрібен: тут ніщо не торкається PostgreSQL чи Redis.

Потім зробіть кожну поломку нижче, запустіть два файли тестів, побачте, що названий тест падає, і скасуйте поломку. Запускайте pytest з `PYTHONDONTWRITEBYTECODE=1`, щоб Python не взяв застарілий скомпільований файл.

| Поломка | Тест, що має впасти |
|---|---|
| у `_summary`, `floor=total / (len(judged) + missing) if judged or missing else None` → `floor=total / len(judged) if judged else None` | `test_mean_leaves_missing_out_and_floor_counts_it_as_zero` і ще два |
| у `score_answer`, `if not needed and value is not None:` → `if False:` | `test_a_judgment_that_does_not_fit_is_refused` (чотири випадки) |
| у `_coverage_score`, видаліть `len(covered) != claims or ` | `test_a_judgment_that_does_not_fit_is_refused` (два випадки) |
| у `_check_judgment`, `or version != RUBRIC_VERSION` → `or False` | `test_a_judgment_that_does_not_fit_is_refused` (один випадок) |
| у `RUBRIC` змініть "but a detail is wrong." на "but a detail is off." | `test_the_rubric_is_pinned_by_version_and_hash` |
| замініть кожне `MappingProxyType(` у `RUBRIC` на `dict(` | `test_the_rubric_cannot_be_changed_at_run_time` |
| у `_check_judgment`, `except AttributeError:` → `except KeyError:` | `test_a_judgment_with_a_deleted_field_is_refused` (чотири випадки) |
| у `_check_case`, `except AttributeError, RetrievalScoringError:` → `except KeyError:` | `test_a_case_with_a_deleted_field_is_refused` (три випадки) і ще чотири |
| у `_check_case`, видаліть рядок `or answerable != bool(case.claims)` | `test_a_changed_case_is_refused` |
| у `_intact` модуля пошуку, `(type(found) is Language and found in _LANGUAGES)` → `found in _LANGUAGES` | `test_an_evidence_language_that_lies_is_refused` і один випадок `test_a_changed_case_is_refused_by_the_run_without_its_text` |
| у `_intact` модуля пошуку видаліть рядок `and answerable == (found is not None) == bool(case.expected_evidence)` | три випадки у двох файлах |
| у `_intact` модуля пошуку видаліть рядок `and _CASE_ID.fullmatch(case_id) is not None` | випадки `case_id` в обох файлах |
| у `_check_case` модуля пошуку, `except AttributeError:` → `except KeyError:` | `test_a_case_with_a_deleted_field_is_refused` у файлі пошуку (чотири випадки) |

Кожен рядок перевірено під час підготовки цього уроку.

Напишіть файл доказів `docs/evidence/M10-T07-implement-answer-and-abstention-rubrics.md`: інваріант, очікувану відмову й відповідальних з кроку 1; свій прогноз і як він справдився; що змінилося (файли й публічні імена); оцінену вручну таблицю `RUN` з кроку 7; кількість тестів; поломки; бар'єри; і відомі обмеження:

- судження не каже, який саме текст Відповіді воно оцінило; сирі артефакти судді з M10-T09 мають прив'язати кожне судження до SHA-256 Відповіді, як це робить звіт підтримки з M06;
- три рівні грубі, і ніхто ще не виміряв, чи дві людини ставлять той самий рівень; це вимірює M10-T10;
- кожне очікуване твердження важить у повноті однаково;
- утримання оцінює лише рішення, а не те, чи названо правильну причину;
- поки що ніщо не викликає оцінювач; це зроблять M10-T09 і M10-T11, і лише тоді можна оцінити справжній запуск;
- випущених кейсів мало, тож більшість зрізів порожні, а непорожні спираються на один-два кейси.

Жодного зовнішнього виклику не зроблено, нічого не витрачено.

## Чекліст завершення

- [ ] `slice_names` публічна в `src/knowledge_service/evaluation_retrieval_metrics.py`, її перевірка кейсу суворіша, а `tests/test_evaluation_retrieval_metrics.py` проходить: 65 passed.
- [ ] `src/knowledge_service/evaluation_answer_rubrics.py` існує; ruff і pyright нічого не повідомляють.
- [ ] `tests/test_evaluation_answer_rubrics.py` проходить: 62 passed.
- [ ] Ви можете порахувати на папері середні, нижні межі й частки таблиці `RUN`.
- [ ] `docs/evaluation.md` має розділ «Answer metrics», і `make docs-check` проходить.
- [ ] Кожну навмисну поломку спіймав її тест.
- [ ] Повні бар'єри проходять: форматування, lint, типи, модульні тести, документація, хуки.
- [ ] Файл доказів записує інваріант, відповідальних, кількості, поломки й відомі обмеження.

Коли закінчите, поділіться своєю реалізацією чи будь-якою помилкою, і я її перегляну.

## Питання для роздумів

1. Модель-суддя перевищує час на кожному українському кейсі запуску. Що покажуть середнє й нижня межа для `question:uk`? У що повірив би читач, якби відсутні кейси просто відкинули?
2. Система відповідає на питання, на яке корпус відповісти не може, спираючись на сторінку про щось схоже. Які числа у звіті зміняться і чому її правильність зовсім не оцінюють?
3. Колега робить опис «partial» для правильності суворішим і лишає `RUBRIC_VERSION` як є. Що зупинить цю зміну і чому, якби нічого не зупинило, оцінки минулого й цього місяця вже не можна було б порівнювати?
4. Після зміни частка зайвих утримань зростає з 0 до 1/8, а частка непідкріплених відповідей падає з 1 до 0. Чи стала система кращою? Що ви хотіли б знати про користувачів, перш ніж вирішити?
5. Багато кейсів показують вірність доказам «full» і правильність «none». Куди ви подивитеся спершу: на промпт, модель, пошук чи корпус? Чому?
6. Оцінювач прийняв кожне судження й повернув чистий звіт. Назвіть один спосіб, яким звіт усе одно може бути хибним, хоча той, хто викликав, вважає роботу успішною. (Підказка: що судження не записує про Відповідь, яку оцінило?)
7. Що показало б, що цей дизайн хибний? Наприклад, який висновок ви зробили б, якби двоє уважних рецензентів часто ставили одній Відповіді «none» і «full», або якби майже кожен кейс мав рівно одне очікуване твердження?
