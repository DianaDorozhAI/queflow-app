export const aiCopy = {
  ru: {
    ai: "Модель ИИ", provider: "Подключение", model: "Модель", modelOverride: "Модель для агента",
    connected: "Подключение проверено", disconnected: "Модель ещё не подключена",
    connect: "Проверить и сохранить", apiKey: "Ключ OpenAI API", pairing: "Код подключения Codex",
    unavailable: "Подключение моделей отключено на сервере QuickFlow.",
    profiles: "Профили агентов", empty: "Добавьте исполнителя и ревьюера для первого запуска.",
    create: "Добавить агента", edit: "Редактировать", save: "Сохранить", cancel: "Отмена",
    name: "Имя агента", instructions: "Инструкции", defaultModel: "Модель по умолчанию",
    agentsLink: "Настроить агентов", external: "Внешние агенты",
    workflow: "Работа и проверка ИИ", worker: "Исполнитель", reviewer: "Ревьюер", human: "Решение человека",
    select: "Выберите агента", start: "Запустить проверяемую работу", startAgain: "Новый запуск",
    setupFirst: "Подключите модель и создайте два разных профиля в разделе «Агенты».",
    context: "Модель получит заголовок, описание и поля этой задачи.",
    result: "Результат исполнителя", review: "Заключение ревьюера", evidence: "Основания проверки",
    feedback: "Что нужно исправить", approve: "Принять результат", changes: "Вернуть на доработку",
    retry: "Повторить", stop: "Отменить запуск", history: "Предыдущие попытки", attempt: "Попытка",
    waiting: "Решение принимает участник, запустивший проверку.", genericError: "Действие не удалось. Попробуйте ещё раз.",
    states: {
      queued_work: "В очереди", running_work: "Агент работает", queued_review: "В очереди на ревью",
      running_review: "Агент проверяет", approval: "Ждёт решения", approved: "Принято человеком",
      rework: "Возвращено на доработку", failed: "Ошибка запуска", cancelled: "Отменено",
    },
    verdicts: { ready: "Готово к решению", changes_needed: "Нужны правки", unable_to_verify: "Не удалось проверить" },
    errors: {
      key_required: "Введите ключ или код подключения.", connection_required: "Сначала подключите модель.",
      connection_invalid: "Ключ или код подключения отклонён. Проверьте подключение в разделе «Агенты».",
      encryption_unavailable: "Хранилище ключей на сервере недоступно.",
      model_unavailable: "Провайдер отклонил запрос к выбранной модели. Проверьте имя и доступ.",
      provider_limit: "Провайдер ограничил запрос. Проверьте квоту и попробуйте снова.",
      provider_timeout: "Модель не успела ответить.", provider_unavailable: "Провайдер недоступен.",
      codex_unavailable: "Локальный Codex недоступен на сервере.", codex_failed: "Codex завершился с ошибкой. Проверьте вход в Codex на сервере.",
      invalid_response: "Модель вернула пустой или неполный ответ.", invalid_review: "Ревьюер вернул ответ в неподдерживаемом формате.",
      worker_interrupted: "Попытка прервалась. Её можно повторить.",
      distinct_agents_required: "Выберите разных исполнителя и ревьюера.",
      workflow_active: "Для этой задачи уже есть активный запуск.",
      external_agent_assigned: "Задача назначена внешнему агенту. Снимите назначение, чтобы запустить этот процесс.",
      attempt_changed: "Попытка уже обновилась. Проверьте текущий статус.",
      feedback_required: "Укажите, что нужно исправить.",
    },
  },
  en: {
    ai: "AI model", provider: "Connection", model: "Model", modelOverride: "Agent model",
    connected: "Connection verified", disconnected: "No model connected", connect: "Test and save",
    apiKey: "OpenAI API key", pairing: "Codex pairing code", unavailable: "Model connections are disabled on this server.",
    profiles: "Agent profiles", empty: "Add a worker and a reviewer for the first run.",
    create: "Add agent", edit: "Edit", save: "Save", cancel: "Cancel", name: "Agent name",
    instructions: "Instructions", defaultModel: "Default model", agentsLink: "Set up agents", external: "External agents",
    workflow: "AI work and review", worker: "Worker", reviewer: "Reviewer", human: "Human decision",
    select: "Choose an agent", start: "Run with review", startAgain: "New run",
    setupFirst: "Connect a model and create two different profiles in Agents.",
    context: "The task title, description, and fields will be sent to the model.",
    result: "Worker result", review: "Reviewer findings", evidence: "Review evidence", feedback: "What needs to change",
    approve: "Accept result", changes: "Request changes", retry: "Retry", stop: "Cancel run", history: "Previous attempts",
    attempt: "Attempt", waiting: "The person who started the review decides.", genericError: "The action failed. Try again.",
    states: {
      queued_work: "Queued", running_work: "Agent is working", queued_review: "Review queued", running_review: "Review in progress",
      approval: "Awaiting decision", approved: "Accepted by a person", rework: "Changes requested", failed: "Run failed", cancelled: "Cancelled",
    },
    verdicts: { ready: "Ready for decision", changes_needed: "Changes needed", unable_to_verify: "Unable to verify" },
    errors: {
      key_required: "Enter a key or pairing code.", connection_required: "Connect a model first.",
      connection_invalid: "The key or pairing code was rejected. Check your connection in Agents.",
      encryption_unavailable: "Server-side key storage is unavailable.",
      model_unavailable: "The provider rejected the selected model. Check its name and access.",
      provider_limit: "The provider limited this request. Check the quota and retry.",
      provider_timeout: "The model timed out.", provider_unavailable: "The provider is unavailable.",
      codex_unavailable: "Local Codex is unavailable on the server.", codex_failed: "Codex returned an error. Check its sign-in on the server.",
      invalid_response: "The model returned an empty or incomplete response.", invalid_review: "Review data could not be read.",
      worker_interrupted: "The attempt was interrupted. You can retry it.",
      distinct_agents_required: "Select different worker and reviewer profiles.",
      workflow_active: "There is already an active run for this task.",
      external_agent_assigned: "This task is assigned to an external agent. Clear that assignment to start this workflow.",
      attempt_changed: "This attempt has changed. Check its current status.", feedback_required: "Describe what needs to change.",
    },
  },
};

export type AiCopy = (typeof aiCopy)[keyof typeof aiCopy];

export function aiError(copy: AiCopy, error: unknown): string {
  const code = error instanceof Error ? error.message : error;
  return typeof code === "string" && Object.hasOwn(copy.errors, code)
    ? copy.errors[code as keyof typeof copy.errors]
    : copy.genericError;
}
