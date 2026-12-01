import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { auth, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { isEmbedded } from "../lib/embed";
import { LangSwitcher, useLang, useT } from "../lib/i18n";
import { WorkspaceBrand } from "../components/WorkspaceBrand";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";

type Mode = "login" | "signup";
const modes: Mode[] = ["login", "signup"];

const cyrillic = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя";
const latin = ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya"];

function workspaceSlug(name: string) {
  return name.toLowerCase()
    .replace(/[а-яё]/g, (letter) => latin[cyrillic.indexOf(letter)])
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+/, "")
    .slice(0, 64)
    .replace(/-+$/, "");
}

export function AuthPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { login } = useAuth();
  const t = useT();
  const { lang } = useLang();
  const ru = lang === "ru";

  const mode = searchParams.get("mode") === "signup" ? "signup" : "login";
  const signingUp = mode === "signup";
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Login fields
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  // Signup-only fields
  const [workspaceName, setWorkspaceName] = useState("");
  const [editedSlug, setEditedSlug] = useState<string | null>(null);
  const [displayName, setDisplayName] = useState("");
  const slug = editedSlug ?? workspaceSlug(workspaceName);

  function chooseMode(next: Mode) {
    const updated = new URLSearchParams(searchParams);
    if (next === "signup") updated.set("mode", next);
    else updated.delete("mode");
    setSearchParams(updated, { replace: true });
    setError(null);
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);

    try {
      if (!signingUp) {
        const resp = await auth.login({ email: email.trim(), password });
        await login(resp.access_token);
      } else {
        const resp = await auth.signup({
          workspace_name: workspaceName.trim(),
          slug,
          email: email.trim(),
          password,
          display_name: displayName.trim(),
        });
        await login(resp.access_token);
      }
      navigate("/board");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401 && !signingUp) {
        setError(ru ? "Проверьте адрес почты и\u00a0пароль." : "Check your email and password.");
      } else if (err instanceof ApiError && err.status === 409 && signingUp) {
        setError(ru ? "Этот адрес уже занят. Выберите другой адрес пространства." : "That workspace address is taken. Choose another one.");
      } else if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof TypeError) {
        setError(ru ? "Сервер Queflow недоступен. Попробуйте ещё раз." : "Queflow is unreachable. Try again.");
      } else {
        setError(t("auth.unexpectedError"));
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="qf-shell flex flex-col">
      {!isEmbedded() && (
        <header className="qf-header">
          <div className="flex min-w-0 items-center gap-2">
            <Link to="/landing" className="rounded-md focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-500">
              <WorkspaceBrand />
            </Link>
            <span className="text-xs text-gray-500">{ru ? "Рабочее пространство" : "Workspace"}</span>
          </div>
          <LangSwitcher />
        </header>
      )}
      <main className="flex flex-1 items-start justify-center px-4 py-10 sm:py-16">
        <div className="w-full max-w-md">
          <div className="mb-4 flex rounded-lg border border-gray-200 bg-white p-1" role="group" aria-label={ru ? "Вход и\u00a0регистрация" : "Sign in or sign up"}>
            {modes.map((item) => (
              <button
                key={item}
                type="button"
                aria-pressed={mode === item}
                disabled={submitting}
                onClick={() => chooseMode(item)}
                className={`min-h-10 flex-1 rounded-md px-2 py-1 text-sm font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600 ${
                  mode === item
                    ? "bg-brand-100 text-brand-700"
                    : "text-gray-600 hover:bg-gray-50 hover:text-gray-900"
                }`}
              >
                {item === "login" ? t("auth.signIn") : t("auth.createWorkspace")}
              </button>
            ))}
          </div>

        <form
          onSubmit={handleSubmit}
          className="rounded-xl border border-gray-200 bg-white p-6 shadow-sm"
        >
          <h1 className="mb-5 text-lg font-semibold text-gray-900">
            {signingUp ? t("auth.createWorkspace") : ru ? "Вход в\u00a0Queflow" : "Sign in to Queflow"}
          </h1>
          <div className="flex flex-col gap-4">
            {signingUp && (
              <>
                <Input
                  label={t("auth.workspaceName")}
                  type="text"
                  required
                  placeholder={ru ? "Например, Продуктовая команда" : "Example: Product team"}
                  maxLength={200}
                  autoComplete="organization"
                  value={workspaceName}
                  onChange={(e) => setWorkspaceName(e.target.value)}
                />
                <Input
                  label={ru ? "Адрес пространства" : "Workspace address"}
                  type="text"
                  required
                  placeholder="product-team"
                  pattern="[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?"
                  maxLength={64}
                  autoCapitalize="none"
                  spellCheck={false}
                  title={ru ? "Строчные латинские буквы, цифры и\u00a0дефисы" : "Lowercase letters, digits and hyphens"}
                  value={slug}
                  onChange={(e) => setEditedSlug(e.target.value.toLowerCase())}
                />
                <Input
                  label={t("auth.displayName")}
                  type="text"
                  required
                  maxLength={200}
                  autoComplete="name"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                />
              </>
            )}

            <Input
              label={t("auth.email")}
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            <Input
              label={t("auth.password")}
              type="password"
              required
              autoComplete={signingUp ? "new-password" : "current-password"}
              minLength={signingUp ? 8 : undefined}
              maxLength={200}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />

            {error && (
              <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-600" role="alert">
                {error}
              </p>
            )}

            <Button type="submit" loading={submitting} size="lg" className="mt-1 w-full">
              {signingUp ? t("auth.createWorkspace") : t("auth.signIn")}
            </Button>
          </div>
        </form>
        </div>
      </main>
    </div>
  );
}
