import { useId, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { githubSignIn, type GitHubDevice, type GitHubSignInProof } from "../lib/api";
import { gitHubCopy, gitHubError } from "../lib/gitHubCopy";
import { useLang } from "../lib/i18n";
import { Button } from "./ui/Button";
import { Modal } from "./ui/Modal";
import { Select } from "./ui/Select";

export function GitHubSignIn({
  disabled, onLogin,
}: {
  disabled: boolean;
  onLogin: (token: string) => Promise<void>;
}) {
  const { lang } = useLang();
  const copy = gitHubCopy[lang];
  const ru = lang === "ru";
  const label = ru ? "Войти через GitHub" : "Continue with GitHub";
  const repoId = useId();
  const [device, setDevice] = useState<GitHubDevice | null>(null);
  const [proof, setProof] = useState<GitHubSignInProof | null>(null);
  const [workspace, setWorkspace] = useState("");
  const settings = useQuery({ queryKey: ["github-signin"], queryFn: githubSignIn.status });
  const start = useMutation({ mutationFn: githubSignIn.start, onSuccess: setDevice });
  const complete = useMutation({
    mutationFn: async (body: { proof: string; workspace_id?: string; action: "sign_in" | "create" }) => {
      const session = await githubSignIn.complete(body);
      await onLogin(session.access_token);
    },
  });
  const poll = useMutation({
    mutationFn: githubSignIn.poll,
    onSuccess: (result) => {
      if (!("proof" in result)) return;
      setProof(result);
      if (result.workspaces.length === 1) {
        complete.mutate({
          proof: result.proof, action: "sign_in", workspace_id: result.workspaces[0].id,
        });
      }
    },
  });
  const busy = start.isPending || poll.isPending || complete.isPending;
  const error = start.error ?? poll.error ?? complete.error;

  function close() {
    if (busy) return;
    start.reset();
    poll.reset();
    complete.reset();
    setDevice(null);
    setProof(null);
    setWorkspace("");
  }

  return <div className="qf-auth-github">
    <div className="qf-auth-divider"><span>{ru ? "или" : "or"}</span></div>
    <Button type="button" size="lg" variant="secondary" className="qf-auth-github-button"
      disabled={disabled || !settings.data?.enabled} loading={start.isPending}
      onClick={() => start.mutate()}>
      <img src={import.meta.env.BASE_URL + "github-signin.svg"} width="18" height="18" alt="" />
      {label}
    </Button>
    {settings.data?.enabled === false && <p className="qf-auth-hint">{copy.disabled}</p>}
    {settings.isError && <p className="qf-auth-hint" role="alert">{copy.error}</p>}
    {error && !device && <p role="alert" className="text-sm text-red-700">{gitHubError(copy, error)}</p>}
    {device && <Modal open onClose={close} title={label}>
      {!proof ? <div className="space-y-3">
        <p className="text-sm text-gray-700">{ru
          ? "Введите код на GitHub, затем вернитесь к этому окну."
          : "Enter this code on GitHub, then return to this window."}</p>
        <code className="inline-block rounded border border-gray-200 px-3 py-1 font-semibold">
          {device.user_code}
        </code>
        <div className="flex flex-wrap items-center gap-3">
          <a href="https://github.com/login/device" target="_blank" rel="noreferrer"
            className="text-sm font-medium text-brand-700 underline">{copy.openGitHub}</a>
          <Button type="button" loading={poll.isPending}
            onClick={() => poll.mutate(device.challenge)}>{ru ? "Продолжить" : "Continue"}</Button>
        </div>
        {poll.data && "interval" in poll.data && <p role="status" className="text-sm text-gray-600">{copy.waiting}</p>}
      </div> : <div className="space-y-3">
        {proof.workspaces.length > 1 && <>
          <Select id={repoId} label={ru ? "Рабочее пространство" : "Workspace"}
            value={workspace} onChange={(event) => setWorkspace(event.target.value)}>
            <option value="">{ru ? "Выберите пространство" : "Choose a workspace"}</option>
            {proof.workspaces.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
          </Select>
          <Button type="button" disabled={!workspace} loading={complete.isPending}
            onClick={() => complete.mutate({ proof: proof.proof, action: "sign_in", workspace_id: workspace })}>
            {ru ? "Войти" : "Sign in"}
          </Button>
        </>}
        {proof.workspaces.length === 1 && <p role="status" className="text-sm text-gray-700">
          {ru ? "Открываем рабочее пространство…" : "Opening your workspace…"}
        </p>}
        {proof.can_create && <>
          <p className="text-sm text-gray-700">{ru
            ? "Если у вас уже есть аккаунт QueviFlow, войдите по почте и подключите GitHub из любой карточки задачи."
            : "If you already use QueviFlow, sign in with email and connect GitHub from a task."}</p>
          <Button type="button" loading={complete.isPending}
            onClick={() => complete.mutate({ proof: proof.proof, action: "create" })}>
            {ru ? "Создать новое пространство" : "Create a new workspace"}
          </Button>
        </>}
        {!proof.can_create && proof.workspaces.length === 0 && <p className="text-sm text-gray-700">
          {ru ? "Связанные рабочие пространства недоступны." : "Your linked workspaces are unavailable."}
        </p>}
      </div>}
      {error && device && <p role="alert" className="mt-3 text-sm text-red-700">{gitHubError(copy, error)}</p>}
    </Modal>}
  </div>;
}
